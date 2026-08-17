<!-- omit from toc -->
# Target Document — Docker Stack Auto Deployer

This is the detailed requirements specification for the rebuilt project. It
turns the concept described in [`PROJECT_OUTLINE.md`](PROJECT_OUTLINE.md)
into concrete, testable requirements. It intentionally avoids prescribing an
implementation (language, libraries, file layout) except where the concept
itself requires a specific behavior.

## Table of Contents <!-- omit from toc -->

- [1. Purpose \& Audience](#1-purpose--audience)
- [2. Glossary](#2-glossary)
- [3. Stack Authoring Rules (must hold for any stack this tool manages)](#3-stack-authoring-rules-must-hold-for-any-stack-this-tool-manages)
- [4. Functional Requirements](#4-functional-requirements)
  - [4.1 Repository Sync \& Change Detection](#41-repository-sync--change-detection)
  - [4.2 Stack Discovery](#42-stack-discovery)
  - [4.3 Per-Stack Deployment Configuration](#43-per-stack-deployment-configuration)
  - [4.4 Deployment Strategies](#44-deployment-strategies)
  - [4.5 Health Checking](#45-health-checking)
  - [4.6 Version Tracking \& Rollback](#46-version-tracking--rollback)
  - [4.7 Removal \& Orphan Cleanup](#47-removal--orphan-cleanup)
  - [4.8 Deployment Ordering](#48-deployment-ordering)
  - [4.9 Hooks](#49-hooks)
  - [4.10 Logging \& Notifications](#410-logging--notifications)
  - [4.11 Configuration Management](#411-configuration-management)
- [5. Non-Functional Requirements](#5-non-functional-requirements)
- [6. Data \& Directory Model](#6-data--directory-model)
- [7. End-to-End Workflow](#7-end-to-end-workflow)
- [8. Deployment Strategy Details](#8-deployment-strategy-details)
  - [8.1 blind](#81-blind)
  - [8.2 simple (default)](#82-simple-default)
  - [8.3 canary (experimental)](#83-canary-experimental)
- [9. Configuration Parameters](#9-configuration-parameters)
- [10. Error Handling \& Failure Modes](#10-error-handling--failure-modes)
- [11. Acceptance Criteria](#11-acceptance-criteria)
- [12. Explicitly Deferred / Future Scope](#12-explicitly-deferred--future-scope)

## 1. Purpose & Audience

This document is the reference for what the rebuilt Docker Stack Auto
Deployer must do. It is written for whoever designs and implements the
rewrite, and doubles as the acceptance baseline: a feature is "done" when it
satisfies the requirements below.

## 2. Glossary

| Term | Meaning |
|---|---|
| Stack | A single, self-contained `docker compose` project (its own folder + `compose.yaml`/`.yml`). |
| Watched folder | A configured subfolder of the repository that is scanned for stacks. |
| Deployment strategy / method | The algorithm used to roll a new stack version out (`blind`, `simple`, `canary`). |
| Healthy | A stack whose services are all either reporting Docker `healthy`, or have no health check configured (treated as healthy by default). |
| Known-good version | The most recent version of a stack that was confirmed healthy after deployment. |
| Bad version | A stack version that failed health verification and (optionally) is excluded from future automatic redeploys until the condition is cleared. |
| Run | One execution of the deployer: sync repo, detect changes, deploy/remove affected stacks. |

## 3. Stack Authoring Rules (must hold for any stack this tool manages)

These are hard constraints the tool is allowed to assume hold for every
managed stack. The tool does not need to fully enforce all of them, but
should fail loudly rather than silently when a violation is detected.

1. **One folder, one stack.** Each stack has its own folder containing a
   `compose.yaml` or `compose.yml`.
2. **Survives full removal.** A stack must tolerate `docker compose down`
   followed by a full redeploy without losing data — i.e. it must not rely
   on Docker-managed (anonymous/named) volumes for anything that needs to
   persist.
3. **No persistent data next to the compose file.** The stack's own working
   directory is replaced wholesale on every deploy, so nothing that must
   survive a redeploy may be written there.
4. **Health checks.** Each service should define a `healthcheck`, or at
   least the stack's primary service. A service without a health check is
   treated as healthy by default, so the absence of a health check on a
   critical service means that service's failures cannot be detected by
   this tool.

## 4. Functional Requirements

### 4.1 Repository Sync & Change Detection

- **FR-1.1** The tool must sync a single configured Git repository and
  branch to a local working copy before each run.
- **FR-1.2** The sync must always reflect exactly the state of the remote
  branch, discarding any local modifications to the working copy (whether
  from a previous partial run or manual tampering) — a sync must never fail
  because of local, uncommitted changes.
- **FR-1.3** The tool must determine which files changed since the last
  successful run, using the previously recorded commit as the comparison
  point.
- **FR-1.4** On the very first run (no previously recorded commit), every
  file present must be treated as changed.
- **FR-1.5** Only changes to files inside configured watched folders are
  relevant; changes elsewhere in the repository must be ignored.
- **FR-1.6** After a successful sync, the tool must persist the commit that
  was processed, so the next run can diff against it.
- **FR-1.7** Git remote authentication credentials must be loadable from a
  source that is not committed to version control (e.g. a local secrets
  file or environment variables), not hard-coded into a checked-in config
  file. Credentials must never be written to logs in plaintext.

### 4.2 Stack Discovery

- **FR-2.1** The tool must scan one or more configured watched folders
  (relative to the repository root) for stacks.
- **FR-2.2** A stack is identified by the presence of a `compose.yaml` or
  `compose.yml` file inside a subfolder of a watched folder.
- **FR-2.3** A compose file placed directly at the root of a watched folder
  (not inside a subfolder) does not define a stack and must be ignored —
  every stack must be namespaced under its own subfolder.
- **FR-2.4** Folders whose name marks them as a template (e.g. containing
  `_template`, `_template_`, or `__template`) must be excluded from
  discovery, so example/scaffold stacks can live in the repo without being
  deployed.
- **FR-2.5** Given a set of changed files (FR-1.3–1.5), the tool must map
  each changed file to the stack folder that contains it, and produce the
  resulting set of changed stacks.

### 4.3 Per-Stack Deployment Configuration

- **FR-3.1** Each stack may define its own deployment configuration in a
  `deploy.yaml` or `deploy.yml` file inside its stack folder.
- **FR-3.2** If no deployment configuration file is present, the stack must
  use documented default values (see [Section 9](#9-configuration-parameters)).
- **FR-3.3** The deployment configuration must be validated on load;
  invalid values (unknown strategy name, wrong type, etc.) must cause a
  clear, actionable error rather than a silent fallback to defaults.
- **FR-3.4** The deployment configuration must support at least:
  - whether the stack should be deployed at all (`deploy: true|false`),
  - which deployment strategy to use,
  - the stack's deployment priority,
  - the stack's health-check timeout.

### 4.4 Deployment Strategies

- **FR-4.1** The tool must support the `blind`, `simple`, and `canary`
  deployment strategies described in [Section 8](#8-deployment-strategy-details).
- **FR-4.2** `simple` is the default strategy when none is configured.
- **FR-4.3** Regardless of strategy, deploying a stack must first stop the
  currently running version (not just remove files) before any file
  replacement happens, so the old version never runs concurrently with
  half-written new files.
- **FR-4.4** All strategies must fully replace the stack's working
  directory contents with the version being deployed (old files removed,
  new files copied in) before starting it.

### 4.5 Health Checking

- **FR-5.1** After starting a stack, the tool must be able to determine, for
  each service, whether it is healthy, unhealthy, or has no health check
  configured.
- **FR-5.2** A stack is considered healthy only when every service is
  healthy or has no health check configured.
- **FR-5.3** Health verification must be retried until either the stack
  becomes healthy or a configurable timeout elapses (default: see
  [Section 9](#9-configuration-parameters)), polling rather than checking
  only once immediately after start.

### 4.6 Version Tracking & Rollback

- **FR-6.1** Before overwriting a running stack's files with a new version,
  if the currently running version is healthy, the tool must save a copy of
  it as that stack's known-good version.
- **FR-6.2** If a newly deployed version fails to become healthy within its
  timeout, the tool must automatically redeploy the stack's last known-good
  version.
- **FR-6.3** If the known-good redeploy also fails to become healthy, the
  tool must stop the stack (not leave a half-running/unhealthy stack up)
  and report a clear failure — it must not loop indefinitely.
- **FR-6.4** The tool must support marking a specific stack version as
  "bad" after a confirmed failed deploy-and-rollback cycle, so it is not
  automatically redeployed again by a later, unrelated run. This behavior
  must be toggleable via configuration.
- **FR-6.5** "Bad" tracking must record, at minimum: stack name, the
  version identifier (e.g. commit hash) that failed, and when it was marked.

### 4.7 Removal & Orphan Cleanup

- **FR-7.1** If a stack's deployment configuration changes to `deploy:
  false` and the stack is currently running, the tool must stop and remove
  it.
- **FR-7.2** On every run, the tool must detect stacks that are currently
  deployed locally but no longer exist in the repository under a watched
  folder (e.g. the stack's folder was deleted or moved out of a watched
  path), and remove them.

### 4.8 Deployment Ordering

- **FR-8.1** When multiple stacks need to be deployed or removed in the
  same run, they must be processed in ascending priority order (lower
  numeric value = higher priority = deployed first), using each stack's
  configured priority.

### 4.9 Hooks

- **FR-9.1** The tool should support an optional pre-deployment script per
  stack, run before the old version is stopped/replaced; if it fails, the
  deployment for that stack must be aborted without touching the running
  stack.
- **FR-9.2** The tool should support an optional post-deployment script per
  stack, run after a successful deployment; its failure must be reported
  but must not trigger a rollback of an already-healthy deployment.

### 4.10 Logging & Notifications

- **FR-10.1** Every run must produce a log covering: repository sync
  result, stacks found changed, stacks queued for deployment/removal (in
  order), and the outcome (success/failure, healthy/rolled back) for each.
- **FR-10.2** Logging must support at least a console output and a
  persisted, size-bounded (rotating) log file, with a configurable minimum
  severity level.
- **FR-10.3** The tool should be able to send an external notification
  summarizing the outcome of a run (at minimum: deployment success,
  deployment failure/rollback), leaving the specific channel(s) as a
  pluggable/configurable choice.

### 4.11 Configuration Management

- **FR-11.1** All operational configuration (paths, Git remote, logging,
  feature flags, default timeouts) must live in one clearly documented
  configuration source, separate from per-stack `deploy.yaml` files.
- **FR-11.2** The tool must validate its configuration at startup and fail
  fast with a clear error message if required values are missing or
  malformed, rather than failing partway through a run.
- **FR-11.3** A "dry run" mode must be available in which no `docker` or
  destructive filesystem commands are actually executed, only logged — for
  safe testing of configuration and discovery logic.

## 5. Non-Functional Requirements

- **NFR-1 (Idempotency)** — Running the tool twice in a row with no
  repository changes must be a no-op: no stack is redeployed unnecessarily.
- **NFR-2 (Fail-safe default)** — When in doubt (ambiguous state, unhandled
  error mid-deploy), the tool must prefer leaving the host in a stopped
  state for the affected stack over leaving it in an unknown/partially
  deployed state.
- **NFR-3 (No orchestration platform dependency)** — Must run against a
  plain Docker Engine with the Compose plugin; must not require Swarm mode
  or Kubernetes.
- **NFR-4 (Single host)** — Designed to manage stacks on the host it runs
  on; multi-host support is not required.
- **NFR-5 (Observability)** — Every automatic action taken on a stack
  (deploy, rollback, removal, marked-bad) must be traceable after the fact
  from logs alone, without needing to reproduce the run.
- **NFR-6 (Safe re-entry)** — The tool must be safe to interrupt and rerun
  at any point; a rerun must reconcile to a consistent state rather than
  compounding partial state from an interrupted run.
- **NFR-7 (Least privilege on credentials)** — Git and any other
  credentials must be readable only by the process that needs them and must
  never appear in logs, even at debug level.
- **NFR-8 (Bounded resource usage)** — Log files and any per-run temporary
  storage must be size- and/or age-bounded (e.g. log rotation) so unattended
  long-term operation doesn't exhaust disk space.

## 6. Data & Directory Model

The tool needs persistent local storage, kept separate from its own
source/installation location, containing:

1. **Repository working copy** — the synced clone of the watched Git
   repository.
2. **Known-good stack storage** — a saved copy of each stack's last
   confirmed-healthy version, used for rollback.
3. **Running stack storage** — the working directory actually referenced by
   `docker compose` for each currently deployed stack (populated from
   either the repository working copy or known-good storage, never run
   directly out of the repository clone).
4. **Run state** — at minimum, the last processed commit hash; optionally,
   the list of versions marked "bad" (FR-6.4/6.5) and a health-history log
   for debugging (stack name, version, health state, timestamp).

Running stacks out of a dedicated directory (rather than directly from the
repository clone) is required so that a repository re-sync can never
interfere with a stack that is currently running.

## 7. End-to-End Workflow

```mermaid
flowchart TD
    A([Start run]) --> B[Sync repository]
    B --> C[Diff changed files vs. last processed commit]
    C --> D[Map changed files to stack folders]
    D --> E[Load / validate each changed stack's deploy config]
    E --> F[Sort stacks by priority]
    F --> G[Detect orphaned stacks\nno longer in repo]
    G --> H[Remove: orphaned stacks +\nstacks now set deploy:false]
    H --> I[Deploy: stacks with deploy:true]
    I --> J[Log run summary]
    J --> K{Notifications enabled?}
    K -->|yes| L[Send notification]
    K -->|no| M
    L --> M([End run])
```

Per-stack deploy (any strategy) follows: stop current version → run
pre-deploy hook → replace stack files with new version → start new version
→ (strategy-specific verification) → run post-deploy hook → record
outcome.

## 8. Deployment Strategy Details

### 8.1 blind

No health verification. Stop old version, replace files, start new
version. Fastest and simplest; failure of the new version is not detected
or acted on by the tool.

```mermaid
flowchart TD
    A([Start]) --> B[Stop + remove old version]
    B --> C[Replace stack files with new version]
    C --> D[Start new version]
    D --> E([Done])
```

### 8.2 simple (default)

Health-gated with automatic rollback, per FR-4 through FR-6.

```mermaid
flowchart TD
    A([Start]) --> B{Currently running\nversion healthy?}
    B -->|yes| C[Save as known-good]
    B -->|no| D
    C --> D[Stop + remove old version]
    D --> E[Replace stack files with new version]
    E --> F[Start new version]
    F --> G{Healthy within timeout?}
    G -->|yes| H([Success])
    G -->|no, first attempt| I[Redeploy known-good version]
    I --> J{Known-good healthy?}
    J -->|yes| K[Mark deployed version as bad] --> L([Rolled back])
    J -->|no| M[Stop stack] --> N([Failed — needs operator])
```

### 8.3 canary (experimental)

Deploys the new version alongside the still-running old version (e.g. under
a distinct Compose project name) to minimize downtime, then verifies health
before cutting over: stop the old version and promote the canary to be the
new running version. Because two copies of a stack run concurrently, it is
only safe for stacks that do not use fixed container names, host-port
bindings, or shared external state that both copies would collide on;
stacks must document if they are canary-safe.

## 9. Configuration Parameters

| Parameter | Scope | Default | Notes |
|---|---|---|---|
| Watched folders | global | — (required) | One or more repo-relative paths scanned for stacks. |
| Git remote URL / branch / credentials | global | — (required) | Credentials must come from a non-committed source (FR-1.7). |
| `deploy` | per-stack | `false` | Whether the stack should be deployed. |
| `method` | per-stack | `simple` | One of `blind`, `simple`, `canary`. |
| `priority` | per-stack | lowest priority | Lower value deploys/removes earlier. |
| `timeout` (health-check) | per-stack, with a global default | 90s | Max wait for a stack to become healthy before rollback. |
| Mark-bad-version feature | global | off | Toggles FR-6.4. |
| Dry-run mode | global | off | Toggles FR-11.3. |
| Log level | global | `info` | Applies to both console and file output. |
| Log file path / rotation size / backup count | global | bounded, small default | Satisfies NFR-8. |

## 10. Error Handling & Failure Modes

- A single stack's deployment failure must never abort the processing of
  other queued stacks in the same run.
- Any exception during a stack's deploy/remove must be caught, logged with
  enough detail to diagnose (stack name, strategy, stage reached), and
  counted as a failure for that stack — the run itself must still complete
  and report an overall summary.
- If both the new version and the known-good version fail health
  verification, the affected stack must be left stopped, not left running
  an unverified version, and the failure must be surfaced clearly
  (log at minimum, notification per FR-10.3 if configured).
- A Git sync failure (unreachable remote, auth failure, corrupt local
  state) must abort the run before any stack is touched — it must never
  fall back to operating on a stale/partial working copy.

## 11. Acceptance Criteria

- [ ] A commit that only touches one stack's folder results in exactly that
      stack being redeployed; unrelated stacks are untouched.
- [ ] A stack deployed with `method: simple` whose new version fails its
      health check is automatically rolled back to the previous version
      with no manual intervention, and the outcome is visible in the logs.
- [ ] A stack removed from the repository (folder deleted) is detected and
      un-deployed on the next run.
- [ ] Deployment order across multiple simultaneously changed stacks
      matches their configured priority.
- [ ] A stack with no `deploy.yaml` deploys using the documented defaults.
- [ ] Dry-run mode performs discovery and planning without invoking Docker
      or mutating any stack directory.
- [ ] No Git credential ever appears in a log line, at any log level.
- [ ] Re-running the tool with no repository changes performs no stack
      actions.

## 12. Explicitly Deferred / Future Scope

- Multi-host / distributed deployment.
- Building or publishing container images.
- A web UI or HTTP API for triggering runs or viewing status.
- Full secrets-management integration beyond Git credentials.
- Automated tests/CI gating for stack changes before deployment.
