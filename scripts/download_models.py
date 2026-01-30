
import spacy
from presidio_analyzer.downloader import Downloader

# --- Spacy ---
# This downloads the 'en_core_web_sm' model.
# The downloaded package will be stored in your Python site-packages.
# You need to locate it and copy the 'en_core_web_sm' directory to
# a 'models/spacy' directory in the project root.
print("Downloading Spacy model...")
spacy.cli.download("en_core_web_sm")
print("Spacy model 'en_core_web_sm' downloaded.")
print("ACTION REQUIRED: Find the 'en_core_web_sm' directory in your python environment and copy it to 'models/spacy'.")


# --- Presidio ---
# Presidio's downloader will place the models in a standard location.
# We are just ensuring they are downloaded. The application will need
# to be configured to find them if they are moved to a custom directory.
print("\nDownloading Presidio models...")
downloader = Downloader()
downloader.download_all()
print("Presidio models downloaded.")
print("NOTE: Presidio models are typically downloaded to the user's home directory or site-packages. For a true air-gapped deployment, these would need to be packaged and located by the app.")

# --- Natasha ---
# Natasha's models are generally included with the library, so an explicit
# download is not typically required. If you needed special embeddings,
# you would handle that here.

print("\n--- All models downloaded ---")
