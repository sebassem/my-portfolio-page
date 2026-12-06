"""
Seif's AI Assistant API (Google Cloud Run + Vertex AI Edition)
==============================================================
Parallel GCP FastAPI backend designed to run on Google Cloud Run alongside
the existing Azure Container Apps deployment during testing and cutover.

Architecture:
- Vertex AI (google-genai SDK via ADC):
  - Stage 1 Classification: gemini-3.5-flash-lite (configurable via GEMINI_CLASSIFIER_MODEL)
  - Stage 2 RAG Streaming:  gemini-3.8-flash or gemini-4-hydrogen (configurable via GEMINI_MODEL)
  - Embeddings:             text-embedding-005 (768-dim)
- Cloud Firestore (Native mode):
  - Vector search (find_nearest COSINE) for portfolio RAG chunks
  - Persistent per-IP rate limiting (SlowAPI + FirestoreStorage)
- Server-Sent Events (SSE) for real-time streaming responses
"""

import os
import random
import time
from pathlib import Path
from typing import AsyncGenerator, Dict, List, Optional, Tuple

import limits.storage as limits_storage
import yaml
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from google import genai
from google.genai import types
from limits.strategies import FixedWindowRateLimiter
from pydantic import BaseModel
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

# Local imports (shared with Azure implementation)
from services.rag import FirestoreRAGService
from services.sanitization import sanitize_input
from services.streaming import (
    create_fun_message_stream,
    get_sse_headers,
    sse_message,
)
from storage.firestore_storage import FirestoreStorage

# Load environment variables from .env file (for local development)
load_dotenv()


# =============================================================================
# Configuration Constants
# =============================================================================

GCP_PROJECT_ID = os.getenv("GCP_PROJECT_ID") or os.getenv("GOOGLE_CLOUD_PROJECT")
VERTEX_AI_LOCATION = os.getenv("VERTEX_AI_LOCATION", "global")
EMBEDDING_LOCATION = os.getenv("EMBEDDING_LOCATION", "europe-west1")

# Models (easily swappable via Cloud Run env vars without code changes)
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_CLASSIFIER_MODEL = os.getenv("GEMINI_CLASSIFIER_MODEL", "gemini-3.5-flash-lite")
GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "LOW").upper()
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-005")

# Cache TTL in seconds (default: 1 hour, in-memory per container instance)
CACHE_TTL = int(os.getenv("CACHE_TTL_SECONDS", "3600"))

# Rate limit per client IP (default: 3 requests per day)
RATE_LIMIT = os.getenv("RATE_LIMIT", "3/day")

# Global daily circuit-breaker across all IPs (protects against distributed botnets)
GLOBAL_DAILY_LIMIT = int(os.getenv("GLOBAL_DAILY_LIMIT", "100"))

# Maximum question length (matches client-side validation)
MAX_QUESTION_LENGTH = 4000

# Number of vector chunks to retrieve from Firestore
SEARCH_TOP_K = 5


# =============================================================================
# Response Messages
# =============================================================================

RATE_LIMIT_MESSAGES: List[str] = [
    "🎫 Whoa, you've used all your questions for today! Seif's AI assistant needs a breather. Come back tomorrow or just reach out to Seif directly!",
    "🏆 Achievement unlocked: Power User! You've hit your daily limit. The AI needs to recharge - try again tomorrow or contact Seif!",
    "📊 Plot twist: You're so curious that you've maxed out your daily quota! Come back tomorrow, or skip the queue and email Seif directly.",
    "⏰ Time flies when you're having fun! You've asked enough questions for today. The counter resets tomorrow - or just reach out to Seif now!",
    "🎯 Hat trick! You've hit your daily limit. Either you really like this AI, or you really want to hire Seif. Why not contact him directly?",
    "🔋 Battery low! This AI runs on limited daily juice. Recharge tomorrow or go straight to the source - Seif himself!",
    "🎪 The show's over for today! Come back tomorrow for more, or get a private show by contacting Seif directly!",
    "🚦 Red light! You've crossed the finish line for today. Pit stop until tomorrow, or take the direct route to Seif's inbox!",
]


