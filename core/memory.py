import json
import time
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path

import yaml

from core.logger import logger


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = ROOT / "config" / "settings.yaml"
DEFAULT_CHROMA_PATH = ROOT / "data" / "chroma_memory"
MAX_CONVERSATION_HISTORY = 50


class EmbeddingClient:
    def __init__(self, host="http://127.0.0.1:11434", model="nomic-embed-text"):
        self.host = host.rstrip("/")
        self.model = model
        self._client = None

    @property
    def available(self):
        try:
            import requests
            r = requests.get(f"{self.host}/api/tags", timeout=3)
            return r.status_code == 200
        except Exception:
            return False

    def embed(self, text):
        import requests
        r = requests.post(
            f"{self.host}/api/embeddings",
            json={"model": self.model, "prompt": text},
            timeout=30,
        )
        r.raise_for_status()
        return r.json()["embedding"]

    def embed_many(self, texts):
        return [self.embed(t) for t in texts]


class FallbackStore:
    def __init__(self):
        self._collections = {}

    def get_or_create_collection(self, name):
        if name not in self._collections:
            self._collections[name] = []
        return self._collections[name]

    def add(self, collection_name, documents, metadatas, ids):
        coll = self.get_or_create_collection(collection_name)
        for doc, meta, doc_id in zip(documents, metadatas, ids):
            coll.append({"id": doc_id, "document": doc, "metadata": meta, "timestamp": time.time()})

    def query(self, collection_name, query_texts, n_results, where=None):
        coll = self.get_or_create_collection(collection_name)
        results = sorted(coll, key=lambda x: x["timestamp"], reverse=True)
        if where:
            filtered = []
            for r in results:
                matches = all(r["metadata"].get(k) == v for k, v in where.items())
                if matches:
                    filtered.append(r)
            results = filtered
        return {
            "ids": [[r["id"] for r in results[:n_results]]],
            "documents": [[r["document"] for r in results[:n_results]]],
            "metadatas": [[r["metadata"] for r in results[:n_results]]],
            "distances": [[0.0] * min(n_results, len(results))],
        }

    def count(self, collection_name):
        return len(self._collections.get(collection_name, []))

    def delete_collection(self, name):
        self._collections.pop(name, None)


class Memory:
    def __init__(self, config_path=None):
        if config_path is None:
            config_path = DEFAULT_CONFIG_PATH
        if isinstance(config_path, (str, Path)):
            with open(config_path, "r") as f:
                self.config = yaml.safe_load(f)
        else:
            self.config = config_path

        ollama_cfg = self.config.get("ollama", {})
        self._embed_host = ollama_cfg.get("host", "http://127.0.0.1:11434")
        self._embed_model = ollama_cfg.get("embedding_model", "nomic-embed-text")

        memory_cfg = self.config.get("memory", {})
        chroma_path = Path(memory_cfg.get("chroma_path", DEFAULT_CHROMA_PATH))
        chroma_path.mkdir(parents=True, exist_ok=True)

        self._embedder = EmbeddingClient(self._embed_host, self._embed_model)
        self._store = self._init_store(chroma_path)
        self._conversation_history = deque(maxlen=MAX_CONVERSATION_HISTORY)

        logger.info(
            f"Memory initialized: store={type(self._store).__name__}, "
            f"embedder={self._embed_model}"
        )

    def _init_store(self, chroma_path):
        try:
            import chromadb
            client = chromadb.PersistentClient(path=str(chroma_path))
            logger.info(f"ChromaDB persistent store at {chroma_path}")
            return ChromaStore(client, self._embedder)
        except ImportError:
            logger.warning("chromadb not installed, using in-memory fallback")
            return FallbackStoreWrapper(self._embedder)
        except Exception as e:
            logger.warning(f"ChromaDB init failed ({e}), using in-memory fallback")
            return FallbackStoreWrapper(self._embedder)

    def save_fact(self, fact, importance=5, source="user"):
        try:
            embedding = self._embedder.embed(fact)
        except Exception as e:
            logger.warning(f"Embedding failed for fact, skipping: {e}")
            return False
        doc_id = str(uuid.uuid4())
        metadata = {
            "type": "fact",
            "importance": importance,
            "source": source,
            "timestamp": time.time(),
            "access_count": 0,
        }
        self._store.add("facts", [fact], [metadata], [doc_id], [embedding])
        logger.info(f"Saved fact: {fact[:60]}...")
        return True

    def get_context(self, query, limit=3):
        try:
            embedding = self._embedder.embed(query)
        except Exception as e:
            logger.warning(f"Embedding failed for query, using recent history: {e}")
            return self._get_recent_context(limit)
        try:
            results = self._store.query("facts", embedding, n_results=limit)
            facts = results["documents"][0] if results.get("documents") else []
            # Boost access count for retrieved items
            for meta_list in results.get("metadatas", [[]]):
                for meta in meta_list:
                    if isinstance(meta, dict):
                        meta["access_count"] = meta.get("access_count", 0) + 1
            return facts
        except Exception as e:
            logger.warning(f"Fact retrieval failed: {e}")
            return self._get_recent_context(limit)

    def get_formatted_memory(self, query="", limit=5):
        context = self.get_context(query, limit)
        if not context:
            return ""
        lines = []
        for i, fact in enumerate(context, 1):
            lines.append(f"{i}. {fact}")
        return "Relevant memories:\n" + "\n".join(lines)

    def record_conversation(self, user_text, assistant_text):
        entry = {
            "role": "user",
            "content": user_text,
            "timestamp": time.time(),
        }
        self._conversation_history.append(entry)
        entry = {
            "role": "assistant",
            "content": assistant_text,
            "timestamp": time.time(),
        }
        self._conversation_history.append(entry)
        combined = f"User: {user_text}\nAssistant: {assistant_text}"
        try:
            embedding = self._embedder.embed(combined)
        except Exception as e:
            logger.debug(f"Embedding failed for conversation: {e}")
            return
        doc_id = str(uuid.uuid4())
        metadata = {
            "type": "conversation",
            "timestamp": time.time(),
        }
        self._store.add("conversations", [combined], [metadata], [doc_id], [embedding])

    def record_task(self, intent, result):
        summary = f"Task: {intent} -> {result}"
        try:
            embedding = self._embedder.embed(summary)
        except Exception as e:
            logger.debug(f"Embedding failed for task: {e}")
            return
        doc_id = str(uuid.uuid4())
        metadata = {
            "type": "task",
            "intent": intent,
            "timestamp": time.time(),
        }
        self._store.add("tasks", [summary], [metadata], [doc_id], [embedding])

    def search(self, query, collection="facts", limit=5):
        try:
            embedding = self._embedder.embed(query)
        except Exception as e:
            logger.warning(f"Embedding failed: {e}")
            return []
        try:
            results = self._store.query(collection, embedding, n_results=limit)
            return results["documents"][0] if results.get("documents") else []
        except Exception as e:
            logger.warning(f"Search failed: {e}")
            return []

    def get_conversation_history(self, limit=10):
        entries = list(self._conversation_history)
        return entries[-limit:] if limit else entries

    def get_recent_facts(self, limit=5):
        return self._store.get_recent("facts", limit)

    def forget(self, fact_text):
        self._store.delete_by_content("facts", fact_text)

    def clear_all(self):
        self._store.clear("facts")
        self._store.clear("conversations")
        self._store.clear("tasks")
        self._conversation_history.clear()

    @property
    def stats(self):
        return {
            "facts": self._store.count("facts"),
            "conversations": self._store.count("conversations"),
            "tasks": self._store.count("tasks"),
            "history_turns": len(self._conversation_history),
            "store_type": type(self._store).__name__,
            "embedder_model": self._embed_model,
        }

    def _get_recent_context(self, limit=3):
        return [e["content"] for e in list(self._conversation_history)[-limit:] if e["role"] == "user"]


