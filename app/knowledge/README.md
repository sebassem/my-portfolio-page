# AI Assistant Knowledge Base

Any `.md` or `.pdf` file placed in this folder (other than this `README.md`) is automatically embedded and synced to Firestore Vector Search for the **Ask my AI Assistant** widget whenever changes are merged to `main`.

## How to update the AI Assistant's context
1. Edit `profile.md` (or add a new `.md` / `.pdf` file here, e.g. `talks-2027.md` or `certifications.md`).
2. Open a PR and merge to `main`.
3. GitHub Actions (`deploy.yml` -> `ingest-portfolio`) automatically embeds only changed chunks and cleans up stale ones.

Your career timeline (`astro/src/data/careerTimeline.ts`), portfolio items (`astro/src/content/portfolio/`), and blog posts (`https://blog.seifbassem.com/posts.json`) are also synced automatically.
