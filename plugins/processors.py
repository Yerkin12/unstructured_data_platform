
import os
import hashlib
import json
import logging
from pathlib import Path

# Infrastructure
import fitz  # PyMuPDF
import magic
import psycopg2
from minio import Minio
from unstructured.unstructured import UnstructuredFile

# NLP & Anonymization
from natasha import NamesExtractor
from presidio_analyzer import AnalyzerEngine
from presidio_anonymizer import AnonymizerEngine

# Audio
import librosa
import soundfile as sf
from pydub import AudioSegment

# Utils
import ujson
from config.settings import get_settings

# Setup basic logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

class AssetProcessor:
    """
    A worker class to process assets for a given system_slug from Bronze to Gold.
    """
    def __init__(self, system_slug: str):
        self.settings = get_settings()
        self.system_slug = system_slug
        
        self.db_conn = psycopg2.connect(
            dbname=self.settings.POSTGRES_DB,
            user=self.settings.POSTGRES_USER,
            password=self.settings.POSTGRES_PASSWORD,
            host=self.settings.POSTGRES_HOST,
            port=self.settings.POSTGRES_PORT
        )
        
        self.minio_client = Minio(
            self.settings.MINIO_ENDPOINT,
            access_key=self.settings.MINIO_ACCESS_KEY,
            secret_key=self.settings.MINIO_SECRET_KEY,
            secure=False
        )

        # Initialize NLP tools (consider lazy loading if memory is a concern)
        self.analyzer = AnalyzerEngine()
        self.anonymizer = AnonymizerEngine()
        self.natasha_extractor = NamesExtractor()

    def _update_asset_status(self, asset_id, status, error_log=None):
        """Update the status and error log for an asset."""
        with self.db_conn.cursor() as cursor:
            cursor.execute(
                "UPDATE file_registry SET status = %s, error_log = %s WHERE asset_id = %s",
                (status, error_log, asset_id)
            )
        self.db_conn.commit()

    def run_pipeline(self):
        """Main pipeline execution method."""
        assets_to_process = self._get_new_assets()
        for asset in assets_to_process:
            asset_id = asset[0]
            try:
                self._update_asset_status(asset_id, 'PROCESSING')
                # Run each stage
                bronze_key = self.process_to_bronze(asset)
                silver_key = self.process_to_silver(bronze_key, asset)
                self.process_to_gold(silver_key, asset)
                
                # Mark as complete
                self._update_asset_status(asset_id, 'GOLD_READY')
                logging.info(f"Successfully processed asset {asset_id} to Gold.")
                
            except Exception as e:
                logging.error(f"Failed to process asset {asset_id}: {e}", exc_info=True)
                self._update_asset_status(asset_id, 'ERROR', str(e))

    def _get_new_assets(self):
        """Fetch all 'NEW' assets for the given system_slug."""
        with self.db_conn.cursor() as cursor:
            cursor.execute(
                "SELECT asset_id, source_path, file_name, file_type FROM file_registry WHERE system_slug = %s AND status = 'NEW'",
                (self.system_slug,)
            )
            return cursor.fetchall()

    def process_to_bronze(self, asset_details):
        """Ingest raw file to Bronze layer."""
        asset_id, source_path, file_name, _ = asset_details
        full_path = Path(source_path) / file_name
        
        # 1. Calculate checksum
        with open(full_path, "rb") as f:
            checksum = hashlib.sha256(f.read()).hexdigest()

        # 2. Check for duplicates in DB
        with self.db_conn.cursor() as cursor:
            cursor.execute("SELECT asset_id FROM file_registry WHERE checksum = %s AND asset_id != %s", (checksum, asset_id))
            if cursor.fetchone():
                raise ValueError(f"Duplicate file detected with checksum: {checksum}")

        # 3. Upload to MinIO
        s3_key_bronze = f"bronze/{self.system_slug}/{asset_id}/{file_name}"
        self.minio_client.fput_object(
            "data-lake",  # Assuming a bucket named 'data-lake'
            s3_key_bronze,
            str(full_path),
        )
        
        # 4. Update registry
        with self.db_conn.cursor() as cursor:
            cursor.execute(
                "UPDATE file_registry SET checksum = %s, s3_key_bronze = %s WHERE asset_id = %s",
                (checksum, s3_key_bronze, asset_id)
            )
        self.db_conn.commit()
        logging.info(f"Asset {asset_id} ingested to Bronze at {s3_key_bronze}")
        return s3_key_bronze

    def process_to_silver(self, bronze_key, asset_details):
        """Transform Bronze data to Silver layer with metadata extraction and PII removal."""
        asset_id, _, file_name, file_type = asset_details
        local_bronze_path = f"/tmp/{asset_id}_{file_name}"
        
        # Download from MinIO for local processing
        self.minio_client.fget_object("data-lake", bronze_key, local_bronze_path)
        
        metadata = {'original_filename': file_name}
        silver_content = None

        # Process based on file type
        if file_type == 'DOCUMENT':
            try:
                # Try PyMuPDF first
                with fitz.open(local_bronze_path) as doc:
                    text = "".join(page.get_text() for page in doc)
                    metadata['page_count'] = doc.page_count
                if not text.strip(): # If no text, it might be a scanned PDF
                    raise ValueError("Empty text from PyMuPDF, trying unstructured.")
            except Exception:
                 # Fallback to unstructured for OCR or other doc types
                file = UnstructuredFile(filename=local_bronze_path)
                elements = file.partition()
                text = "\n\n".join([str(el) for el in elements])
            
            # PII Anonymization
            presidio_results = self.analyzer.analyze(text=text, language='en')
            natasha_matches = self.natasha_extractor(text)
            # (Logic to merge and anonymize results from both tools would be here)
            anonymized_result = self.anonymizer.anonymize(text=text, analyzer_results=presidio_results)
            silver_content = anonymized_result.text
            metadata['pii_redacted'] = True

        elif file_type == 'AUDIO':
            y, sr = librosa.load(local_bronze_path, sr=None)
            metadata['duration'] = librosa.get_duration(y=y, sr=sr)
            metadata['sample_rate'] = sr
            # Example processing: normalize volume
            audio_segment = AudioSegment.from_file(local_bronze_path).normalize()
            # For silver, we just save metadata. No audio format change unless required.
            
        else: # VIDEO, IMAGE, ARCHIVE, OTHER
            metadata['size_bytes'] = os.path.getsize(local_bronze_path)
            metadata['mime_type'] = magic.from_file(local_bronze_path, mime=True)
            # No content change, just metadata extraction

        # If there's text content, save it. Otherwise, just save metadata.
        silver_data = silver_content if silver_content is not None else metadata
        silver_key = f"silver/{self.system_slug}/{asset_id}/output.json"
        
        self.minio_client.put_object(
            "data-lake",
            silver_key,
            data=ujson.dumps(silver_data, indent=2).encode('utf-8'),
            length=-1,
            part_size=10*1024*1024,
            content_type='application/json'
        )

        # Update registry
        with self.db_conn.cursor() as cursor:
            cursor.execute(
                "UPDATE file_registry SET s3_key_silver = %s, meta_info = %s, status = 'SILVER_READY' WHERE asset_id = %s",
                (silver_key, json.dumps(metadata), asset_id)
            )
        self.db_conn.commit()
        logging.info(f"Asset {asset_id} transformed to Silver at {silver_key}")

        os.remove(local_bronze_path) # Clean up local temp file
        return silver_key

    def process_to_gold(self, silver_key: str, asset_details):
        """Generate final Gold data, ready for labeling or training."""
        asset_id, _, _, _ = asset_details
        
        # 1. Download the processed data from Silver
        response = self.minio_client.get_object("data-lake", silver_key)
        silver_data = ujson.load(response)
        
        # 2. MOCK interaction with Label Studio
        # In a real scenario, this would involve API calls to Label Studio
        # to create a task and wait for it to be completed.
        # Here, we just format the output for instruction tuning.
        self._update_asset_status(asset_id, 'LABELING')
        
        if isinstance(silver_data, str): # Document text
            # This is a simplified instruction format
            instruction_record = {
                "instruction": "Summarize the following document.",
                "input": silver_data,
                "output": "" # To be filled by a human labeler
            }
        else: # Other types, using metadata
            instruction_record = {
                "instruction": "Describe the content of the asset with the following metadata.",
                "input": json.dumps(silver_data),
                "output": ""
            }

        # 3. Upload to Gold as .jsonl
        gold_key = f"gold/{self.system_slug}/{asset_id}/instruction.jsonl"
        self.minio_client.put_object(
            "data-lake",
            gold_key,
            data=ujson.dumps(instruction_record).encode('utf-8'),
            length=-1,
            part_size=10*1024*1024,
            content_type='application/jsonl'
        )
        
        # 4. Update registry
        with self.db_conn.cursor() as cursor:
            cursor.execute(
                "UPDATE file_registry SET s3_key_gold = %s WHERE asset_id = %s",
                (gold_key, asset_id)
            )
        self.db_conn.commit()
        logging.info(f"Asset {asset_id} prepared for Gold at {gold_key}")


    def __del__(self):
        """Ensure database connection is closed when the object is destroyed."""
        if self.db_conn:
            self.db_conn.close()
