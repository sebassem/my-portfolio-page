---
name: "Agent Artifacts: My day-to-day AI Skills, Agents & Plugins"
category: ["The Garage", "Community"]
cover: "https://images.seifbassem.com/images/Posts/agent-artifacts-repo/banner.jpg"
link: "https://github.com/sebassem/agent-artifacts"
order: 2
featured: true
labBadge: "GITHUB"
labType: "OPEN SOURCE"
labSummary: "Reusable AI Skills (think-with-me, task-preread), custom Agents, and Plugins for Claude Code, Gemini CLI, Codex, and Antigravity."
labCommand: "npx skills add sebassem/agent-artifacts"
labCta: "Explore Repo"
---

# Agent Artifacts: My day-to-day AI Skills, Agents & Plugins

## Overview

During my daily work and personal projects, I find myself wasting some good amount of my time doing certain tasks over and over again. Honestly, before AI, it didn't seem like a lot of wasted time, but now with everything moving very fast and the dynamics of work changing, I find myself needing to automate lots of those activities.

I open-sourced a repository where I publish a collection of AI building blocks that I actively build and use across various agentic tools and harnesses. The repository organizes reusable **Skills** (`SKILL.md` + supporting files), custom **Agent definitions**, and bundled **Plugins** so anyone can adopt practical AI workflows in seconds.

Every artifact can be installed directly via the Skills CLI (`npx skills add sebassem/agent-artifacts`) or copied into a project's skills directory.

### Featured Skills

* **`think-with-me`** - A coaching skill that helps AI guide you through architectural decisions, designs, and diagnoses instead of simply answering for you. Maintains a living thinking board and enforces one focused question per turn. If you are worried about AI affecting your cognitive capabilities, this skill will help you. 
* **`task-preread`** - Researches and produces a concise, cited pre-read brief to get you into flow before starting a task, meeting, design review, or reply.

### Key Highlights

* **Cross-Tool Portability** - Works seamlessly across Claude Code, Codex, Gemini CLI, and Antigravity
* **One-Command Installation** - Install individual skills with `npx skills add sebassem/agent-artifacts --skill <name>`
* **Safe Invocation Controls** - Uses explicit-only triggers (`disable-model-invocation: true`) where appropriate so specialized coaching skills never hijack normal conversations
* **Modular Repository Layout** - Clean separation across `skills/`, `agents/`, and `plugins/` as the library grows