# =============================================================================
# Prompt Configuration
# =============================================================================

def load_prompts(prompts_path: Optional[str] = None) -> Dict:
    """Load system prompts from prompts.yaml."""
    if prompts_path is None:
        prompts_path = os.getenv("PROMPTS_FILE_PATH", str(Path(__file__).parent / "prompts.yaml"))

    with open(prompts_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


PROMPTS = load_prompts()
ASSISTANT_PROMPT = PROMPTS["assistant_prompt"]
CLASSIFICATION_PROMPT = PROMPTS["classification_prompt"]


# =============================================================================
# Vertex AI & Firestore Clients (Lazy-Initialized for Fast Cold Starts)
# =============================================================================

_genai_client: Optional[genai.Client] = None


def get_genai_client() -> genai.Client:
    """Return a cached Google Gen AI client configured for Vertex AI via ADC."""
    global _genai_client
    if _genai_client is None:
        if not GCP_PROJECT_ID:
            raise RuntimeError("GCP_PROJECT_ID environment variable is required for Vertex AI")
        _genai_client = genai.Client(
            vertexai=True,
            project=GCP_PROJECT_ID,
            location=VERTEX_AI_LOCATION,
        )
    return _genai_client


rag_service = FirestoreRAGService(
    project_id=GCP_PROJECT_ID,
    embedding_location=EMBEDDING_LOCATION,
    embedding_model=EMBEDDING_MODEL,
)

# Simple in-memory TTL cache for identical questions (key -> (expires_at, full_response))
_response_cache: Dict[str, Tuple[float, str]] = {}


def get_cached_response(question: str) -> Optional[str]:
    key = question.strip().lower()
    entry = _response_cache.get(key)
    if not entry:
        return None
    expires_at, text = entry
    if time.time() > expires_at:
        _response_cache.pop(key, None)
        return None
    return text


def set_cached_response(question: str, text: str) -> None:
    if len(_response_cache) > 256:
        _response_cache.clear()
    _response_cache[question.strip().lower()] = (time.time() + CACHE_TTL, text)


# =============================================================================
# Rate Limiting Configuration
# =============================================================================

def get_client_ip(request: Request) -> str:
    """
    Extract the real client IP address from trusted proxy headers.

    Priority order:
    1. CF-Connecting-IP (Cloudflare verified client IP)
    2. X-Real-IP
    3. X-Forwarded-For (first IP)
    4. Direct connection IP
    """
    cf_connecting_ip = request.headers.get("cf-connecting-ip")
    if cf_connecting_ip:
        return cf_connecting_ip.strip()

    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()

    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()

    return get_remote_address(request)


limits_storage.SCHEMES["firestore"] = FirestoreStorage


def create_limiter() -> Limiter:
    """Create rate limiter backed by Cloud Firestore when GCP_PROJECT_ID is configured."""
    if GCP_PROJECT_ID:
        try:
            print(f"🔄 Connecting to Cloud Firestore for rate limiting (project: {GCP_PROJECT_ID})...")
            fs_storage = FirestoreStorage(uri="firestore://", project_id=GCP_PROJECT_ID)
            if fs_storage.check():
                print(f"✅ Using Cloud Firestore for rate limiting (project: {GCP_PROJECT_ID})")
                new_limiter = Limiter(key_func=get_client_ip, storage_uri="memory://")
                new_limiter._storage = fs_storage
                new_limiter._limiter = FixedWindowRateLimiter(fs_storage)
                return new_limiter
            print("⚠️ Cloud Firestore check failed, falling back to in-memory rate limiting")
        except Exception as e:
            print(f"⚠️ Failed to initialize Cloud Firestore rate limiter: {e}")
            print("⚠️ Falling back to in-memory rate limiting")

    print("⚠️ Using in-memory rate limiting (will reset on container restart)")
    return Limiter(key_func=get_client_ip)


limiter = create_limiter()


# =============================================================================
# Core AI Functions (Vertex AI Gemini 3.8 Flash / Gemini 4 Hydrogen)
# =============================================================================

def is_rate_limit_error(exception: Exception) -> bool:
    """Check if an exception represents a 429 / RESOURCE_EXHAUSTED error."""
    error_str = str(exception).lower()
    return "429" in error_str or "resource_exhausted" in error_str or "rate limit" in error_str


def _build_generation_config(
    system_instruction: Optional[str] = None,
    max_output_tokens: int = 1024,
    thinking_level: Optional[str] = None,
) -> types.GenerateContentConfig:
    """
    Build GenerateContentConfig following Gemini 3.8 / Gemini 4 API rules:
    - Uses thinking_level (LOW, MEDIUM, HIGH) instead of deprecated thinking_budget.
    - Omits deprecated/unsupported sampling parameters (temperature, top_p, top_k,
      frequency_penalty, presence_penalty, candidate_count).
    """
    kwargs: Dict = {"max_output_tokens": max_output_tokens}
    if system_instruction:
        kwargs["system_instruction"] = system_instruction
    if thinking_level:
        kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=thinking_level)
    return types.GenerateContentConfig(**kwargs)


