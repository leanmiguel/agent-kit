---
name: repo-contract
description: Onboard a repository by writing a concise repo-root AGENTS.md with three facts: fast non-interactive check command, preview/verification command, and repo landmines. Use when setting up or standardizing agent instructions for a new or undocumented repository.
---

# Repo contract

Write a concise repo-root `AGENTS.md` (under ~40 lines) that captures only the three operational facts an agent needs to work safely without guessing:

1. **Fast non-interactive check:** the exact command that validates edits quickly without prompts, watch mode, or network side effects (for example `npm test -- --run`, `cargo check`, `./gradlew testDebugUnitTest`, `pytest -q`, or `nix flake check`).
2. **Preview / verification:** how to inspect or verify the running result (a local dev URL, Android APK output path under `_apks/` such as `./gradlew assembleDebug` + `cp ... _apks/`, or `jj diff` / screenshot command).
3. **Repo landmines:** non-obvious constraints, forbidden paths or commands, required env vars, generated files that must not be hand-edited, or stateful services/DBs to avoid mutating.

## Procedure

1. Inspect the repository root (`package.json`, `Cargo.toml`, `build.gradle*`, `pyproject.toml`, `flake.nix`, `Makefile`, `justfile`, `.jj/`).
2. Run or verify the exact check command non-interactively if safe, so `AGENTS.md` records a verified command rather than a guess.
3. If `AGENTS.md` already exists at the repo root, update or tighten it in place without deleting valid project-specific rules.
4. Keep the result short, concrete, and free of generic prose or global rules already covered by `agent-kit`.
