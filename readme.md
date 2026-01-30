# Unstructured Data Platform for LLM Training

## 1. Overview

This project provides the foundational code for an **air-gapped, metadata-driven data platform**. Its primary purpose is to ingest, process, and prepare all types of unstructured data (documents, audio, images, video) for Large Language Model (LLM) instruction tuning.

The entire system is designed to operate without any internet access, relying on a local PostgreSQL database for metadata and a MinIO (S3-compatible) object store for data.

### Core Principles

*   **Air-Gapped:** No external network calls are made. All Python dependencies are installed from a local `./wheels` directory, and all models (e.g., for NLP) are expected to be stored locally.
*   **Metadata-Driven:** The entire workflow is orchestrated based on records in a PostgreSQL `file_registry` table. Airflow DAGs and processing tasks are dynamically generated based on this central registry.
*   **Scalable & Agnostic:** The system is designed to handle any file type. Processing logic is modular and can be extended to support new formats and transformations.

## 2. Project Structure

```
/
├── config/             # Environment-aware settings
├── dags/               # Airflow DAGs (dynamically generated)
├── plugins/            # Core ETL processing logic (AssetProcessor)
├── scripts/            # Standalone scripts (e.g., file scanner)
├── sql/                # Database schema definitions
├── wheels/             # Pre-downloaded .whl files for offline pip install
├── .env                # Local environment variables for development
├── Dockerfile          # Container definition for deployment
├── requirements.txt    # List of Python dependencies
└── readme.md           # This file
```

## 3. Quick Start

### Prerequisites

*   Docker & Docker Compose
*   A running PostgreSQL instance
*   A running MinIO instance

### Step 1: Populate Dependencies

On a machine with internet access, download all required packages into the `wheels` directory:

```bash
pip download -r requirements.txt -d ./wheels
```

### Step 2: Configure Environment

Copy the `.env.example` file to `.env` and update the connection details for your PostgreSQL and MinIO services.

```bash
cp .env.example .env
# Edit .env with your credentials
```

### Step 3: Setup the Database

Connect to your PostgreSQL instance and run the schema initialization script:

```sql
-- psql -h <host> -U <user> -d <db> -f sql/init_schema.sql
```

### Step 4: Build the Docker Image

```bash
docker build -t unstructured-data-platform .
```

## 4. Workflow

The platform operates in a clear, sequential manner from ingestion to final output.

### Module 1: The Scanner

The `scripts/scanner.py` script walks a given source directory, uses `python-magic` to identify file types, and registers each file in the `file_registry` with a `NEW` status.

**To Run:**
1.  Create a job configuration JSON file (e.g., `job.json`).
2.  Execute the scanner within the Docker container.

```bash
# Example job.json
# {
#   "system_slug": "financial_reports",
#   "source_path": "/data/reports",
#   "file_mask": "*.pdf",
#   "schedule_interval": "0 2 * * *"
# }

docker run -it --rm \
  -v ./job.json:/app/job.json \
  -v /path/to/your/data:/data/reports \
  --env-file .env \
  unstructured-data-platform \
  python scripts/scanner.py /app/job.json
```

### Module 2: Dynamic DAG Factory

The `dags/dag_generator.py` script queries the database for unique combinations of `system_slug` and `schedule_interval`. For each combination, it generates a complete Airflow DAG file that orchestrates the processing for that group of assets.

### Module 3: ETL Processors

The generated DAGs trigger the `AssetProcessor` class in `plugins/processors.py`, which executes the main ETL pipeline for each asset.

1.  **Bronze Layer:** The raw, validated file is ingested into MinIO. A checksum is calculated to prevent duplicates.
2.  **Silver Layer:** The file is processed.
    *   **Documents:** Text is extracted using PyMuPDF. PII (Personally Identifiable Information) is redacted using Presidio and Natasha.
    *   **Audio/Video/Images:** Technical metadata (duration, sample rate, dimensions) is extracted.
    *   The output (cleaned text or metadata JSON) is saved to the Silver layer in MinIO.
3.  **Gold Layer:** The Silver data is transformed into a `.jsonl` format suitable for instruction tuning, mocking an interaction with a labeling tool like Label Studio.

See `manual.md` for a more detailed operational guide.