async def classify_question(question: str) -> bool:
    """
    Stage 1 lightweight classification to filter off-topic questions before RAG.
    Uses GEMINI_CLASSIFIER_MODEL (default: gemini-3.5-flash-lite).
    """
    try:
        client = get_genai_client()
        classification_message = CLASSIFICATION_PROMPT.format(question=question)

        # Avoid passing thinking_level if using a flash-lite model that doesn't require it,
        # or pass LOW if the configured classifier is a Gemini 3.8 / 4 model.
        classifier_thinking = "LOW" if any(
            prefix in GEMINI_CLASSIFIER_MODEL for prefix in ("gemini-3.8", "gemini-4")
        ) else None

        response = await client.aio.models.generate_content(
            model=GEMINI_CLASSIFIER_MODEL,
            contents=classification_message,
            config=_build_generation_config(
                max_output_tokens=10,
                thinking_level=classifier_thinking,
            ),
        )

        content = (response.text or "").strip().upper()
        print(f"🏷️ Raw classification response ({GEMINI_CLASSIFIER_MODEL}): {content}")

        is_relevant = not ("FALSE" in content or "OFF_TOPIC" in content or "OFF-TOPIC" in content)
        print(f"🏷️ Classification: '{question[:50]}...' -> is_relevant={is_relevant}")
        return is_relevant

    except Exception as e:
        print(f"⚠️ Classification error: {e}. Defaulting to relevant (will use RAG).")
        return True


