-- PostgreSQL Schema for the Metadata-Driven Data Platform

CREATE TABLE sectors (
    id SERIAL PRIMARY KEY,
    slug VARCHAR(255) UNIQUE NOT NULL,
    name TEXT NOT NULL
);

CREATE TYPE file_type_enum AS ENUM ('DOCUMENT', 'AUDIO', 'IMAGE', 'VIDEO', 'ARCHIVE', 'OTHER');
CREATE TYPE processing_status AS ENUM ('NEW', 'PROCESSING', 'SILVER_READY', 'LABELING', 'GOLD_READY', 'ERROR');

CREATE TABLE file_registry (
    asset_id UUID PRIMARY KEY,
    system_slug VARCHAR(255) NOT NULL, -- Used for DAG grouping
    source_path TEXT NOT NULL,
    is_single_file BOOLEAN NOT NULL,
    file_mask VARCHAR(255),
    file_name TEXT NOT NULL,
    file_type file_type_enum NOT NULL,
    checksum VARCHAR(64), -- SHA-256
    schedule_interval VARCHAR(50),
    status processing_status DEFAULT 'NEW',
    is_anonymized BOOLEAN DEFAULT FALSE,
    sector_id INT REFERENCES sectors(id),
    meta_info JSONB, -- Technical metadata (duration, page_count, etc.)
    error_log TEXT,
    s3_key_bronze TEXT,
    s3_key_silver TEXT,
    s3_key_gold TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for performance
CREATE INDEX idx_system_slug_schedule ON file_registry (system_slug, schedule_interval);
CREATE INDEX idx_status ON file_registry (status);
CREATE INDEX idx_file_type ON file_registry (file_type);
CREATE INDEX idx_checksum ON file_registry (checksum);

-- Function to update 'updated_at' timestamp
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
   NEW.updated_at = NOW();
   RETURN NEW;
END;
$$ language 'plpgsql';

-- Trigger to automatically update 'updated_at' on row modification
CREATE TRIGGER update_file_registry_updated_at
BEFORE UPDATE ON file_registry
FOR EACH ROW
EXECUTE FUNCTION update_updated_at_column();
