<!-- omit from toc -->
# Project Outline — Docker Stack Auto Deployer

This document describes the project from scratch: the problem, the goal, the
concept, and the scope. It is the starting point for a clean rewrite. It does
not describe any specific implementation — see [`TARGET_DOCUMENT.md`](TARGET_DOCUMENT.md)
for the detailed, implementation-facing requirements derived from this outline.

## Table of Contents <!-- omit from toc -->

- [1. Background](#1-background)
- [2. Vision](#2-vision)
- [3. Motivation](#3-motivation)
- [4. Core Concept](#4-core-concept)
- [5. Target Users](#5-target-users)
- [6. Scope](#6-scope)
  - [6.1 In scope](#61-in-scope)
  - [6.2 Out of scope](#62-out-of-scope)
- [7. Key Features](#7-key-features)
- [8. High-Level Architecture](#8-high-level-architecture)
- [9. Guiding Constraints](#9-guiding-constraints)
- [10. Success Criteria](#10-success-criteria)
- [11. Risks \& Open Questions](#11-risks--open-questions)
- [12. Roadmap](#12-roadmap)

## 1. Background

Running several independent Docker Compose stacks on a single host (a
homelab server, a small VPS, an on-prem box) usually means logging in and
running `docker compose pull && docker compose up -d` by hand whenever
something changes. This does not scale past a handful of stacks, has no
audit trail, and offers no safety net — a bad config change simply takes the
stack down until someone notices and fixes it manually.

## 2. Vision

A small, self-hosted automation tool that treats a Git repository as the
single source of truth for a set of Docker Compose stacks, and continuously
keeps a Docker host in sync with that repository — while actively protecting
uptime by verifying stack health after every change and automatically
rolling back a deployment that breaks a stack.

In short: **GitOps for `docker compose`, without needing Swarm or
Kubernetes.**

## 3. Motivation

- Eliminate manual, error-prone redeploys.
- Get a version-controlled, auditable history of "what is running" via Git
  history instead of tribal knowledge.
- Reduce downtime caused by bad deploys through automatic health
  verification and rollback.
- Stay lightweight — no orchestration platform, no agents on remote nodes,
  works with plain `docker compose` on a single host.
- Support many independent stacks from one repository, deployed
  independently of one another.

## 4. Core Concept

- A Git repository holds one or more **stacks**. Each stack lives in its own
  folder and is a self-contained `docker compose` project (a
  `compose.yaml`/`compose.yml`, plus everything it needs).
- The deployer periodically (manually triggered, via cron/systemd timer, or
  similar) syncs the repository to a local working copy and compares it
  against the last processed state to find out **which stacks changed**.
- Each changed stack is deployed (or removed) independently, using a
  **deployment strategy** selected per-stack (safe-by-default, with opt-in
  alternatives for different risk/downtime tradeoffs).
- After deploying, the tool verifies the stack is **healthy**. If it is not,
  the previous known-good version of the stack is automatically restored.
- The tool keeps track of the **last known-good version** of every stack so
  it always has something safe to roll back to.
- Every run produces a clear log of what was found, what was deployed, what
  was rolled back, and why.

## 5. Target Users

- Homelab operators and self-hosters running several Compose stacks on one
  machine.
- Small teams/individuals who want GitOps-style automation for
  `docker compose` without adopting Swarm, Kubernetes, or a hosted CD
  platform.

## 6. Scope

### 6.1 In scope

- Watching a single Git repository/branch for changes to Compose stack
  definitions.
- Discovering, deploying, updating and removing individual stacks defined
  as subfolders in that repository.
- Health-check-based deployment verification and automatic rollback.
- Multiple deployment strategies with different safety/downtime tradeoffs.
- Basic operational concerns: logging, per-stack deployment ordering,
  cleanup of stacks removed from the repository, optional pre-/post-deploy
  hooks.

### 6.2 Out of scope

- Multi-host orchestration, Docker Swarm, or Kubernetes.
- Building/publishing container images (the tool deploys pre-defined
  Compose stacks; image builds are assumed to happen elsewhere, e.g. CI).
- A general-purpose secrets manager (only enough credential handling to
  authenticate against the Git remote and, later, to inject secrets already
  provided to a stack).
- A web UI or API (initially a CLI/scheduled-job tool; a UI could be a
  future extension, not a v1 requirement).

## 7. Key Features

- Git repository as the single source of truth; change detection between
  runs.
- Support for many independent stacks in one repository (each in its own
  subfolder).
- Per-stack deployment configuration (whether to deploy, which strategy,
  priority, health-check timeout).
- Three deployment strategies:
  - **blind** — deploy without any verification.
  - **simple** (default) — deploy, verify health, automatically roll back to
    the last known-good version on failure.
  - **canary** (experimental) — deploy the new version alongside the old one
    to minimize downtime, then cut over once healthy.
- Health verification based on Docker Compose service health checks.
- Automatic tracking of, and rollback to, the last known-good version per
  stack.
- Detection and cleanup of stacks that were removed from the repository but
  are still deployed.
- Deployment ordering via a per-stack priority.
- Optional pre-/post-deployment hook scripts.
- Structured logging (console + rotating log file), with a clear path to
  push notifications about deployment outcomes.

## 8. High-Level Architecture

Conceptually, four responsibilities, kept independent so each can be tested
and reasoned about on its own:

```mermaid
flowchart LR
    subgraph Sync
        A[Git sync module] -->|list of changed stack paths| B
    end
    B[Stack discovery module] -->|stack folders + per-stack config| C
    C[Stack deployment engine] -->|docker compose calls| D[(Docker Engine)]
    C --> E[State store\ngood version / bad version / last commit]
    C --> F[Logging / notifications]
```

- **Git sync module** — brings the local working copy in line with the
  remote branch and reports which files changed since the last run.
- **Stack discovery module** — turns "changed files" into "changed stacks"
  by locating Compose stack folders inside the watched paths.
- **Stack deployment engine** — owns the deploy/rollback lifecycle for a
  single stack: loading its config, running the selected strategy, driving
  `docker compose`, checking health, and updating stored state.
- **State store** — persists what is needed across runs: last processed
  commit, last known-good stack version, and (optionally) stacks marked
  "bad".
- **Logging / notifications** — reports outcomes; console/file logging is
  the baseline, an external notification channel is a natural extension.

## 9. Guiding Constraints

These are carried forward unchanged from the original concept and are
authoring rules for anyone writing a stack that this tool deploys (see the
target document for the full, testable requirements list):

1. Every stack lives in its own folder with a `compose.yaml`/`compose.yml`.
2. Every stack must tolerate being fully removed and redeployed without data
   loss — no relying on Docker-managed volumes for anything that must
   survive a redeploy.
3. No persistent data may be stored inside the stack's own working
   directory, since that directory is replaced wholesale on every deploy.
4. Every service should define a `healthcheck` (at least the primary
   service) — a service without one is treated as healthy by default.

## 10. Success Criteria

- A stack change committed and pushed to the repository is deployed to the
  host without manual intervention.
- A deployment that breaks a stack is detected and automatically rolled
  back within the configured health-check timeout, with no operator action
  required.
- Following the guiding constraints above, a stack survives repeated
  removal/redeploy cycles without data loss.
- Operators can tell, from logs alone, what happened on any given run: what
  changed, what was deployed, what passed or failed health checks, and what
  was rolled back.

## 11. Risks & Open Questions

- **Canary strategy**: running two copies of a stack in parallel risks
  collisions (shared volumes/paths, reverse-proxy labels, fixed container
  names). Needs a clearly documented set of constraints, or should stay
  clearly marked experimental/opt-in.
- **"Bad version" tracking**: needs a concrete, low-overhead design
  (what identifies a "version" — commit hash vs. file content hash — and
  where that state is stored) before it can be enabled by default.
- **Notifications**: channel(s) to support (webhook, email, chat integration)
  is undecided; logging is the only guaranteed baseline.
- **Credentials**: Git credentials must not live in plaintext in a
  committed config file; needs a secrets-file or environment-based
  mechanism.
- **Repository sync strategy**: full re-clone each run is simplest and
  guarantees no local drift, but is heavier than an incremental fetch; worth
  revisiting once correctness is established.

## 12. Roadmap

- **Phase 1 — Foundation**: Git sync + change detection, stack discovery,
  `blind` and `simple` deployment strategies, health checking, logging.
- **Phase 2 — Operational hardening**: known-good/bad version tracking,
  cleanup of orphaned/removed stacks, deployment priority, secrets-based Git
  credentials, notifications.
- **Phase 3 — Advanced strategies**: pre-/post-deployment hooks, `canary`
  deployment strategy.
