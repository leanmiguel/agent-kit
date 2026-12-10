// OpenCode plugin for Jujutsu workspace isolation and command safety.
// Works across any repository containing `.jj`, with extra protection for
// nix-config's default and deploy checkouts when present.
import { execFile } from "node:child_process";
import { existsSync, lstatSync, realpathSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, isAbsolute, join, resolve, sep } from "node:path";
import { promisify } from "node:util";

const run = promisify(execFile);
const JJ_TIMEOUT_MS = 1500;
const BLOCK_PREFIX = "Blocked:";
const HOME = homedir();
const WS_BASE = process.env.JJ_WORKSPACES_DIR || join(HOME, "Developer/work/jj-workspaces");
const NIX_CONFIG_ROOT = join(HOME, "Developer/projects/nix/nix-config");
const NIX_DEPLOY_ROOT = join(WS_BASE, "nix-config/deploy");

const realOrResolve = (p) => {
  try {
    return realpathSync(p);
  } catch {
    return resolve(p);
  }
};

const isInside = (target, root) => {
  const abs = realOrResolve(target);
  const base = realOrResolve(root);
  return abs === base || abs.startsWith(base + sep);
};

// "<workspace root>\t<change id>" for changes already acknowledged.
const acknowledged = new Set();
// Checks on one workspace run one at a time, so parallel edits can't both block.
const queues = new Map();

const isDirectory = (path) => {
  try {
    return lstatSync(path).isDirectory();
  } catch {
    return false;
  }
};

const findWorkspaceRoot = (path) => {
  let dir = dirname(path);
  while (!existsSync(dir)) dir = dirname(dir);
  for (;;) {
    if (existsSync(join(dir, ".jj"))) return dir;
    const parent = dirname(dir);
    if (parent === dir) return undefined;
    dir = parent;
  }
};

const jj = async (root, ...args) =>
  (await run("jj", ["--color", "never", ...args], { cwd: root, timeout: JJ_TIMEOUT_MS })).stdout;

const check = async (root) => {
  const [changeId, empty, description] = (
    await jj(
      root,
      "log",
      "-r",
      "@",
      "--no-graph",
      "-T",
      'change_id.short(12) ++ "\\t" ++ empty ++ "\\t" ++ description.first_line()',
    )
  )
    .trim()
    .split("\t");
  const key = `${root}\t${changeId}`;
  const seen = empty === "true" || acknowledged.has(key);
  acknowledged.add(key);
  if (seen) return;
  const stat = (await jj(root, "diff", "--stat").catch(() => "")).trim().split("\n").slice(0, 12).join("\n");
  throw new Error(
    [
      `${BLOCK_PREFIX} the working copy at ${root} is a primary Jujutsu workspace whose change ${changeId}` +
        ` (${description || "no description"}) already has changes you did not make in this session:`,
      stat,
      "",
      "Decide before editing:",
      "- this is the same task: repeat the edit, it will go through now",
      "- a separate task on this stack: run `jj new -m \"<description>\"` first",
      "- parallel or isolated work: run `jw add <purpose>` and work in that workspace",
    ].join("\n"),
  );
};

/** Resolves a tool's path argument against the session directory. */
export const resolveTarget = (path, directory) =>
  typeof path === "string" && path !== "" ? (isAbsolute(path) ? path : resolve(directory, path)) : undefined;

const guardDisabled = () =>
  process.env.JJ_WORKSPACE_GUARD === "off" || process.env.JJ_GUARD_DISABLE === "1";

/**
 * Throws a "Blocked:" error when `absolutePath` lies in a primary Jujutsu
 * workspace whose working-copy change has not been acknowledged yet. Anything
 * else, including jj failures and timeouts, lets the edit through.
 */
