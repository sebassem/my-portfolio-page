"""
Firestore Native Vector Search RAG Service
==========================================
Retrieves relevant portfolio chunks from Cloud Firestore using Vertex AI
text-embedding-005 (768-dim) embeddings and Firestore find_nearest() COSINE
similarity search.
"""

import os
from typing import List, Optional

from google import genai
from google.cloud import firestore
from google.cloud.firestore_v1.base_vector_query import DistanceMeasure
from google.cloud.firestore_v1.vector import Vector
from google.genai import types


DEFAULT_COLLECTION = "portfolio_chunks"
DEFAULT_EMBEDDING_MODEL = "text-embedding-005"
DEFAULT_EMBEDDING_DIM = 768


class FirestoreRAGService:
    """RAG retrieval service backed by Vertex AI embeddings and Firestore vector search."""

    def __init__(
        self,
        project_id: Optional[str] = None,
        embedding_location: Optional[str] = None,
        embedding_model: Optional[str] = None,
        firestore_database: Optional[str] = None,
        collection_name: str = DEFAULT_COLLECTION,
    ):
        self.project_id = project_id or os.getenv("GCP_PROJECT_ID") or os.getenv("GOOGLE_CLOUD_PROJECT")
        self.embedding_location = embedding_location or os.getenv("EMBEDDING_LOCATION", "europe-west1")
        self.embedding_model = embedding_model or os.getenv("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
        self.firestore_database = firestore_database or os.getenv("FIRESTORE_DATABASE", "(default)")
        self.collection_name = collection_name

        self._genai_client: Optional[genai.Client] = None
        self._db: Optional[firestore.Client] = None

    def _get_genai_client(self) -> genai.Client:
        if self._genai_client is None:
            self._genai_client = genai.Client(
                vertexai=True,
                project=self.project_id,
                location=self.embedding_location,
            )
        return self._genai_client

    def _get_db(self) -> firestore.Client:
        if self._db is None:
            self._db = firestore.Client(
                project=self.project_id,
                database=self.firestore_database,
            )
        return self._db

    def embed_query(self, text: str) -> List[float]:
        """Generate a 768-dimensional query embedding via Vertex AI."""
        client = self._get_genai_client()
        response = client.models.embed_content(
            model=self.embedding_model,
            contents=text,
            config=types.EmbedContentConfig(
                task_type="RETRIEVAL_QUERY",
                output_dimensionality=DEFAULT_EMBEDDING_DIM,
            ),
        )
        return list(response.embeddings[0].values)

    def retrieve_context(self, query: str, top_k: int = 5) -> str:
        """
        Retrieve the top-k most similar portfolio chunks using Firestore
        native vector search (COSINE distance).
        """
        if not self.project_id:
            print("⚠️ GCP_PROJECT_ID not set; skipping Firestore RAG retrieval.")
            return ""

        try:
            query_embedding = self.embed_query(query)
            collection = self._get_db().collection(self.collection_name)

            vector_query = collection.find_nearest(
                vector_field="embedding",
                query_vector=Vector(query_embedding),
                distance_measure=DistanceMeasure.COSINE,
                limit=top_k,
            )

            docs = list(vector_query.stream())
            chunks: List[str] = []
            for doc in docs:
                data = doc.to_dict() or {}
                chunk_text = data.get("chunk", "").strip()
                if chunk_text:
                    source = data.get("source", "")
                    if source:
                        chunks.append(f"[Source: {source}]\n{chunk_text}")
                    else:
                        chunks.append(chunk_text)

            total_chars = sum(len(c) for c in chunks)
            print(f"🔍 Firestore Vector Search: {len(docs)} results, {len(chunks)} chunks, {total_chars} chars")
            return "\n\n".join(chunks)

        except Exception as e:
            print(f"❌ Firestore vector search error: {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()
            return ""
