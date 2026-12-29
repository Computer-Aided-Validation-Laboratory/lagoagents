<h1 align="center">Lagoagents</h1>

<p align="center"><strong>Composable engineering standards and coding agent instructions. For rabbits.</strong></p>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.11+-3776AB?logo=python&amp;logoColor=white" alt="Supported Python versions"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue" alt="MIT license"></a>
</p>

`lagoagents` is a lightweight, zero-dependency Python CLI for maintaining, composing, versioning, and generating `AGENTS.md` and `AGENTS.override.md` instruction files across the [Computer Aided Validation Laboratory][cavl] scientific software ecosystem.

It separates three layers of engineering guidance:

- **Detailed style guides** ([`styleguides`][styleguides]): full human-facing references for onboarding, design, and code review (bundled in `lagoagents` for offline access and linked to `main` in generated output).
- **Canonical shared rules** (`src/lagoagents/standards/`): structured, versioned TOML rules distilled from the style guides, composed deterministically by profile and optional module.
- **Project-specific rules** (`dev/agents/project.toml`): each repository's own workflow gates, verified build/test commands, numerical constraints, and explicit rule exceptions.

## Quick start

Install with `uv` or `pip` (Python 3.11+):

```shell
uv tool install git+https://github.com/Computer-Aided-Validation-Laboratory/lagoagents.git
```

Or from a local checkout:

```shell
uv pip install -e .
```

Initialise a repository, edit `dev/agents/project.toml`, and generate `AGENTS.md`:

```shell
lagoagents init --profile python-zig --module scientific --module performance
lagoagents sync
lagoagents check
```

Generate a personal, gitignored compressed override for local models without touching the committed `AGENTS.md`:

```shell
lagoagents override local
lagoagents stats
lagoagents reset
```

## CLI reference

Run commands from the target repository root (or pass `--repo <path>`).

| Command | Purpose |
| --- | --- |
| `lagoagents init --profile <p> [--module <m>]` | Create `lagoagents.toml`, starter `dev/agents/project.toml`, and add `AGENTS.override.md` to `.gitignore`. |
| `lagoagents sync [--force]` | Generate committed standard `AGENTS.md` from canonical inputs (enforces version pin). |
| `lagoagents override local [--force]` | Generate gitignored `AGENTS.override.md` for local models without modifying `AGENTS.md`. |
| `lagoagents reset [--force]` | Remove a generated `AGENTS.override.md` (refuses to delete manually authored overrides without `--force`). |
| `lagoagents check` | Verify committed `AGENTS.md` matches canonical inputs and pinned version (CI exit code `0` / `1`). |
| `lagoagents stats` | Report profile, modules, version, rule counts, lines, words, bytes, and estimated tokens per mode. |
| `lagoagents update [--no-sync]` | Explicitly update the pinned version in `lagoagents.toml` to the installed standards release and re-sync. |
| `lagoagents guides` | Display canonical GitHub `main` URLs and local bundled paths for all five CAV style guides. |

## Profiles, modules, and modes

### Profiles

| Profile | Composes |
| --- | --- |
| `python` | Shared agent/engineering core + CAV Python style rules. |
| `zig` | Shared agent/engineering core + CAV Zig style rules. |
| `python-zig` | Core + Zig + Python + native ABI/ownership/error-propagation rules. |

### Optional modules

All modules default to `false` so irrelevant constraints (such as kernel micro-optimisation rules on binding generators) are never imposed automatically:

- `scientific` — numerical contracts, `f64` default, unitless conventions, edge-case handling.
- `performance` — Data-Oriented Design, zero hot-loop allocation, boundary-only validation, ownership-based threading.
- `verification` — independent oracles, scalar/SIMD/threaded equivalence, gold-reference protection.
- `benchmarking` — A/B methodology, warm-up/repeats, separated setup vs kernel timings.
- `cython` — hand-authored pure-Python-mode Cython, strict C/Cython/Python ABI contracts, actionable diagnostics.
- `lagobind` — generated Zig → Cython → Python bindings via `lagobind gen` / `lagobind gen --check` (never hand-patch generated files).
- `hip` — explicit HIP kernel/transfer lifecycle, CPU parity, CPU-only build isolation.

