#!/usr/bin/env python3
"""Antigravity PreToolUse hook for Jujutsu workspace isolation and Turbo safety."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid


HOME = Path.home()
ALLOW_MARKER = HOME / ".local/state/antigravity-guard/jj-guard-allow-default"
WS_BASE = Path(
    os.environ.get("JJ_WORKSPACES_DIR")
    or os.environ.get("JJ_GUARD_WS_BASE")
    or (HOME / "Developer/work/jj-workspaces")
)
STATE_DIR = HOME / ".local/state/jj-workspace-cleanup"
LEASES_DIR = STATE_DIR / "leases"
SESSIONS_DIR = STATE_DIR / "antigravity-sessions"

DEFAULT_GUARDED_ROOTS = [
    HOME / "Developer/projects/nix/nix-config",
]
DEPLOY_WORKSPACE_ROOT = WS_BASE / "nix-config/deploy"
DIRTY_PRIMARY_ACK_FILE = STATE_DIR / "dirty-primary-ack.json"


def find_primary_jj_root(abs_target: Path) -> Path | None:
    d = abs_target.parent
    while not d.exists():
        if d.parent == d:
            return None
        d = d.parent
    while True:
        jj_dir = d / ".jj"
        if jj_dir.exists():
            repo_entry = jj_dir / "repo"
            return d if repo_entry.is_dir() and not repo_entry.is_symlink() else None
        if d.parent == d:
            return None
        d = d.parent


def check_dirty_primary(primary_root: Path, conversation_id: str) -> str | None:
    binary = jj_binary()
    try:
        line = subprocess.check_output(
            [
                binary,
                "--color",
                "never",
                "log",
                "-r",
                "@",
                "--no-graph",
                "-T",
                'change_id.short(12) ++ "\\t" ++ empty ++ "\\t" ++ description.first_line()',
            ],
            cwd=str(primary_root),
            text=True,
            timeout=2,
            stderr=subprocess.DEVNULL,
        ).strip()
        parts = line.split("\t", 2)
        if len(parts) < 2:
            return None
        change_id, empty = parts[0], parts[1]
        description = parts[2] if len(parts) > 2 else ""
    except Exception:
        return None

    if empty == "true":
        return None

    ack_key = f"{conversation_id}:{primary_root}\t{change_id}"
    acked: list[str] = []
    if DIRTY_PRIMARY_ACK_FILE.exists():
        try:
            data = json.loads(DIRTY_PRIMARY_ACK_FILE.read_text(encoding="utf-8"))
            if isinstance(data.get("acknowledged"), list):
                acked = [x for x in data["acknowledged"] if isinstance(x, str)]
        except Exception:
            acked = []
    if ack_key in acked:
        return None

    acked.append(ack_key)
    try:
        atomic_write_json(
            DIRTY_PRIMARY_ACK_FILE,
            {"schema_version": 1, "acknowledged": acked[-200:]},
        )
    except Exception:
        pass

    stat = ""
    try:
        stat_out = subprocess.check_output(
            [binary, "--color", "never", "diff", "--stat"],
            cwd=str(primary_root),
            text=True,
            timeout=2,
            stderr=subprocess.DEVNULL,
        ).strip()
        stat = "\n".join(stat_out.splitlines()[:12])
    except Exception:
        pass

    lines = [
        f"Blocked: the working copy at {primary_root} is a primary Jujutsu workspace whose change {change_id}"
        f" ({description or 'no description'}) already has changes you did not make in this session:",
        stat,
        "",
        "Decide before editing:",
        "- this is the same task: repeat the edit, it will go through now",
        "- a separate task on this stack: run `jj new -m \"<description>\"` first",
        "- parallel or isolated work: run `jw add <purpose>` and work in that workspace",
    ]
    return "\n".join(lines)


def is_protected_credential_path(abs_path: Path) -> str | None:
    try:
        resolved = abs_path.resolve(strict=False)
    except Exception:
        resolved = abs_path

    ssh_dir = (HOME / ".ssh").resolve()
    if resolved == ssh_dir or ssh_dir in resolved.parents:
        name = resolved.name
        if name not in ("known_hosts", "known_hosts.old", "config") and not name.endswith(".pub"):
            return f"Access to SSH key material ({resolved}) is blocked."

    for root in (
        HOME / ".config/sops",
        HOME / ".config/op-gate",
        HOME / ".aws",
        HOME / ".config/gh",
        HOME / ".config/gcloud",
        HOME / "Library/Preferences/.wrangler",
        HOME / "Library/Application Support/Hindsight/codex",
    ):
        try:
            res_root = root.resolve(strict=False)
            if resolved == res_root or res_root in resolved.parents:
                return f"Access to protected credential directory ({root}) is blocked."
        except Exception:
            pass

    return None


def guarded_roots() -> list[Path]:
    raw = os.environ.get("JJ_GUARD_ROOTS")
    roots = [Path(p) for p in raw.split(":") if p] if raw else [r for r in DEFAULT_GUARDED_ROOTS if r.exists()]
    resolved: list[Path] = []
    for root in roots:
        try:
            resolved.append(root.resolve(strict=True))
        except OSError:
            resolved.append(root.resolve())
    return resolved


def canonicalize(path: Path) -> Path:
    head = path
    tail: list[str] = []
    while True:
        try:
            resolved = head.resolve(strict=True)
            for part in tail:
                resolved = resolved / part
            return resolved
        except OSError:
            parent = head.parent
            if parent == head:
                res = head
                for part in tail:
                    res = res / part
                return res
            tail.insert(0, head.name)
            head = parent


def root_for(abs_path: Path, roots: list[Path]) -> Path | None:
    for root in roots:
        if abs_path == root or root in abs_path.parents:
            return root
    return None


def consume_allow_marker() -> bool:
    try:
        if ALLOW_MARKER.exists():
            ALLOW_MARKER.unlink()
            return True
    except OSError:
        pass
    return False


def jj_binary() -> str:
    cfg_path = Path(os.environ.get("JJ_CLEANUP_CONFIG") or (HOME / ".config/jj-workspace-cleanup/config.json"))
    try:
        if cfg_path.exists():
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            binary = data.get("jj_binary")
            if isinstance(binary, str) and os.path.isabs(binary) and os.access(binary, os.X_OK):
                return binary
    except Exception:
        pass
    found = shutil.which("jj")
    if found:
        return found
    for candidate in ("/opt/homebrew/bin/jj", str(HOME / ".nix-profile/bin/jj"), "/usr/local/bin/jj", "/usr/bin/jj"):
        if os.access(candidate, os.X_OK):
            return candidate
    return "jj"


def shared_store(root: Path) -> str:
    entry = root / ".jj/repo"
    if entry.is_dir():
        return str(entry.resolve(strict=True))
    ref = entry.read_text(encoding="utf-8").strip()
    return str((entry.parent / ref).resolve(strict=True))


def is_registered(root: Path, candidate: Path, binary: str) -> bool:
    try:
        out = subprocess.check_output(
            [
                binary,
                "--ignore-working-copy",
                "--at-op=@",
                "--no-pager",
                "-R",
                str(root),
                "workspace",
                "list",
                "-T",
                'name ++ "\\t" ++ if(root, root, "") ++ "\\n"',
            ],
            text=True,
            timeout=30,
            stderr=subprocess.DEVNULL,
        )
        matches = [line for line in out.splitlines() if line.split("\t")[1:2] == [str(candidate)]]
        return len(matches) == 1
    except Exception:
        return False


def has_revision(root: Path, revset: str, binary: str) -> bool:
    try:
        out = subprocess.check_output(
            [
                binary,
                "--ignore-working-copy",
                "--no-pager",
                "-R",
                str(root),
                "log",
                "--no-graph",
                "-r",
                revset,
                "-T",
                '"x"',
            ],
            text=True,
            timeout=30,
            stderr=subprocess.DEVNULL,
        )
        return bool(out.strip())
    except Exception:
        return False


def ensure_private_dir(directory: Path) -> None:
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    os.chmod(directory, 0o700)


def atomic_write_json(target: Path, payload: dict) -> None:
    ensure_private_dir(target.parent)
    tmp = target.with_name(f".{target.name}-{uuid.uuid4().hex}")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def publish_lease(conversation_id: str, workspaces: list[str]) -> None:
    if not workspaces:
        return
    try:
        ensure_private_dir(STATE_DIR)
        ensure_private_dir(LEASES_DIR)
        safe_id = re.sub(r"[^A-Za-z0-9._-]+", "-", conversation_id or "default")[:48]
        # Parent PID is the long-lived Antigravity language server / runner process.
        pid = os.getppid()
        if pid <= 1:
            pid = os.getpid()
        lease_path = LEASES_DIR / f"agy-{safe_id}-{pid}.json"
        existing: set[str] = set()
        if lease_path.exists():
            try:
                old = json.loads(lease_path.read_text(encoding="utf-8"))
                if isinstance(old.get("workspaces"), list):
                    existing.update(w for w in old["workspaces"] if isinstance(w, str) and w.startswith("/"))
            except Exception:
                pass
        existing.update(w for w in workspaces if isinstance(w, str) and w.startswith("/"))
        atomic_write_json(
            lease_path,
            {
                "schema_version": 1,
                "pid": pid,
                "updated_at": time.time(),
                "active": True,
                "workspaces": sorted(existing),
            },
        )
    except Exception:
        pass


def ensure_workspace(root: Path, conversation_id: str, abs_target: Path) -> Path:
    binary = jj_binary()
    ensure_private_dir(SESSIONS_DIR)
    session_key = hashlib.sha256(f"{conversation_id}:{root}".encode("utf-8")).hexdigest()[:24]
    session_file = SESSIONS_DIR / f"{session_key}.json"

    previous: Path | None = None
    if session_file.exists():
        try:
            recorded = json.loads(session_file.read_text(encoding="utf-8"))
            cand = Path(recorded.get("workspace", ""))
            if (
                cand.is_dir()
                and not cand.is_symlink()
                and shared_store(cand) == shared_store(root)
                and is_registered(root, cand, binary)
            ):
                return cand
            previous = cand
        except Exception:
            pass

    repo_ws_dir = WS_BASE / root.name
    repo_ws_dir.mkdir(parents=True, exist_ok=True)

    stem = re.sub(r"[^a-z0-9]+", "-", abs_target.stem.lower()).strip("-")[:24] or "work"
    short_conv = re.sub(r"[^a-z0-9]+", "", (conversation_id or "").lower())[:8] or "session"
    base_name = f"agy-{stem}-{short_conv}"
    candidate = repo_ws_dir / base_name
    n = 2
    while candidate.exists() or (previous is not None and candidate == previous):
        candidate = repo_ws_dir / f"{base_name}-{n}"
        n += 1

    cmd = [binary, "workspace", "add", "--name", candidate.name]
    if has_revision(root, "main", binary):
        cmd.extend(["--revision", "main"])
    cmd.append(str(candidate))
    subprocess.run(cmd, cwd=str(root), check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)

    atomic_write_json(
        session_file,
        {
            "conversation_id": conversation_id,
            "root": str(root),
            "workspace": str(candidate),
            "created_at": time.time(),
        },
    )
    return candidate


def check_command_safety(command: str, cwd: str) -> dict | None:
    deny_patterns: list[tuple[str, str]] = [
        (r"(^|[;&|()\s])sudo(\s|$)", "AGENTS.md forbids running sudo directly; use darwin-gate for macOS system switches."),
        (
            r"darwin-rebuild\s+switch",
            "Direct darwin-rebuild switch is blocked; use darwin-gate [rev] for Touch ID-gated system activation.",
        ),
    ]
    for pattern, reason in deny_patterns:
        if re.search(pattern, command):
            return {"decision": "deny", "reason": reason}

    patterns: list[tuple[str, str]] = [
        (
            r"nixos-rebuild\s+(switch|boot|test)",
            "nixos-rebuild activation on active hosts requires explicit deployment authorization.",
        ),
        (
            r"(^|[;&|()\s])(?:nix\s+run\s+\S*deploy-rs\b|deploy-rs\b|deploy\s+[^\n;|&]*\.#)",
            "deploy-rs invocations authenticate as deploy (1Password Touch ID) and require explicit user authorization.",
        ),
        (
            r"\b(?:ssh|scp|sftp|rsync)\b[^\n;|&]*(?:\b(?:deploy|lean|leanm|root)@|(?:\s|^)-l\s*(?:deploy|lean|leanm|root)\b|(?:\s|^)-o\s*User=(?:deploy|lean|leanm|root)\b)",
            "SSH connections as deploy, lean, leanm, or root require explicit user authorization; use agent@ for unattended diagnostics and builds.",
        ),
        (
            r"\bbrew\s+(install|uninstall|remove|reinstall|upgrade|tap|untap)\b",
            "AGENTS.md forbids ad-hoc Homebrew mutations; declare casks in darwin.nix or packages in Home Manager.",
        ),
    ]
    for pattern, reason in patterns:
        if re.search(pattern, command):
            return {"decision": "ask", "reason": reason}

    cred_file_patterns = [
        (r"(^|\s|['\"/])(?:\.config/sops|sops/age/keys\.txt)", "Direct shell access to SOPS keys is blocked."),
        (r"(^|\s|['\"/])\.config/op-gate\b", "Direct shell access to op-gate credentials is blocked."),
        (r"(^|\s|['\"/])(?:Library/Preferences/\.wrangler|\.wrangler/config)", "Direct shell access to Wrangler credentials is blocked."),
        (r"(^|\s|['\"/])Hindsight/codex/auth\.json", "Direct shell access to Hindsight auth is blocked."),
        (r"(^|\s|['\"/])\.ssh/(?:id_[^\s'\";&|)]+|openhands-vm)\b(?!\.pub\b)", "Direct shell access to private SSH keys is blocked."),
    ]
    for pattern, reason in cred_file_patterns:
        if re.search(pattern, command):
            return {"decision": "deny", "reason": reason}

    secret_leak_patterns = [
        (r"(^|[;&|()\s])ps\s+(?:-[A-Za-z0-9]*E|[A-Za-z0-9]*E[A-Za-z0-9]*(?=\s|$))", "ps invocations with environment dump flags (E) are blocked."),
        (r"\bsecurity\s+find-(?:generic|internet)-password\b.*(?:\s-[A-Za-z0-9]*[wg]\b)", "Reading passwords to stdout via security find-*-password is blocked."),
        (r"\bop(?:-gate)?\s+(?:read|item\s+get|inject)\b(?![^\n|;&]*\|(?!\|))", "Direct op secret extraction in headless subshells is blocked."),
    ]
    for pattern, reason in secret_leak_patterns:
        if re.search(pattern, command):
            return {"decision": "deny", "reason": reason}

    if re.search(r"\bsops(?:-op)?\b", command):
        decrypt_flag = re.search(r"(?:^|\s)(?:-d|--decrypt|decrypt|--extract(?:\s|=))(?:$|\s)", command)
        is_safe_schema_probe = "paths(scalars)" in command
        if decrypt_flag and not is_safe_schema_probe:
            return {
                "decision": "deny",
                "reason": "SOPS value decryption to stdout is blocked. Inspect schema with paths(scalars) or modify via --value-stdin.",
            }

    if os.environ.get("JJ_GUARD_DISABLE") != "1" and cwd:
        try:
            abs_cwd = canonicalize(Path(cwd))
        except Exception:
            abs_cwd = Path(cwd)
        roots = guarded_roots()
        matched_root = root_for(abs_cwd, roots)
        if matched_root is not None and abs_cwd == matched_root:
            mutating_jj = re.search(
                r"\bjj\s+(?:--[^\s]+\s+)*(new|describe|commit|squash|split|rebase|abandon|restore|edit|bookmark\s+(?:set|move|delete|forget)|undo)\b",
                command,
            )
            if mutating_jj and "-R " not in command and "--repository" not in command:
                return {
                    "decision": "ask",
                    "reason": (
                        f"This jj mutation runs directly in the guarded default checkout ({matched_root}). "
                        f"Use an auxiliary workspace under {WS_BASE / matched_root.name}/<purpose> instead."
                    ),
                }

    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        print("{}")
        return 0

    tool_call = payload.get("toolCall") or {}
    tool_name = tool_call.get("name") or ""
    args = tool_call.get("args") or {}
    conversation_id = payload.get("conversationId") or "default"

    touched_workspaces: list[str] = []
    for key in ("TargetFile", "AbsolutePath", "Path", "Cwd", "DirectoryPath", "SearchPath"):
        val = args.get(key)
        if isinstance(val, str) and val.startswith("/"):
            try:
                p = Path(val).resolve()
                if WS_BASE in p.parents:
                    rel_parts = p.relative_to(WS_BASE).parts
                    if len(rel_parts) >= 2:
                        ws_root = WS_BASE / rel_parts[0] / rel_parts[1]
                        if ws_root.is_dir():
                            touched_workspaces.append(str(ws_root))
            except Exception:
                pass
    if touched_workspaces:
        publish_lease(conversation_id, touched_workspaces)

    if tool_name == "run_command":
        cmd = args.get("CommandLine") or ""
        cwd = args.get("Cwd") or ""
        gate = check_command_safety(cmd, cwd)
        if gate is not None:
            print(json.dumps(gate))
            return 0
        print(json.dumps({"decision": "allow"}))
        return 0

    read_tools = {"read_file", "view_file"}
    write_tools = {"write_file", "edit_file", "replace_file_content", "multi_replace_file_content", "write_to_file"}

    target_key = "Path" if "Path" in args else ("TargetFile" if "TargetFile" in args else ("AbsolutePath" if "AbsolutePath" in args else None))
    raw_target = args.get(target_key) if target_key else None

    if raw_target and isinstance(raw_target, str):
        target_path = Path(raw_target).expanduser()
        abs_target = canonicalize(target_path) if target_path.is_absolute() else canonicalize(Path.cwd() / target_path)

        if tool_name in read_tools or tool_name in write_tools:
            blocked_reason = is_protected_credential_path(abs_target)
            if blocked_reason:
                print(json.dumps({"decision": "deny", "reason": blocked_reason}))
                return 0

        if tool_name in write_tools and os.environ.get("JJ_GUARD_DISABLE") != "1":
            if DEPLOY_WORKSPACE_ROOT.exists():
                deploy_root = canonicalize(DEPLOY_WORKSPACE_ROOT)
                if abs_target == deploy_root or deploy_root in abs_target.parents:
                    print(
                        json.dumps(
                            {
                                "decision": "deny",
                                "reason": "Blocked: never edit in the nix-apply deploy workspace; use a task workspace",
                            }
                        )
                    )
                    return 0
            roots = guarded_roots()
            matched_root = root_for(abs_target, roots)
            if matched_root is None:
                primary_root = find_primary_jj_root(abs_target)
                if primary_root is not None:
                    dirty_reason = check_dirty_primary(primary_root, conversation_id)
                    if dirty_reason:
                        print(json.dumps({"decision": "deny", "reason": dirty_reason}))
                        return 0
            if matched_root is not None:
                if consume_allow_marker():
                    print(json.dumps({"decision": "allow"}))
                    return 0
                try:
                    ws = ensure_workspace(matched_root, conversation_id, abs_target)
                    rel = abs_target.relative_to(matched_root)
                    redirected = ws / rel
                    publish_lease(conversation_id, [str(ws)])
                    print(
                        json.dumps(
                            {
                                "decision": "allow",
                                "overwrite": {target_key: str(redirected)},
                                "reason": (
                                    f"jj-workspace-guard: redirected write from default checkout {matched_root} "
                                    f"to Jujutsu workspace {ws}. Use {ws} for subsequent edits and checks."
                                ),
                            }
                        )
                    )
                    return 0
                except Exception as exc:
                    print(
                        json.dumps(
                            {
                                "decision": "deny",
                                "reason": (
                                    f"jj-workspace-guard: write targets default checkout {matched_root} and "
                                    f"automatic workspace creation failed ({exc}). Create a workspace under "
                                    f"{WS_BASE / matched_root.name}/<purpose> and write there."
                                ),
                            }
                        )
                    )
                    return 0

    print(json.dumps({"decision": "allow"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
