import ollama
import sys

client = ollama.Client(host='http://localhost:11434')
try:
    response = client.embeddings(model='nomic-embed-text', prompt='Hello, ATLAS.')
    if 'embedding' in response:
        print("Successfully generated embeddings with nomic-embed-text.")
    else:
        print("Failed to get embedding from response.")
except Exception as e:
    print(f"Error: {e}")
    sys.exit(1)
