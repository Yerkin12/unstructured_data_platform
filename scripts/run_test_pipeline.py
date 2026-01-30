
import argparse
from plugins.processors import AssetProcessor

def main():
    """
    A simple script to manually trigger the AssetProcessor for a given system_slug.
    This allows testing the core ETL pipeline without needing a full Airflow environment.
    """
    parser = argparse.ArgumentParser(description="Run the full ETL pipeline for a system slug.")
    parser.add_argument(
        "system_slug",
        type=str,
        help="The system_slug of the assets you want to process (must match what's in the database)."
    )
    args = parser.parse_args()

    print(f"--- Starting pipeline for system_slug: {args.system_slug} ---")
    
    # Instantiate the processor with the target slug
    processor = AssetProcessor(system_slug=args.system_slug)
    
    # Run the full Bronze -> Silver -> Gold pipeline for all 'NEW' assets
    processor.run_pipeline()
    
    print(f"--- Pipeline finished for system_slug: {args.system_slug} ---")

if __name__ == "__main__":
    main()
