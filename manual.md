# Operator's Manual: Unstructured Data Platform

This manual provides a detailed guide for operators and administrators of the Unstructured Data Platform. It covers in-depth configuration, operational procedures, and architectural details.

## 1. System Architecture

The platform consists of three main components that interact through a central PostgreSQL database and a MinIO object store.

1.  **Scanner (`scripts/scanner.py`):** A file ingestion service that discovers assets and registers them as `NEW` in the `file_registry`.
2.  **DAG Generator (`dags/dag_generator.py`):** A dynamic scheduler that creates Airflow DAGs based on registered assets.
3.  **Asset Processor (`plugins/processors.py`):** The core ETL engine, executed by Airflow tasks, that moves data from Bronze to Gold.

## 2. Database Schema

The `file_registry` table in the PostgreSQL database is the heart of the system.

### `file_registry` Table Breakdown

| Column              | Type               | Description                                                                                             |
| ------------------- | ------------------ | ------------------------------------------------------------------------------------------------------- |
| `asset_id`          | `UUID` (PK)        | A unique identifier for each file asset.                                                                |
| `system_slug`       | `VARCHAR`          | A logical grouping name (e.g., `financial_reports`). Used by the DAG Generator to group assets.         |
| `source_path`       | `TEXT`             | The absolute path to the directory where the file was found.                                            |
| `is_single_file`    | `BOOLEAN`          | `TRUE` if the `source_path` pointed to a single file, `FALSE` if it was a directory scan.                 |
| `file_mask`         | `VARCHAR`          | The glob pattern used for scanning (e.g., `*.pdf`).                                                     |
| `file_name`         | `TEXT`             | The name of the file itself.                                                                            |
| `file_type`         | `file_type_enum`   | The general type of the file. ENUM: `DOCUMENT`, `AUDIO`, `IMAGE`, `VIDEO`, `ARCHIVE`, `OTHER`.           |
| `checksum`          | `VARCHAR(64)`      | The SHA-256 hash of the file content, used for de-duplication.                                          |
| `schedule_interval` | `VARCHAR`          | A CRON expression defining how often this asset group should be processed.                              |
| `status`            | `processing_status`| The current state of the asset in the pipeline. ENUM: `NEW`, `PROCESSING`, `SILVER_READY`, `LABELING`, `GOLD_READY`, `ERROR`. |
| `is_anonymized`     | `BOOLEAN`          | Flag indicating if PII redaction was attempted.                                                         |
| `sector_id`         | `INT` (FK)         | Foreign key to the `sectors` table for business-level categorization.                                   |
| `meta_info`         | `JSONB`            | Stores all extracted technical metadata (e.g., page count, duration, mime type).                        |
| `error_log`         | `TEXT`             | Captures any error message if the asset fails during processing.                                        |
| `s3_key_bronze`     | `TEXT`             | The object storage key for the raw, validated file.                                                     |
| `s3_key_silver`     | `TEXT`             | The key for the processed, cleaned data (text or metadata JSON).                                        |
| `s3_key_gold`       | `TEXT`             | The key for the final, LLM-ready `.jsonl` file.                                                         |

## 3. Operational Procedures

### 3.1. Running the Scanner

The scanner is the entry point for all data.

**Job Configuration:**

The scanner requires a JSON configuration file to run.

```json
{
  "system_slug": "legal_documents_q1",
  "source_path": "/mnt/legal_inbox/fy2024/q1",
  "file_mask": "*.docx",
  "schedule_interval": "0 1 * * 1" // CRON for every Monday at 1 AM
}
```

*   `system_slug`: **Crucial.** All files found will be grouped under this name.
*   `source_path`: The directory to scan. Must be accessible from within the Docker container.
*   `file_mask`: A glob pattern to select specific files.
*   `schedule_interval`: The CRON schedule that Airflow will use for the DAG.

**Execution:**

Use `docker run` to execute the scanner, mounting the source data and the job config.

```bash
docker run -it --rm \
  -v /path/to/your/data:/mnt/legal_inbox/fy2024/q1 \
  -v ./job_config.json:/app/job_config.json \
  --network="host" \
  --env-file .env \
  unstructured-data-platform \
  python scripts/scanner.py /app/job_config.json
```
*Note: `--network="host"` is used here for simplicity to connect to `localhost`. For production, use a defined Docker network.*

### 3.2. Generating DAGs

The `dag_generator.py` script is intended to be run by the Airflow Scheduler periodically. It will automatically detect new `system_slug` + `schedule_interval` combinations and create the corresponding DAG files in the `dags/` directory.

If you add files with a new `system_slug`, a new DAG file will be created the next time the generator runs. If you change the `schedule_interval` for an existing slug in the database, a new DAG file with a new name will be generated.

### 3.3. The ETL Process (AssetProcessor)

This is the core worker logic triggered by an Airflow DAG.

1.  **Bronze:**
    *   Downloads the file from the source path.
    *   Calculates SHA-256 checksum. **Stops if a duplicate checksum already exists in the database.**
    *   Uploads the raw file to `s3://data-lake/bronze/{system_slug}/{asset_id}/`.

2.  **Silver:**
    *   Downloads the Bronze asset for local processing.
    *   **For Documents:**
        1.  It first attempts to extract text with **PyMuPDF (`fitz`)** due to its high speed.
        2.  If PyMuPDF fails or returns no text (as with scanned PDFs), it **falls back to the `unstructured` library**, which can use Tesseract for OCR.
        3.  The extracted text is then processed by **Natasha (`NamesExtractor`)** for RU names and **Presidio (`AnalyzerEngine`)** for other PII entities. Found entities are redacted.
    *   **For Audio:** Uses **Librosa** to extract duration and sample rate.
    *   **For Others:** Uses `python-magic` and `os.stat` to get basic technical metadata.
    *   Uploads a single `output.json` (containing either cleaned text or metadata) to `s3://data-lake/silver/{system_slug}/{asset_id}/`.

3.  **Gold:**
    *   Downloads the Silver `output.json`.
    *   Formats the content into a standard instruction-tuning `.jsonl` format.
    *   This stage is a **mock** and should be replaced with real interaction logic for a labeling tool or a local LLM (see `gemini.md`).
    *   Uploads `instruction.jsonl` to `s3://data-lake/gold/{system_slug}/{asset_id}/`.

## 4. Deployment with Docker

The provided `Dockerfile` creates a self-contained environment for the platform.

### Building the Image

Ensure the `wheels` directory is fully populated before building.

```bash
# 1. Download dependencies on a machine with internet
pip download -r requirements.txt -d ./wheels

# 2. Build the Docker image
docker build -t unstructured-data-platform .
```

### Running the Container

You can run the container and access its shell for debugging or manual script execution.

```bash
docker run -it --rm \
  --env-file .env \
  --network="your_docker_network" \
  unstructured-data-platform bash
```

From this shell, you can manually run the `scanner.py` or `dag_generator.py` scripts, and they will be able to connect to the services (Postgres, MinIO) on the same Docker network.

```
