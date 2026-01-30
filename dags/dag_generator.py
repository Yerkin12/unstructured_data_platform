
import os
from pathlib import Path
import re
import logging

import psycopg2
from config.settings import get_settings

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

DAG_TEMPLATE = """
from __future__ import annotations

import pendulum

from airflow.models.dag import DAG
from airflow.operators.python import PythonOperator
from plugins.processors import AssetProcessor

# This DAG is dynamically generated
with DAG(
    dag_id="{dag_id}",
    schedule="{schedule_interval}",
    start_date=pendulum.datetime(2023, 1, 1, tz="UTC"),
    catchup=False,
    tags=["dynamic", "{system_slug}"],
) as dag:

    def process_assets_for_slug():
        processor = AssetProcessor(system_slug="{system_slug}")
        processor.run_pipeline()

    process_task = PythonOperator(
        task_id="process_{system_slug}_assets",
        python_callable=process_assets_for_slug,
    )
"""

def sanitize_cron(cron_string: str) -> str:
    """Sanitizes a cron string to be used in a filename."""
    return re.sub(r'[\s\*\/]', '_', cron_string)

def generate_dags():
    """Queries the file_registry and generates a DAG for each unique system_slug and schedule_interval."""
    settings = get_settings()
    dags_dir = Path(__file__).parent.resolve()
    
    try:
        conn = psycopg2.connect(
            dbname=settings.POSTGRES_DB,
            user=settings.POSTGRES_USER,
            password=settings.POSTGRES_PASSWORD,
            host=settings.POSTGRES_HOST,
            port=settings.POSTGRES_PORT,
        )
        cursor = conn.cursor()

        # Query for unique combinations of system_slug and schedule_interval
        cursor.execute(
            "SELECT DISTINCT system_slug, schedule_interval FROM file_registry WHERE system_slug IS NOT NULL AND schedule_interval IS NOT NULL"
        )
        dag_configs = cursor.fetchall()

        if not dag_configs:
            logger.warning("No DAG configurations found in file_registry. No DAGs will be generated.")
            return

        for system_slug, schedule_interval in dag_configs:
            sanitized_schedule = sanitize_cron(schedule_interval)
            dag_id = f"{system_slug}_{sanitized_schedule}"
            dag_file_path = dags_dir / f"{dag_id}.py"

            logger.info(f"Generating DAG for slug: {system_slug} with schedule: {schedule_interval}")

            dag_code = DAG_TEMPLATE.format(
                dag_id=dag_id,
                system_slug=system_slug,
                schedule_interval=schedule_interval
            )

            # Write the DAG file
            with open(dag_file_path, "w") as f:
                f.write(dag_code)
            logger.info(f"Successfully wrote DAG file: {dag_file_path}")

    except psycopg2.Error as e:
        logger.error(f"Database error while trying to generate DAGs: {e}")
    except IOError as e:
        logger.error(f"File I/O error while writing DAG file: {e}")
    finally:
        if 'conn' in locals() and conn:
            cursor.close()
            conn.close()

if __name__ == "__main__":
    logger.info("Starting dynamic DAG generation process...")
    generate_dags()
    logger.info("Dynamic DAG generation process finished.")
