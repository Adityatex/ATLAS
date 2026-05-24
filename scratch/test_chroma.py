import chromadb
import sys

try:
    client = chromadb.PersistentClient(path="test_chroma")
    print(f"Successfully imported chromadb. Version: {chromadb.__version__}")
    collection = client.get_or_create_collection(name="test")
    print("Successfully created collection.")
except Exception as e:
    print(f"Error: {e}")
    sys.exit(1)
