import os
import tempfile

# Point the app at a throwaway data directory BEFORE app.config is imported.
os.environ["VOXNOTE_DATA_DIR"] = tempfile.mkdtemp(prefix="voxnote-test-")