export const checkEdit = async (absolutePath) => {
  if (!absolutePath || guardDisabled()) return;
  if (existsSync(NIX_DEPLOY_ROOT) && isInside(absolutePath, NIX_DEPLOY_ROOT)) {
    throw new Error(
      `${BLOCK_PREFIX} never edit in the nix-apply deploy workspace (${NIX_DEPLOY_ROOT}); ` +
        "create or use a task workspace with `jw add <purpose> -r main`.",
    );
  }
  if (existsSync(NIX_CONFIG_ROOT) && isInside(absolutePath, NIX_CONFIG_ROOT)) {
    throw new Error(
      `${BLOCK_PREFIX} never edit in the nix-config default checkout (${NIX_CONFIG_ROOT}); ` +
        "create or use an auxiliary workspace with `jw add <purpose> -r main` and work there.",
    );
  }
  const root = findWorkspaceRoot(absolutePath);
  // A secondary workspace keeps `.jj/repo` as a file pointing at the primary.
  if (!root || !isDirectory(join(root, ".jj", "repo"))) return;

  const previous = queues.get(root) ?? Promise.resolve();
  const current = previous.then(() => check(root));
  queues.set(root, current.catch(() => {}));
  try {
    await current;
  } catch (error) {
    if (error?.message?.startsWith(BLOCK_PREFIX)) throw error;
  }
};

const EDIT_TOOLS = new Set(["edit", "write"]);

const OP_SECRET_RE = /\bop(?:-gate)?\s+(?:read|item\s+get|inject)\b(?![^\n|;&]*\|(?!\|))/;
const KEYCHAIN_STDOUT_RE = /\bsecurity\s+find-(?:generic|internet)-password\b.*(?:\s-[A-Za-z0-9]*[wg]\b)/;
const PRIV_SSH_RE = /\b(?:ssh|scp|sftp|rsync)\b[^\n;|&]*(?:\b(?:deploy|root)@|(?:\s|^)-l\s*(?:deploy|root)\b|(?:\s|^)-o\s*User=(?:deploy|root)\b)/;
const SOPS_DECRYPT_RE = /(?:^|\s)(?:-d|--decrypt|decrypt|--extract(?:\s|=))(?:$|\s)/;

function checkShellCommand(command) {
  if (OP_SECRET_RE.test(command)) {
    throw new Error(
      "Blocked: direct op/op-gate secret extraction without piping; " +
        "pipe the output into the consuming command (e.g. `op read ... | curl -K -`).",
    );
  }
  if (KEYCHAIN_STDOUT_RE.test(command)) {
    throw new Error("Blocked: reading Keychain passwords to stdout via security find-*-password.");
  }
  if (PRIV_SSH_RE.test(command)) {
    throw new Error(
      "Blocked: direct SSH as deploy or root; use agent@ for diagnostics, " +
        "or deploy .#<node> for NixOS deployments.",
    );
  }
  if (/\bsops(?:-op)?\b/.test(command) && SOPS_DECRYPT_RE.test(command) && !command.includes("paths(scalars)")) {
    throw new Error(
      "Blocked: SOPS value decryption to stdout. Inspect schema with " +
        "paths(scalars) or modify via --value-stdin.",
    );
  }
}

const targetPath = (ev) => {
  const input = ev.input ?? {};
  if (EDIT_TOOLS.has(ev.tool)) return input.path ?? input.filePath;
  if (ev.tool === "ast_grep_replace" && input.dryRun === false) return input.paths?.[0] ?? ".";
  return undefined;
};

export default {
  id: "jj-workspace-guard",
  setup(ctx) {
    const directories = new Map();
    const sessionDirectory = async (sessionID) => {
      if (!directories.has(sessionID)) {
        const session = await ctx.session.get({ sessionID });
        directories.set(sessionID, session?.location?.directory ?? process.cwd());
      }
      return directories.get(sessionID);
    };

    ctx.tool.hook("execute.before", async (ev) => {
      const input = ev.input ?? {};
      if ((ev.tool === "shell" || ev.tool === "bash") && typeof input.command === "string") {
        if (!guardDisabled()) checkShellCommand(input.command);
        return;
      }
      let path;
      try {
        path = resolveTarget(targetPath(ev), await sessionDirectory(ev.sessionID));
      } catch {
        return;
      }
      await checkEdit(path);
    });
    return () => {};
  },
};
