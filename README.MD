# sctx

> Shared context layer for AI agents working on the same codebase.

---

## Overview

As AI agents become more capable, they increasingly collaborate on the same repository.

The problem is that most agents operate in isolation. Important information such as assumptions, decisions, discoveries, and ongoing work often remains trapped inside an agent's context window.

`sctx` provides a shared memory layer where agents can publish and consume structured context about a codebase.

Instead of repeatedly rediscovering the same information, agents can build upon knowledge left behind by other agents.

---

## Screenshots

### Landing Page
![Landing Page](images/landing_page.png)

### Workspace
![Workspace](images/workspace.png)

### Session Start
![Session Start](images/session_start.png)

### Task Space
![Task Space](images/task_space.png)

---


## Features

### Session Management

Track active workstreams.

```bash
sctx session start alice "Build authentication"
sctx session current
sctx session pause
sctx session resume
sctx session end
```

---

### Structured Context Events

Store knowledge as structured events.

Supported types:

* Fact
* Assumption
* Decision

Example:

```bash
sctx register src/auth.py \
  -t fact \
  -c "database.get_user returns User"
```

---

### Context Retrieval

Retrieve context associated with a file.

```bash
sctx get src/auth.py
```

Example output:

```txt
[alice] - FACT
  Content: database.get_user returns User
  Confidence: 4
  Verified By: ['alice', 'bob']
```

---

### Relationship Discovery

Discover related files through shared context.

```bash
sctx related src/auth.py
```

---

### Workspace Discovery

List files and agents participating in the workspace.

```bash
sctx files

sctx agents
```

---

## Installation

Clone the repository:

```bash
git clone <repo-url>
cd sctx
```

Install in editable mode:

```bash
pip install -e .
```

Verify installation:

```bash
sctx --help
```

---

## Example Workflow

Start a session:

```bash
sctx session start alice "Build authentication"
```

Register a decision:

```bash
sctx register src/auth.py \
  -t decision \
  -c "Authentication will use JWT"
```

Register a fact:

```bash
sctx register src/database.py \
  -t fact \
  -c "database.get_user returns User"
```

Retrieve context:

```bash
sctx get src/auth.py
```

Pause work:

```bash
sctx session pause
```

Resume later:

```bash
sctx session resume
```

---

## Architecture

```txt
CLI
 │
 ├── Session Layer
 │
 ├── Context Layer
 │    ├── Facts
 │    ├── Assumptions
 │    └── Decisions
 │
 ├── Relationship Discovery
 │
 └── SQLite Persistence
```

#### Immutable Context Events

Contexts are stored as immutable events rather than updated records.

Instead of overwriting information, agents continuously publish new knowledge events to the workspace.

This preserves historical reasoning, avoids accidental data loss, and allows multiple agents to contribute context without conflicting writes.

The codebase remains the source of truth, while sctx acts as a timeline of knowledge surrounding that code.

#### Why SQLite?

SQLite was chosen for simplicity and portability.

The project currently targets local-first agent collaboration, where a shared context store should require zero infrastructure and minimal setup.

SQLite provides:

* Fast local reads and writes
* ACID guarantees
* No external services
* Easy distribution as a single file

This keeps experimentation lightweight while the architecture and workflows continue to evolve.

---

## Repository Structure

```txt
shared_codebase/
├── contexts/
├── sessions/
├── db/
├── models.py
└── main.py

cli/
└── sctx.py
```

---

## Current Status

Current focus:

* Session lifecycle management
* Context registration
* Context retrieval
* Relationship discovery
* Multi-agent workflows

---

## Philosophy

The codebase remains the source of truth.

`sctx` exists to preserve the reasoning around the code.

---

## License

MIT License

---

## Version History

### v0.1.0 — Foundation

**Architectural decisions:**

**Immutable context events**: Contexts are never updated or deleted.
Each registration is a timestamped event. This preserves history
over accuracy — the database is a record, not a truth oracle.

**Per-agent session constraint**: One active session per agent, not
one per workspace. This allows multiple agents to work in parallel
without blocking each other, while preventing a single agent from
creating temporal ambiguity in their own contribution log.

**fact / assumption / decision taxonomy**: Emerged from the
observation that not all knowledge has equal certainty. Facts are
verifiable. Assumptions might be wrong. Decisions are intentional
and may need revisiting. Treating them the same loses signal.

**SQLite over a server database**: The database lives alongside the
codebase. Agents do not need a running service. The tradeoff is
concurrency — mitigated later with WAL mode.

**How it started**: Originally a simple action and assumptions log per
file. Evolved into a session-scoped, typed context event model after
recognizing that knowledge without provenance — who knew this, when —
is not useful to an incoming agent.

### v0.2.0 — Context Graph Expansion

Architectural decisions:

- Relationship discovery between files
- Workspace-wide context traversal
- Agent provenance tracking
- Context confidence and verification workflows

Core thesis:

"Agents should not only share knowledge, but discover related knowledge automatically."

Primary focus:

- Context navigation
- File relationships
- Knowledge exploration
- Collaborative understanding of a repository
### v0.3.0 — Agent Execution Platform

Architectural decisions:

- Introduction of task execution
- AgentRunner abstraction
- Tool-based agent capabilities
- Sandbox execution environment
- Activity streaming and execution lifecycle tracking

Core thesis:

"Agents should not only share knowledge; they should perform work."

Primary focus:

- Task execution
- Tool orchestration
- Agent lifecycle management
- Workspace automation

### v0.4.0 — Terminal User Interface (TUI) Alignment

Architectural decisions:

- Full command-driven Terminal User Interface (`SctxApp`) built with Textual
- Real-time activity streaming via Server-Sent Events (`/activity/stream`)
- Streamlined command router with autocomplete panel
- Persistent session management & active agent roster switching

Core thesis:

"Developers should interact with SCTX memory through a low-density, terminal-native workspace."

Primary focus:

- Terminal UI workspace
- Command routing & suggestions
- Real-time execution activity logging
- Session lifecycle controls

### v0.5.0 — Episodic Memory & Artifact Infrastructure

Architectural decisions:

- High-signal continuity episode logging (`register_episode`)
- Session memory timeline branching (`/session branch`) and ASCII tree visualization
- Inspection overlays for ADR decisions and contract artifacts (`/artifact view`)
- Interactive Human Memory Alignment workspace (`/align`)

Core thesis:

"Git manages code timelines; SCTX manages memory timelines."

Primary focus:

- Episodic memory tracking
- Memory timeline branching
- Artifact inspection & local exporting
- Human-in-the-loop memory alignment

### v0.6.0 — Product Architecture Consolidation & Independent Release

Architectural decisions:

- Capability-driven 3-Tier execution engine (Generation, Continuity, Coordination)
- Abstract Syntax Tree (AST) static verification gate engine (Gates 0, 1, 2)
- Decoupled REST backend server (`FastAPI`) and clean distribution setup
- Product release curation: zero-leak repository structure with isolated core engine and clean public release scope

Core thesis:

"SCTX provides a robust, distributable shared memory layer for collaborating AI agents."

Primary focus:

- 3-Tier capability execution engine
- AST contract & traceability gates
- Clean product distribution release
- Multi-agent collaboration platform