### Generation modes

- **`standard`** (implemented, `AGENTS.md`): committed default instructions with workflow, commands, mandatory and recommended rules, active exceptions, and style-guide links. Concise by default; warns if estimated size exceeds 3,500 tokens (never pads shorter projects).
- **`local`** (implemented, `AGENTS.override.md`): complete compressed replacement retaining **all** applicable mandatory rules, commands, and project constraints while stripping guidance and rationale. Warns if estimated size exceeds 1,500 tokens; never silently truncates mandatory rules.
- **Planned future modes** (not yet implemented): `extended`, `performance`, `review`, and `numerics`.

## Configuration

### Repository layout

```text
project/
├── AGENTS.md                 # Generated standard instructions (committed)
├── AGENTS.override.md        # Generated local override (gitignored)
├── lagoagents.toml           # Committed profile, modules, and version pin
├── .gitignore                # Includes AGENTS.override.md
└── dev/agents/project.toml   # Committed project rules, commands, and exceptions
```

Cloned repositories work immediately without `lagoagents` installed because `AGENTS.md` is committed.

### Example `lagoagents.toml`

```toml
[lagoagents]
version = "2026.12.0"
profile = "python-zig"

[modules]
scientific = true
performance = true
verification = true
benchmarking = true
cython = false
lagobind = true
hip = false

[project]
rules = "dev/agents/project.toml"
```

### Example `dev/agents/project.toml`

```toml
[project]
name = "Example"
summary = "Short description of the repository."
docs = ["README.md", "dev/README.md"]

[[commands]]
title = "Verification"
commands = ["zig fmt --check .", "zig build test"]

[[rules]]
id = "EX-001"
priority = "mandatory"
instruction = "Maintain 1e-4 px subpixel rendering accuracy."

[[exceptions]]
rule_id = "CORE-002"
action = "relax"
reason = "This repository updates docs alongside code changes."
```

Explicit `[[exceptions]]` support `relax`, `replace` (requires `replacement`), and `disable`. Silent ID collisions with shared rules are rejected.

## Harness compatibility

| Harness | Verified version | `AGENTS.md` | `AGENTS.override.md` | Notes |
| --- | --- | --- | --- | --- |
| **Codex** | `0.180.0` | Supported | Supported (replaces `AGENTS.md`) | Per-directory exclusive override; 32 KiB default combined cap. |
| **Pi** | `1.12.0` | Supported | Supported (replaces `AGENTS.md`) | Checks `AGENTS.override.md` before `AGENTS.md` per directory. |
| **Antigravity** | `1.6.5` | Supported | Not discovered | Loads `AGENTS.md` and `GEMINI.md` (24 KB per-file cap); ignores `AGENTS.override.md`. |

## Versioning, updates, and development

`lagoagents` uses CalVer (`2026.12.0`) and bundles the current release's standards inside the package for offline, deterministic, idempotent generation. `sync` and `check` fail if `lagoagents.toml` pins a different version; run `lagoagents update` to bump the pin explicitly.

To contribute shared rules, edit the canonical TOML files in `src/lagoagents/standards/` rather than generated `AGENTS.md` files. Run the test and lint suite from the repository root:

```shell
uv venv --python 3.12
uv pip install -e ".[dev]"
.venv/bin/pytest
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
.venv/bin/pyright
```

## Project layout

- [src/lagoagents/](./src/lagoagents/) contains the CLI, schema validator, resolver, and renderer.
- [src/lagoagents/standards/](./src/lagoagents/standards/) contains canonical shared TOML standards and specialist modules.
- [src/lagoagents/guides/](./src/lagoagents/guides/) contains the bundled snapshot of the CAV style guides.
- [tests/](./tests/) contains schema, composition, fixture-profile, and CLI end-to-end tests.

Lagoagents is distributed under the [MIT license](./LICENSE).

[cavl]: https://github.com/Computer-Aided-Validation-Laboratory
[styleguides]: https://github.com/Computer-Aided-Validation-Laboratory/styleguides
