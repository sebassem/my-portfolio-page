"""
Portfolio Content Ingestion Script for Firestore Vector Search
==============================================================
Collects context from four sources of truth:
  1. Portfolio Markdown & PDFs: astro/src/content/portfolio/
  2. Dedicated AI knowledge files: app/knowledge/ (*.md, *.pdf, excluding README.md)
  3. Career timeline: astro/src/data/careerTimeline.ts
  4. Live blog posts feed: https://blog.seifbassem.com/posts.json

Splits content into overlapping chunks, computes a SHA-256 `content_hash` per
chunk so unchanged chunks are skipped, generates 768-dim embeddings via
`text-embedding-005` only for new or changed chunks, and removes stale chunks
from Cloud Firestore's `portfolio_chunks` collection.

Usage:
    # Dry-run locally (no GCP credentials required)
    python app/scripts/ingest_portfolio.py --dry-run

    # Ingest into Firestore using ADC / WIF OIDC
    GCP_PROJECT_ID=my-project python app/scripts/ingest_portfolio.py
"""

import argparse
import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml
from pypdf import PdfReader


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONTENT_DIR = REPO_ROOT / "astro" / "src" / "content" / "portfolio"
DEFAULT_KNOWLEDGE_DIR = REPO_ROOT / "app" / "knowledge"
DEFAULT_TIMELINE_FILE = REPO_ROOT / "astro" / "src" / "data" / "careerTimeline.ts"
DEFAULT_BLOG_POSTS_URL = "https://blog.seifbassem.com/posts.json"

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
                    for key in ("name", "title", "category", "role", "date", "link", "url", "tags"):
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


def parse_career_timeline_ts(path: Path) -> List[Dict]:
    """Parse career entries from astro/src/data/careerTimeline.ts without requiring Node."""
    if not path.exists():
        return []

    raw = path.read_text(encoding="utf-8")
    # Match each object block inside the exported careerTimeline array
    array_match = re.search(r"export\s+const\s+careerTimeline[^=]*=\s*\[(.*)\]\s*;", raw, re.DOTALL)
    if not array_match:
        return []

    body = array_match.group(1)
    entries: List[Dict] = []

    for block in re.finditer(r"\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", body, re.DOTALL):
        text = block.group(1)

        def _field(name: str) -> str:
            m = re.search(rf'\b{name}\s*:\s*"((?:[^"\\]|\\.)*)"', text)
            if not m:
                m = re.search(rf"\b{name}\s*:\s*'((?:[^'\\]|\\.)*)'", text)
            return m.group(1).strip() if m else ""

        company = _field("company")
        title = _field("title")
        year = _field("year")
        description = _field("description")

        highlights: List[str] = []
        hl_match = re.search(r"\bhighlights\s*:\s*\[(.*?)\]", text, re.DOTALL)
        if hl_match:
            for item in re.finditer(r'"((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\'', hl_match.group(1)):
                val = (item.group(1) or item.group(2) or "").strip()
                if val:
                    highlights.append(val)

        if company and title:
            entries.append(
                {
                    "company": company,
                    "title": title,
                    "year": year,
                    "description": description,
                    "highlights": highlights,
                }
            )

    return entries


def format_career_timeline_chunks(path: Path) -> List[Dict]:
    """Convert careerTimeline.ts entries into structured RAG chunk records."""
    entries = parse_career_timeline_ts(path)
    if not entries:
        return []

    sections: List[str] = []
    for entry in entries:
        lines = [
            f"Company: {entry['company']}",
            f"Role: {entry['title']}",
            f"Years: {entry['year']}",
        ]
        if entry["description"]:
            lines.append(f"Summary: {entry['description']}")
        if entry["highlights"]:
            lines.append("Highlights:")
            lines.extend(f"- {h}" for h in entry["highlights"])
        sections.append("\n".join(lines))

    full_text = "\n\n".join(sections)
    chunks = chunk_text(full_text, header="Career Timeline (Seif Bassem)")
    return _build_records("careerTimeline.ts", chunks)


