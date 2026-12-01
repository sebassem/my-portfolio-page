"""
Cloud Firestore Backend for Rate Limiting
==========================================
Provides persistent rate limiting across Cloud Run cold starts and revisions
using Cloud Firestore (Native mode) via Application Default Credentials (ADC).
Stays well within the Firestore free tier for portfolio traffic.
"""

import os
import re
import time
from datetime import datetime, timezone
from typing import Optional, Tuple

from google.cloud import firestore
from limits.storage import Storage


class FirestoreStorage(Storage):
    """
    Custom rate limiter storage backend using Google Cloud Firestore.

    Mirrors AzureTableStorage's behavior while authenticating via ADC
    (Cloud Run attached service account or local gcloud ADC).
    """

    STORAGE_SCHEME = ["firestore"]

    def __init__(
        self,
        uri: str = None,
        collection_name: str = "ratelimits",
        project_id: Optional[str] = None,
        database: Optional[str] = None,
        **options,
    ):
        """
        Initialize Cloud Firestore rate-limit storage backend.

        Args:
            uri: Kept for limits.storage.Storage compatibility.
            collection_name: Firestore collection for rate limit documents.
            project_id: Optional GCP project ID (defaults to GCP_PROJECT_ID / ADC).
            database: Optional Firestore database name (defaults to "(default)").
            **options: Additional options (unused).
        """
        resolved_project = project_id or os.getenv("GCP_PROJECT_ID") or os.getenv("GOOGLE_CLOUD_PROJECT")
        resolved_db = database or os.getenv("FIRESTORE_DATABASE", "(default)")

        self.db = firestore.Client(project=resolved_project, database=resolved_db)
        self.collection = self.db.collection(collection_name)

    def _sanitize_key(self, key: str) -> str:
        """
        Extract client IP address from limits key for use as Firestore document ID.

        limits generates keys like: LIMITER_192.168.1.1__ask_3_1_day.
        Extracting the IP ensures changing rate limit rules doesn't create orphan docs.
        """
        # IPv4 match
        ipv4_match = re.search(r"(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})", key)
        if ipv4_match:
            return ipv4_match.group(1)

        # Fallback: sanitize characters disallowed in Firestore document IDs
        sanitized = re.sub(r"[/\\#?\[\]*]", "_", key)
        return sanitized[:150] or "unknown"

    def _get_doc(self, key: str) -> Optional[dict]:
        """Fetch document from Firestore, returning None if missing or expired."""
        try:
            doc_ref = self.collection.document(self._sanitize_key(key))
            snapshot = doc_ref.get()
            if not snapshot.exists:
                return None

            data = snapshot.to_dict() or {}
            if data.get("expiry") and data["expiry"] < time.time():
                doc_ref.delete()
                return None
            return data
        except Exception:
            return None

    def incr(self, key: str, expiry: int, elastic_expiry: bool = False, amount: int = 1) -> int:
        """Increment the counter for a rate limit key."""
        doc_ref = self.collection.document(self._sanitize_key(key))
        now = time.time()

        @firestore.transactional
        def _txn_incr(transaction: firestore.Transaction) -> int:
            snapshot = doc_ref.get(transaction=transaction)
            if snapshot.exists:
                data = snapshot.to_dict() or {}
                if data.get("expiry") and data["expiry"] >= now:
                    new_count = int(data.get("count", 0)) + amount
                    new_expiry = now + expiry if elastic_expiry else float(data.get("expiry", now + expiry))
                else:
                    new_count = amount
                    new_expiry = now + expiry
            else:
                new_count = amount
                new_expiry = now + expiry

            transaction.set(
                doc_ref,
                {
                    "count": new_count,
                    "expiry": new_expiry,
                    "updated": datetime.now(timezone.utc).isoformat(),
                },
            )
            return new_count

        transaction = self.db.transaction()
        return _txn_incr(transaction)

    def get(self, key: str) -> int:
        """Get the current counter value for a key."""
        data = self._get_doc(key)
        return int(data.get("count", 0)) if data else 0

    def get_expiry(self, key: str) -> int:
        """Get the expiry unix timestamp for a key."""
        data = self._get_doc(key)
        return int(data.get("expiry", 0)) if data else 0

    def check(self) -> bool:
        """Verify Firestore connectivity."""
        try:
            list(self.collection.limit(1).stream())
            return True
        except Exception:
            return False

    def reset(self) -> Optional[int]:
        """Delete all rate limit documents in the collection."""
        try:
            count = 0
            for doc in self.collection.stream():
                doc.reference.delete()
                count += 1
            return count
        except Exception:
            return None

    def clear(self, key: str) -> None:
        """Delete a specific rate limit document."""
        try:
            self.collection.document(self._sanitize_key(key)).delete()
        except Exception:
            pass

    @property
    def base_exceptions(self) -> Tuple[type, ...]:
        """Exceptions that trigger SlowAPI fallback behavior."""
        return (Exception,)

    def get_moving_window(self, key: str, limit: int, expiry: int) -> Tuple[int, int]:
        """Return (window_start_timestamp, current_count) for moving window checks."""
        data = self._get_doc(key)
        if data:
            window_start = int(data.get("expiry", time.time()) - expiry)
            return (window_start, int(data.get("count", 0)))
        return (int(time.time()), 0)
