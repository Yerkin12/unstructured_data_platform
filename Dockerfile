# Base image with a specific Python version
FROM python:3.10-slim

# Set the working directory in the container
WORKDIR /app

# Install system dependencies required for some Python packages
# Tesseract for OCR, poppler for PDF processing, ffmpeg for audio/video
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    poppler-utils \
    ffmpeg \
    libmagic1 \
    && rm -rf /var/lib/apt/lists/*

# Copy the local wheels and requirements file
COPY ./wheels/ /app/wheels/
COPY requirements.txt .

# Install Python dependencies from the local wheels folder (air-gapped install)
# This command tells pip to look for packages in the /app/wheels directory
# and not to connect to the Python Package Index (pypi.org)
RUN pip install --no-cache-dir --no-index --find-links=/app/wheels -r requirements.txt

# Copy local NLP models (e.g., for Spacy, Natasha) if any.
# This assumes you have a 'models' directory where you've pre-downloaded them.
# COPY ./models /app/models

# Copy the rest of the application code
COPY . /app

# Set environment variables from build arguments or use defaults
# These can be overridden at runtime (e.g., with docker run -e ... or docker-compose)
ARG POSTGRES_USER
ARG POSTGRES_PASSWORD
ARG POSTGRES_HOST
ARG POSTGRES_DB
ARG MINIO_ENDPOINT
ARG MINIO_ACCESS_KEY
ARG MINIO_SECRET_KEY

ENV POSTGRES_USER=${POSTGRES_USER:-user}
ENV POSTGRES_PASSWORD=${POSTGRES_PASSWORD:-password}
ENV POSTGRES_HOST=${POSTGRES_HOST:-postgres}
ENV POSTGRES_DB=${POSTGRES_DB:-unstructured_data_platform}
ENV MINIO_ENDPOINT=${MINIO_ENDPOINT:-minio:9000}
ENV MINIO_ACCESS_KEY=${MINIO_ACCESS_KEY:-minioadmin}
ENV MINIO_SECRET_KEY=${MINIO_SECRET_KEY:-minioadmin}

# Make scripts executable (if needed)
# RUN chmod +x /app/scripts/*.py

# Command to run when the container starts.
# This is just an example. You might want to run the scanner, the dag_generator,
# or start an Airflow webserver/scheduler depending on the container's role.
CMD ["bash"]
