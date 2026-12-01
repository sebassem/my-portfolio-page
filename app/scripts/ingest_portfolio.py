"""
Portfolio Content Ingestion Script for Firestore Vector Search
==============================================================
Reads all Markdown (*.md) and PDF (*.pdf) files from astro/src/content/portfolio/,
splits them into overlapping chunks, generates 768-dim embeddings via Vertex AI
text-embedding-005, and syncs them into Cloud Firestore's `portfolio_chunks`
collection (removing stale chunks from deleted or updated files).

Usage:
    # Dry-run locally (no GCP credentials required)
    python app/scripts/ingest_portfolio.py --dry-run

    # Ingest into Firestore using ADC / WIF OIDC
    GCP_PROJECT_ID=my-project python app/scripts/ingest_portfolio.py
"""

import argparse
import hashlib
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

import yaml
from pypdf import PdfReader


DEFAULT_CONTENT_DIR = Path(__file__).resolve().parents[2] / "astro" / "src" / "content" / "portfolio"
DEFAULT_COLLECTION = "portfolio_chunks"
DEFAULT_EMBEDDING_MODEL = "text-embedding-005"
DEFAULT_EMBEDDING_DIM = 768
CHUNK_SIZE = 1200
CHUNK_OVERLAP = 200
EMBED_BATCH_SIZE = 20


def parse_markdown_file(path: Path) -> Tuple[str, str]:
    """Extract metadata header and body text from a Markdown file with optional YAML frontmatter."""
    raw = path.read_text(encoding="utf-8").strip()
    header_lines: List[str] = []
    body = raw

    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) == 3:
            try:
                frontmatter = yaml.safe_load(parts[1]) or {}
                if isinstance(frontmatter, dict):
                    for key in ("title", "category", "role", "date", "link", "url", "tags"):
                        val = frontmatter.get(key)
                        if val:
                            if isinstance(val, list):
                                val = ", ".join(str(v) for v in val)
                            header_lines.append(f"{key.capitalize()}: {val}")
            except yaml.YAMLError:
                pass
            body = parts[2].strip()

    header = "\n".join(header_lines)
    return header, body


def parse_pdf_file(path: Path) -> Tuple[str, str]:
    """Extract text from a PDF file using pypdf."""
    reader = PdfReader(str(path))
    pages: List[str] = []
    for page in reader.pages:
        text = (page.extract_text() or "").strip()
        if text:
            pages.append(text)
    header = f"Document: {path.name} (Resume / CV)"
    return header, "\n\n".join(pages)