def fetch_blog_posts(url: str, timeout: int = 10) -> List[Dict]:
    """Fetch published blog posts JSON feed from blog.seifbassem.com."""
    req = urllib.request.Request(url, headers={"User-Agent": "seif-portfolio-ingestor/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    return []


def format_blog_posts_chunks(posts: List[Dict], source_label: str = "blog.seifbassem.com/posts.json") -> List[Dict]:
    """Convert blog posts feed entries into searchable RAG chunk records."""
    if not posts:
        return []

    blocks: List[str] = []
    for post in posts:
        title = str(post.get("title", "")).strip()
        url = str(post.get("url", "")).strip()
        date = str(post.get("date", "")).strip()
        desc = str(post.get("description", "")).strip()
        tags = post.get("tags") or []
        tag_str = ", ".join(str(t) for t in tags) if isinstance(tags, list) else str(tags)

        if not title:
            continue

        lines = [f"Blog Post: {title}"]
        if date:
            lines.append(f"Date: {date}")
        if tag_str:
            lines.append(f"Tags: {tag_str}")
        if desc:
            lines.append(f"Summary: {desc}")
        if url:
            lines.append(f"URL: {url}")
        blocks.append("\n".join(lines))

    full_text = "\n\n".join(blocks)
    chunks = chunk_text(full_text, header="Published Technical Blog Posts (blog.seifbassem.com)")
    return _build_records(source_label, chunks)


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
                tail = current[-overlap:].strip() if overlap > 0 and len(current) > overlap else ""
                current = f"{tail}\n\n{para}".strip() if tail else para
            else:
                current = para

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


def _build_records(source: str, chunks: List[str]) -> List[Dict]:
    records: List[Dict] = []
    for idx, text in enumerate(chunks):
        doc_id = hashlib.sha256(f"{source}::{idx}".encode("utf-8")).hexdigest()[:32]
        content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        records.append(
            {
                "id": doc_id,
                "source": source,
                "chunk_index": idx,
                "chunk": text,
                "content_hash": content_hash,
            }
        )
    return records


def _load_directory_chunks(directory: Path, source_prefix: str = "", skip_readme: bool = False) -> List[Dict]:
    if not directory or not directory.exists():
        return []

    records: List[Dict] = []
    files = sorted(
        [p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in {".md", ".pdf"}]
    )

    for file_path in files:
        if skip_readme and file_path.name.lower() == "readme.md":
            continue

        if file_path.suffix.lower() == ".md":
            header, body = parse_markdown_file(file_path)
        else:
            header, body = parse_pdf_file(file_path)

        chunks = chunk_text(body, header=header)
        source_name = f"{source_prefix}{file_path.name}" if source_prefix else file_path.name
        records.extend(_build_records(source_name, chunks))

    return records


def load_all_chunks(
    content_dir: Path,
    knowledge_dir: Optional[Path] = None,
    timeline_file: Optional[Path] = None,
    blog_posts_url: Optional[str] = None,
) -> List[Dict]:
    """Load and chunk portfolio docs, knowledge docs, career timeline, and optional blog feed."""
    records: List[Dict] = []
    records.extend(_load_directory_chunks(content_dir))

    if knowledge_dir:
        records.extend(_load_directory_chunks(knowledge_dir, source_prefix="knowledge/", skip_readme=True))

    if timeline_file:
        records.extend(format_career_timeline_chunks(timeline_file))

    if blog_posts_url:
        try:
            posts = fetch_blog_posts(blog_posts_url)
            records.extend(format_blog_posts_chunks(posts))
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            print(f"⚠️ Skipping blog feed ({blog_posts_url}): {exc}")

    return records


def ingest_to_firestore(
    records: List[Dict],
    project_id: str,
    embedding_location: str,
    embedding_model: str,
    firestore_database: str,
    collection_name: str,
) -> None:
    """Incrementally embed only new/changed chunks and sync to Firestore."""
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

    # Fetch existing content hashes so unchanged chunks are not re-embedded
    existing_hashes: Dict[str, str] = {}
    for doc in collection.select(["content_hash"]).stream():
        data = doc.to_dict() or {}
        existing_hashes[doc.id] = str(data.get("content_hash", ""))

    to_upsert = [r for r in records if existing_hashes.get(r["id"]) != r["content_hash"]]
    skipped = len(records) - len(to_upsert)
    print(f"🔎 Change detection: {len(to_upsert)} new/changed chunk(s), {skipped} unchanged chunk(s) skipped.")

    for start in range(0, len(to_upsert), EMBED_BATCH_SIZE):
        batch_records = to_upsert[start : start + EMBED_BATCH_SIZE]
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
                    "content_hash": record["content_hash"],
                    "embedding": Vector(list(emb.values)),
                    "updated_at": now_iso,
                },
            )
        write_batch.commit()
        print(f"✅ Upserted chunks {start + 1}..{start + len(batch_records)} / {len(to_upsert)}")

    # Delete stale chunks no longer present in any source
    deleted = 0
    for existing_id in existing_hashes:
        if existing_id not in active_ids:
            collection.document(existing_id).delete()
            deleted += 1

    print(f"🧹 Cleanup complete: removed {deleted} stale chunk(s). Total active chunks: {len(records)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest portfolio, knowledge, timeline, and blog posts into Firestore Vector Search.")
    parser.add_argument("--content-dir", type=Path, default=DEFAULT_CONTENT_DIR, help="Path to portfolio content dir")
    parser.add_argument("--knowledge-dir", type=Path, default=DEFAULT_KNOWLEDGE_DIR, help="Path to plain-Markdown knowledge dir")
    parser.add_argument("--timeline-file", type=Path, default=DEFAULT_TIMELINE_FILE, help="Path to careerTimeline.ts")
    parser.add_argument("--blog-posts-url", default=os.getenv("BLOG_POSTS_URL", DEFAULT_BLOG_POSTS_URL), help="URL to blog posts.json feed")
    parser.add_argument("--skip-blog", action="store_true", help="Skip fetching remote blog posts.json feed")
    parser.add_argument("--collection", default=DEFAULT_COLLECTION, help="Firestore collection name")
    parser.add_argument("--dry-run", action="store_true", help="Parse and chunk files without calling GCP APIs")
    args = parser.parse_args()

    if not args.content_dir.exists():
        raise SystemExit(f"Content directory not found: {args.content_dir}")

    records = load_all_chunks(
        content_dir=args.content_dir,
        knowledge_dir=args.knowledge_dir,
        timeline_file=args.timeline_file,
        blog_posts_url=None if args.skip_blog else args.blog_posts_url,
    )
    sources = sorted({r["source"] for r in records})
    print(f"📄 Loaded {len(records)} chunks from {len(sources)} source(s)")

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