async def stream_ai_response(question: str) -> AsyncGenerator[str, None]:
    """
    Two-stage AI pipeline streaming SSE chunks:
    1. Lightweight classification (filter off-topic questions)
    2. Firestore Vector Search RAG + Vertex AI Gemini streaming
    """
    # Check cache first for repeated identical questions
    cached = get_cached_response(question)
    if cached:
        print(f"⚡ Serving cached response for: '{question[:50]}...'")
        yield sse_message(content=cached)
        yield sse_message(done=True)
        return

    # Stage 1: Lightweight classification
    is_relevant = await classify_question(question)

    if not is_relevant:
        print(f"⏭️ Skipping RAG for off-topic question: '{question[:50]}...'")
        async for msg in create_fun_message_stream():
            yield msg
        return

    # Stage 2: Retrieve relevant chunks via Firestore Vector Search
    context = rag_service.retrieve_context(question, top_k=SEARCH_TOP_K)
    if not context:
        print("⚠️ WARNING: No context retrieved from Firestore Vector Search")

    system_prompt = ASSISTANT_PROMPT.format(context=context)

    try:
        client = get_genai_client()
        config = _build_generation_config(
            system_instruction=system_prompt,
            max_output_tokens=1024,
            thinking_level=GEMINI_THINKING_LEVEL,
        )

        collected_chunks: List[str] = []
        stream = await client.aio.models.generate_content_stream(
            model=GEMINI_MODEL,
            contents=f"<user_question>\n{question}\n</user_question>",
            config=config,
        )

        async for chunk in stream:
            text = getattr(chunk, "text", None)
            if text:
                collected_chunks.append(text)
                yield sse_message(content=text)

        if collected_chunks:
            set_cached_response(question, "".join(collected_chunks))

        yield sse_message(done=True)

    except Exception as e:
        if is_rate_limit_error(e):
            print(f"Rate limit error during streaming: {e}")
            yield sse_message(error="rate_limited")
        else:
            print(f"LLM streaming error: {type(e).__name__}: {e}")
            yield sse_message(error="Something went wrong. Please try again later.")


def check_global_daily_limit() -> bool:
    """
    Increment and check the global daily request counter across all IPs.
    Returns True if within budget, False if the global daily circuit-breaker tripped.
    """
    if GLOBAL_DAILY_LIMIT <= 0:
        return True
    try:
        count = limiter._storage.incr("__global_daily__", expiry=86400)
        return count <= GLOBAL_DAILY_LIMIT
    except Exception as e:
        print(f"⚠️ Global daily limit check error: {e}")
        return True


# =============================================================================
# FastAPI Application Setup
# =============================================================================

app = FastAPI(
    title="Seif's AI Assistant API (GCP)",
    description="Gemini Platform + Firestore Vector Search assistant for seifbassem.com",
    version="3.0.0",
)


async def custom_rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Custom handler for rate limit exceeded errors."""
    return JSONResponse(
        status_code=429,
        content={
            "error": "rate_limit_exceeded",
            "message": random.choice(RATE_LIMIT_MESSAGES),
        },
    )


app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)
app.add_exception_handler(RateLimitExceeded, custom_rate_limit_handler)


class QuestionRequest(BaseModel):
    """Request body for the /ask endpoint."""
    question: str


@app.get("/")
async def root() -> Dict[str, str]:
    """Health check and warmup endpoint."""
    return {
        "status": "healthy",
        "message": "Seif's AI Assistant is running on Google Cloud Run!",
        "model": GEMINI_MODEL,
    }


@app.post("/ask")
@limiter.limit(RATE_LIMIT)
async def ask_question(request: Request, question_request: QuestionRequest):
    """Process a question and stream the AI response as Server-Sent Events."""
    question = question_request.question.strip()

    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    if len(question) > MAX_QUESTION_LENGTH:
        raise HTTPException(
            status_code=400,
            detail=f"Question too long (max {MAX_QUESTION_LENGTH} characters)",
        )

    question, is_suspicious = sanitize_input(question)

    if is_suspicious:
        client_ip = get_client_ip(request)
        print(f"⚠️ Suspicious input detected from {client_ip}: {question[:100]}...")
        return StreamingResponse(
            create_fun_message_stream(),
            media_type="text/event-stream",
            headers=get_sse_headers(),
        )

    if not check_global_daily_limit():
        print(f"🛑 Global daily limit ({GLOBAL_DAILY_LIMIT}) reached; rejecting request.")
        return JSONResponse(
            status_code=429,
            content={
                "error": "rate_limit_exceeded",
                "message": "Seif's AI assistant is super popular today and has hit its daily capacity! Please try again tomorrow or reach out to Seif directly.",
            },
        )

    return StreamingResponse(
        stream_ai_response(question),
        media_type="text/event-stream",
        headers=get_sse_headers(),
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8080"))
    uvicorn.run(app, host="0.0.0.0", port=port)
