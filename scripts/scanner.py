
import os
import argparse
import json
import uuid
import hashlib
from pathlib import Path

import magic
import psycopg2
from psycopg2.extras import execute_values

from config.settings import get_settings

# MIME Type to Enum Mapping
MIME_TYPE_MAP = {
    # Documents
    'application/pdf': 'DOCUMENT',
    'application/msword': 'DOCUMENT',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'DOCUMENT',
    'application/vnd.ms-excel': 'DOCUMENT',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'DOCUMENT',
    'text/plain': 'DOCUMENT',
    'text/csv': 'DOCUMENT',
    # Audio
    'audio/mpeg': 'AUDIO',
    'audio/wav': 'AUDIO',
    'audio/x-wav': 'AUDIO',
    'audio/ogg': 'AUDIO',
    # Image
    'image/jpeg': 'IMAGE',
    'image/png': 'IMAGE',
    'image/gif': 'IMAGE',
    # Video
    'video/mp4': 'VIDEO',
    'video/x-msvideo': 'VIDEO',
    'video/quicktime': 'VIDEO',
    # Archive
    'application/zip': 'ARCHIVE',
    'application/x-rar-compressed': 'ARCHIVE',
    'application/x-7z-compressed': 'ARCHIVE',
    'application/x-tar': 'ARCHIVE',
}

def get_file_type(file_path):
    """Detect file type using python-magic and map to enum."""
    try:
        mime_type = magic.from_file(file_path, mime=True)
        return MIME_TYPE_MAP.get(mime_type, 'OTHER')
    except magic.MagicException:
        return 'OTHER'

def calculate_checksum(file_path):
    """Calculate SHA-256 checksum of a file."""
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()

def register_files(db_conn, files_to_register):
    """Register a batch of files into the file_registry table."""
    if not files_to_register:
        return
    
    query = """
        INSERT INTO file_registry (
            asset_id, system_slug, source_path, is_single_file, file_mask,
            file_name, file_type, checksum, schedule_interval, status
        ) VALUES %s
        ON CONFLICT (checksum) DO NOTHING;
    """
    with db_conn.cursor() as cursor:
        execute_values(cursor, query, files_to_register, page_size=100)
    db_conn.commit()
    print(f"Attempted to register {len(files_to_register)} files.")


def scan_directory(job_config):
    """Scan directory, detect file types, and register them in the database."""
    settings = get_settings()
    source_path = Path(job_config['source_path'])
    system_slug = job_config['system_slug']
    schedule_interval = job_config.get('schedule_interval', '0 0 * * *') # Default cron: daily at midnight
    is_single_file = source_path.is_file()
    file_mask = job_config.get('file_mask', '*') if not is_single_file else source_path.name
    
    files_to_register = []
    
    db_conn = psycopg2.connect(
        dbname=settings.POSTGRES_DB,
        user=settings.POSTGRES_USER,
        password=settings.POSTGRES_PASSWORD,
        host=settings.POSTGRES_HOST,
        port=settings.POSTGRES_PORT
    )

    if is_single_file:
        files_to_process = [source_path]
    else:
        files_to_process = source_path.rglob(file_mask)

    for file_path in files_to_process:
        if file_path.is_file():
            file_type = get_file_type(str(file_path))
            checksum = calculate_checksum(str(file_path))
            
            record = (
                uuid.uuid4(),
                system_slug,
                str(file_path.parent),
                is_single_file,
                file_mask,
                file_path.name,
                file_type,
                checksum,
                schedule_interval,
                'NEW'
            )
            files_to_register.append(record)

    register_files(db_conn, files_to_register)
    
    db_conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scan and register files for the data platform.")
    parser.add_argument("job_config_path", type=str, help="Path to the job configuration JSON file.")
    
    args = parser.parse_args()
    
    try:
        with open(args.job_config_path, 'r') as f:
            config = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"Error reading or parsing job config file: {e}")
        exit(1)
        
    scan_directory(config)

# Example Job Config JSON
# {
#   "system_slug": "financial_reports",
#   "source_path": "/path/to/reports",
#   "file_mask": "*.pdf",
#   "schedule_interval": "0 2 * * *"
# }