class ChromaStore:
    def __init__(self, client, embedder):
        self._client = client
        self._embedder = embedder
        self._collections = {}

    def _collection(self, name):
        if name not in self._collections:
            self._collections[name] = self._client.get_or_create_collection(name)
        return self._collections[name]

    def add(self, collection_name, documents, metadatas, ids, embeddings):
        coll = self._collection(collection_name)
        coll.add(
            documents=documents,
            metadatas=metadatas,
            ids=ids,
            embeddings=embeddings,
        )

    def query(self, collection_name, embedding, n_results=5, where=None):
        coll = self._collection(collection_name)
        kwargs = {
            "query_embeddings": [embedding],
            "n_results": n_results,
        }
        if where:
            kwargs["where"] = where
        return coll.query(**kwargs)

    def count(self, collection_name):
        return self._collection(collection_name).count()

    def get_recent(self, collection_name, limit=5):
        coll = self._collection(collection_name)
        results = coll.get(limit=limit)
        return results.get("documents", [])

    def delete_by_content(self, collection_name, content):
        coll = self._collection(collection_name)
        results = coll.get()
        if not results or not results.get("documents"):
            return
        for doc, doc_id in zip(results["documents"], results["ids"]):
            if content in doc:
                coll.delete(ids=[doc_id])

    def clear(self, collection_name):
        try:
            self._client.delete_collection(collection_name)
            self._collections.pop(collection_name, None)
        except Exception:
            pass


class FallbackStoreWrapper:
    def __init__(self, embedder):
        self._embedder = embedder
        self._store = FallbackStore()

    def add(self, collection_name, documents, metadatas, ids, embeddings):
        self._store.add(collection_name, documents, metadatas, ids)

    def query(self, collection_name, embedding, n_results=5, where=None):
        return self._store.query(collection_name, [""], n_results, where=where)

    def count(self, collection_name):
        return self._store.count(collection_name)

    def get_recent(self, collection_name, limit=5):
        coll = self._store.get_or_create_collection(collection_name)
        recent = sorted(coll, key=lambda x: x["timestamp"], reverse=True)
        return [r["document"] for r in recent[:limit]]

    def delete_by_content(self, collection_name, content):
        coll = self._store.get_or_create_collection(collection_name)
        self._store._collections[collection_name] = [
            r for r in coll if content not in r["document"]
        ]

    def clear(self, collection_name):
        self._store.delete_collection(collection_name)
