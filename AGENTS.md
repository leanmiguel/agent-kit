# AGENTS.md

## Fast non-interactive check
- Render all chezmoi templates and validate JSON outputs without modifying `$HOME`:
  `chezmoi execute-template < dot_gemini/config/skills.json.tmpl | python3 -m json.tool >/dev/null && chezmoi execute-template < dot_config/agent-kit/repos.json.tmpl | python3 -m json.tool >/dev/null`
- Check Python/shell helpers: `python3 -m py_compile dot_config/agent-kit/antigravity-guard.py dot_local/bin/executable_agent-kit-apply dot_local/bin/executable_agent-kit-sync dot_local/bin/executable_sync-projects && bash -n dot_config/rex-node/units/executable_*.unit`

## Preview / verification
- Dry-run target changes before applying: `chezmoi --source . diff`
- Test a change in the dedicated `apply` workspace (`~/.local/share/chezmoi`): `agent-kit-apply [REV]`
- Promote after verification: `agent-kit-apply finish [--push]`
- Sync via `jj-musubi` and fan out `agent-kit-apply follow --sync` across `macbook`, `agentvm`, and `android`: `agent-kit-sync`

## Repo landmines
- **Keep repo-only files in `.chezmoiignore`:** any top-level doc (including `AGENTS.md` and `README.md`) must be listed in `.chezmoiignore` or `chezmoi apply` will write it directly into `$HOME`.
- **Two Antigravity plugins on macOS:** `agent-kit` owns `~/.gemini/config/plugins/agent-kit/` (rules + guard) and `~/.gemini/config/skills.json` (`include_only: ["jj-restructure", "repo-contract"]`); `nix-config` owns `~/.gemini/config/plugins/macbook-local/` (Mac-only skills/MCP/hooks). Do not widen `skills.json` to load OpenCode's `reflect`/`catchup` into Antigravity.
- **Two AGENTS rule templates:** `dot_config/opencode/AGENTS.md.tmpl` (OpenCode) and `dot_gemini/config/plugins/agent-kit/rules/AGENTS.md.tmpl` (Antigravity) render separately; add shared operating-rule changes to both, and keep harness-specific sections only where they differ.
- **Cross-OS templates:** edits to `AGENTS.md.tmpl` or `repos.json.tmpl` render on macOS (`darwin`), `agentvm` (NixOS), and `android` (PRoot Debian)—keep OS branches intact.
- **Edit location:** on every host, edit in the primary repo (`~/Developer/projects/agent-kit` on macOS, `~/workspace/projects/agent-kit` on Linux/Android) or a `jw` workspace — never edit directly in `~/.local/share/chezmoi`, which is the dedicated `apply` secondary `jj` workspace owned by `agent-kit-apply`.
