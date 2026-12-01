# Seif's AI-Powered Portfolio

A personal portfolio website with an AI assistant that answers questions about Seif's professional expertise. Built with Astro 5, FastAPI, Gemini platform, and Cloud Firestore, and deployed on Google Cloud Run behind Cloudflare.

![Google Cloud](https://img.shields.io/badge/Google%20Cloud-4285F4?style=flat&logo=google-cloud&logoColor=white)
![Terraform](https://img.shields.io/badge/Terraform-844FBA?style=flat&logo=terraform&logoColor=white)
![Astro](https://img.shields.io/badge/Astro-FF5D01?style=flat&logo=astro&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?style=flat&logo=python&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat&logo=typescript&logoColor=white)

## Architecture

This project consists of three main components running on Google Cloud Run (`europe-west1`):

![seifbassem.com High-Level Google Cloud Architecture](docs/architecture.png)

*Editable diagram source: [docs/architecture.drawio](docs/architecture.drawio) (open in [draw.io](https://app.diagrams.net/) or VS Code Draw.io Integration).*

### Frontend (`/astro`)
- **Framework**: [Astro 5](https://astro.build/) with Node.js SSR (`@astrojs/node`)
- **Styling**: Tailwind CSS v4 (Neo-brutalist theme)
- **Features**:
  - Portfolio showcase with filterable timeline and modals
  - Dynamic latest blog posts feed from `blog.seifbassem.com/posts.json`
  - Real-time AI chat proxy (`/api/ask`, `/api/warmup`) authenticating to the private backend using short-lived Google OIDC ID tokens

### Backend API (`/app`)
- **Framework**: FastAPI with Python 3.12 (private IAM-only Cloud Run service)
- **AI/ML Stack (Gemini platform via `google-genai`)**:
  - **Stage 1 Classification**: `gemini-3.5-flash-lite` (filters off-topic questions before RAG)
  - **Stage 2 RAG Streaming**: `gemini-3.8-flash` (`thinking_level=LOW`, parameterized via `GEMINI_MODEL` env var / Terraform)
  - **Embeddings**: `text-embedding-005` (768 dimensions)
  - **Vector Search**: Cloud Firestore Native Vector Search (`find_nearest`, `COSINE` distance)
- **Features**:
  - Server-Sent Events (SSE) for streaming responses
  - Persistent per-IP rate limiting backed by Cloud Firestore (`3/day` default)
  - Prompt injection input sanitization and in-memory TTL response caching
  - Strictly `==`-pinned dependencies (`app/requirements.txt`)

### Infrastructure (`/infra/terraform`)
- **IaC**: Terraform with GCS remote state
- **Bootstrap**: One-time [bootstrap-github.sh](infra/terraform/bootstrap-github.sh) script for keyless GitHub Actions Workload Identity Federation (WIF) and private GCS state bucket
- **Services**:
  - Cloud Run v2 (`portfolio-web` public, `portfolio-api` private IAM-only)
  - Artifact Registry (private Docker repo with automated cleanup policy)
  - Cloud Firestore (Native mode + 768-dim vector index)
  - Gemini platform (ADC via least-privilege service accounts)

## Project Structure

```
├── .github/workflows/
│   ├── deploy.yml                # Path-filtered CI/CD (API, Astro web, Firestore RAG ingest)
│   └── terraform.yml             # Manual Terraform plan / apply / destroy
│
├── app/                          # Python FastAPI backend
│   ├── main.py                   # FastAPI application (Gemini platform + Firestore)
│   ├── prompts.yaml              # AI system prompts configuration
│   ├── requirements.in           # Direct pinned dependencies
│   ├── requirements.txt          # Full strictly pinned lockfile
│   ├── Dockerfile                # Multi-stage non-root Python container
│   ├── scripts/
│   │   └── ingest_portfolio.py   # Chunks & embeds Markdown + PDF files into Firestore
│   ├── services/
│   │   ├── rag.py                # Firestore native vector search retrieval
│   │   ├── sanitization.py       # Prompt injection sanitization
│   │   └── streaming.py          # SSE streaming utilities
│   └── storage/
│       └── firestore_storage.py  # SlowAPI persistent rate limiting via Firestore
│
├── astro/                        # Astro 5 SSR frontend
│   ├── src/
│   │   ├── components/           # UI components
│   │   ├── content/portfolio/    # Portfolio Markdown files + resume PDF
│   │   ├── pages/api/            # SSR proxy routes (/api/ask, /api/warmup)
│   │   └── utils/cloudRunAuth.ts # Cloud Run OIDC ID token fetcher & cache
│   ├── Dockerfile                # Multi-stage non-root Node.js container
│   └── astro.config.mjs
│
└── infra/terraform/              # Google Cloud Terraform configuration
    ├── bootstrap-github.sh       # One-time WIF OIDC + GCS state bucket bootstrap
    ├── main.tf                   # Cloud Run, Artifact Registry, Firestore, IAM
    ├── variables.tf              # Parameterized model & region configuration
    ├── outputs.tf                # Service URLs & Artifact Registry outputs
    └── versions.tf               # Provider & GCS remote state backend
```

## Deployment & Operations

See [infra/terraform/README.md](infra/terraform/README.md) for full setup, model switching, and custom domain cutover instructions.

## License

See [LICENSE](LICENSE) for details.

## Author

**Seif Bassem** - Cloud Solution Architect

- Website: [seifbassem.com](https://seifbassem.com)
- Blog: [blog.seifbassem.com](https://blog.seifbassem.com)
- GitHub: [@sebassem](https://github.com/sebassem)
