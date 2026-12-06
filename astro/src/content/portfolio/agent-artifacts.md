---
name: "Agent Artifacts: Portable AI Skills, Agents & Plugins"
category: ["AI", "Community"]
cover: "/images/portfolio/agent-artifacts-banner.jpg"
link: "https://github.com/sebassem/agent-artifacts"
order: 1
featured: true
---

# Agent Artifacts: Portable AI Skills, Agents & Plugins

## Project Overview

An open-source, curated collection of portable AI agent building blocks that I actively build and use across modern agentic coding tools. The repository organizes reusable **Skills** (`SKILL.md` + supporting files), custom **Agent definitions**, and bundled **Plugins** so engineers can adopt practical AI workflows in seconds.

Designed to be tool-agnostic and portable across **Claude Code**, **OpenAI Codex**, **Gemini CLI**, and **Antigravity**, every artifact can be installed directly via the Skills CLI (`npx skills add sebassem/agent-artifacts`) or copied into a project's skills directory.

### Featured Skills

* **`think-with-me`** - An explicit-invocation (`/think-with-me`) coaching skill that helps AI guide you through architectural decisions, designs, and diagnoses instead of simply answering for you. Maintains a living thinking board and enforces one focused question per turn.
* **`task-preread`** - Researches and produces a concise, cited pre-read brief to get you into flow before starting a task, meeting, design review, or reply.

### Key Highlights

* **Cross-Tool Portability** - Works seamlessly across Claude Code, Codex, Gemini CLI, and Antigravity
* **One-Command Installation** - Install individual skills with `npx skills add sebassem/agent-artifacts --skill <name>`
* **Safe Invocation Controls** - Uses explicit-only triggers (`disable-model-invocation: true`) where appropriate so specialized coaching skills never hijack normal conversations
* **Modular Repository Layout** - Clean separation across `skills/`, `agents/`, and `plugins/` as the library grows

### Technologies & Ecosystem

* Agent Skills (`SKILL.md` standard)
* Claude Code, OpenAI Codex, Gemini CLI, Antigravity
* AI Agent Workflows & Patterns
* Open Source (GitHub)