def chunk_text(text: str, header: str = "", chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> List[str]:
    """Split text into overlapping chunks while respecting paragraph boundaries where possible."""
    cleaned = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not cleaned:
        return []

    prefix = f"{header}\n\n" if header else ""
    effective_limit = max(300, chunk_size - len(prefix))

    paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
    chunks: List[str] = []
    current = ""

    for para in paragraphs:
        if len(current) + len(para) + 2 <= effective_limit:
            current = f"{current}\n\n{para}".strip()
        else:
            if current:
                chunks.append(f"{prefix}{current}")
                # Seed next chunk with overlap tail
                tail = current[-overlap:].strip() if overlap > 0 and len(current) > overlap else ""
                current = f"{tail}\n\n{para}".strip() if tail else para
            else:
                current = para

            # Handle very long single paragraphs
            while len(current) > effective_limit:
                split_at = current.rfind(" ", 0, effective_limit)
                if split_at == -1:
                    split_at = effective_limit
                chunks.append(f"{prefix}{current[:split_at].strip()}")
                start_next = max(0, split_at - overlap)
                current = current[start_next:].strip()

    if current:
        chunks.append(f"{prefix}{current}")

    return chunks


def load_all_chunks(content_dir: Path) -> List[Dict]:
    """Scan content_dir for .md and .pdf files and produce chunk records."""
    records: List[Dict] = []
    files = sorted(
        [p for p in content_dir.iterdir() if p.is_file() and p.suffix.lower() in {".md", ".pdf"}]
    )

    for file_path in files:
        if file_path.suffix.lower() == ".md":
            header, body = parse_markdown_file(file_path)
        else:
            header, body = parse_pdf_file(file_path)

        chunks = chunk_text(body, header=header)
        for idx, text in enumerate(chunks):
            doc_id = hashlib.sha256(f"{file_path.name}::{idx}".encode("utf-8")).hexdigest()[:32]
            records.append(
                {
                    "id": doc_id,
                    "source": file_path.name,
                    "chunk_index": idx,
                    "chunk": text,
                }
            )

    return records


def ingest_to_firestore(
    records: List[Dict],
    project_id: str,
    embedding_location: str,
    embedding_model: str,
    firestore_database: str,
    collection_name: str,
) -> None:
    """Generate Vertex AI embeddings in batches and sync chunks to Firestore."""
    from google import genai
    from google.cloud import firestore
    from google.cloud.firestore_v1.vector import Vector
    from google.genai import types

    genai_client = genai.Client(
        vertexai=True,
        project=project_id,
        location=embedding_location,
    )
    db = firestore.Client(project=project_id, database=firestore_database)
    collection = db.collection(collection_name)

    now_iso = datetime.now(timezone.utc).isoformat()
    active_ids = {r["id"] for r in records}

    # Embed and upsert in batches
    for start in range(0, len(records), EMBED_BATCH_SIZE):
        batch_records = records[start : start + EMBED_BATCH_SIZE]
        texts = [r["chunk"] for r in batch_records]

        response = genai_client.models.embed_content(
            model=embedding_model,
            contents=texts,
            config=types.EmbedContentConfig(
                task_type="RETRIEVAL_DOCUMENT",
                output_dimensionality=DEFAULT_EMBEDDING_DIM,
            ),
        )

        write_batch = db.batch()
        for record, emb in zip(batch_records, response.embeddings):
            doc_ref = collection.document(record["id"])
            write_batch.set(
                doc_ref,
                {
                    "source": record["source"],
                    "chunk_index": record["chunk_index"],
                    "chunk": record["chunk"],
                    "embedding": Vector(list(emb.values)),
                    "updated_at": now_iso,
                },
            )
        write_batch.commit()
        print(f"✅ Upserted chunks {start + 1}..{start + len(batch_records)} / {len(records)}")

    # Delete stale chunks no longer present in the repository
    deleted = 0
    for existing in collection.select([]).stream():
        if existing.id not in active_ids:
            existing.reference.delete()
            deleted += 1

    print(f"🧹 Cleanup complete: removed {deleted} stale chunk(s). Total active chunks: {len(records)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest portfolio Markdown & PDF files into Firestore Vector Search.")
    parser.add_argument("--content-dir", type=Path, default=DEFAULT_CONTENT_DIR, help="Path to portfolio content dir")
    parser.add_argument("--collection", default=DEFAULT_COLLECTION, help="Firestore collection name")
    parser.add_argument("--dry-run", action="store_true", help="Parse and chunk files without calling GCP APIs")
    args = parser.parse_args()

    if not args.content_dir.exists():
        raise SystemExit(f"Content directory not found: {args.content_dir}")

    records = load_all_chunks(args.content_dir)
    sources = sorted({r["source"] for r in records})
    print(f"📄 Loaded {len(records)} chunks from {len(sources)} files in {args.content_dir}")

    if args.dry_run:
        for src in sources:
            count = sum(1 for r in records if r["source"] == src)
            print(f"   - {src}: {count} chunk(s)")
        print("✅ Dry-run complete (no GCP API calls made).")
        return

    project_id = os.getenv("GCP_PROJECT_ID") or os.getenv("GOOGLE_CLOUD_PROJECT")
    if not project_id:
        raise SystemExit("GCP_PROJECT_ID environment variable is required (or pass --dry-run).")

    embedding_location = os.getenv("EMBEDDING_LOCATION", "europe-west1")
    embedding_model = os.getenv("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
    firestore_database = os.getenv("FIRESTORE_DATABASE", "(default)")

    ingest_to_firestore(
        records=records,
        project_id=project_id,
        embedding_location=embedding_location,
        embedding_model=embedding_model,
        firestore_database=firestore_database,
        collection_name=args.collection,
    )


if __name__ == "__main__":
    main()
