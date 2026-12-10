---
name: jj-restructure
description: Safely split, reparent, or merge existing Jujutsu changes when the requested result requires rewriting an established revision graph. Use only for deliberate history restructuring such as decomposing a mixed change, extracting prerequisites from an existing stack, or constructing a local dependency merge. Do not use for routine status or history inspection, workspace coordination, ordinary new changes or stacks, descriptions, bookmarks, pushes, or general clean-history work. Plan and obtain approval before structural mutations.
---

# Jujutsu change restructuring

Reorganize existing work without confusing commit ancestry with actual dependencies. This skill is repository- and language-independent; discover project conventions rather than assuming branch names, paths, build tools, or hosting workflows.

## When to use

Load this workflow only when the task requires changing the boundaries or
parentage of **existing** revisions in a way that needs a preservation plan.
At least one of these must be the requested operation:

- Split an existing mixed change into independently reviewable revisions.
- Extract or move prerequisites across existing stacks.
- Create or update a local dependency merge, including a nested megamerge.
- Perform a multi-revision graph rewrite whose combined content must be proven
  equivalent before and after.

Do **not** load this workflow merely because Jujutsu is present or clean history
matters. Routine work stays under the repository's normal Jujutsu rules,
including:

- `jj status`, `jj log`, `jj diff`, or explaining the current graph.
- Creating or describing a new change or an ordinary linear feature stack.
- Creating, selecting, updating, or coordinating workspaces.
- Routine bookmarks, publication, conflict resolution, or a straightforward
  rebase that does not redesign review boundaries or dependency structure.
- Keeping unrelated edits separate, leaving an empty working-copy change, or
  other everyday history hygiene.

If the task can be completed with ordinary change and workspace operations
without redesigning existing revision boundaries or dependencies, this skill
does not apply. Prefer ordinary stacks when they suffice; dependency merges are
an explicit restructuring choice, not a default.

## 1. Establish scope and current state

- Distinguish permission to **plan**, **restructure history**, and **implement code**. Loading this skill does not grant any of them. A planning request is read-only.
- Establish which existing work must be preserved, desired review boundaries, permitted content changes, and the intended final checkout. Resolve these from the conversation and repository before asking.
- Read `jj status` and targeted history with explicit parent relationships. In Jujutsu, a nonempty working-copy change is normal, not a reason to discard or stash it.
- Inspect relevant change diffs and callers to identify dependencies. Descriptions and visual graph positions alone are insufficient.
- Discover the intended base, bookmarks, published/immutable revisions, and affected descendants. Do not assume a branch called `master` or `main`, or that new work belongs on the previous task's stack.
- Treat unexpected edits or checkout changes as user work. Reconcile them before proceeding; never restore over them automatically.
- Use narrow revision queries rather than dumping all repository history. Do not search VCS internals or build outputs for source references.

## 2. Map dependencies separately from review boundaries

Identify three kinds of relationship:

- **Code/build:** symbols, configuration types, schemas, or artifacts required to compile or load a change.
- **Runtime:** services or deployed resources needed to exercise behavior, but not necessarily to build it.
- **Review:** changes the user wants reviewed or published independently.

Current commit order does not prove dependency. Shared files can create textual conflicts without creating a logical dependency. Conversely, a small diff can still depend on a type introduced by another stack.

A local dependency merge can combine independently reviewable prerequisites, with dependent implementation in a child change. A second merge can compose that result with other prerequisites. Move upstream prerequisites out of the downstream graph before constructing such a topology: no revision may become its own ancestor.

All merge parents must be in the same repository. Coordinate cross-repository artifacts separately; do not pretend a local merge resolves those dependencies.

## 3. Propose and approve the target graph

Before structural mutations, present a compact plan containing:

- Current and proposed graphs, labeled with real change IDs and descriptions.
- Which changes move, split, remain untouched, or require explicit approval to abandon.
- Local-only merges and the publication implications for their descendants.
- Expected shared-file conflicts and the intended validation boundaries.
- Where the working copy will finish.

Distinguish existing work from future implementation. Do not create stubs, remove behavior, or invent new abstractions to make a graph look complete.

Wait for approval unless the user has already approved this exact plan. If new evidence requires materially different ownership, content, or dependency decisions, revise the plan before acting.

## 4. Execute with explicit revision semantics

Before rewriting, record the original commit IDs for each combined integration tip to preserve and a recent operation-log reference. Use stable **change IDs** to address revisions through rewrites; use the recorded **commit IDs** as fixed content baselines. No backup bookmark is needed unless requested.

Consult the installed command help when flags or behavior are uncertain. In particular:

- `jj rebase -r` moves selected revisions. Descendants outside the selection reconnect across the gap using the old parents; do not assume they follow the moved revision.
- `jj rebase -s` moves a revision and its descendants.
- `jj rebase -b` selects a branch relative to the destination. Avoid an implicit selector when its scope could include unrelated work.
- Insertion options also affect surrounding descendants. Check their exact scope before using them.

Prefer non-interactive file-based `jj split` with explicit filesets and a supplied description when boundaries are disjoint by file. A same-file split requires deliberate hunk/content selection; do not treat the entire file as belonging to one part just for convenience.

When changing a merge's parent set, explicitly preserve every intended parent. Include prerequisite heads rather than redundant ancestors. Reattach dependent work explicitly where necessary.

Work in small structural steps and inspect actual parent relationships after each. Verify checkout and conflicts before editing after a move. Do not infer parentage from a revision appearing visually above another in the graph.

## 5. Resolve conflicts without expanding scope

- Inspect each conflict and the contributing diffs. Preserve each independent change's intended contribution, rather than blindly choosing a whole side.
- Keep independent branches free of accidentally imported prerequisites. Combine their overlapping additions at the dependency merge.
- An unchanged file snapshot may be restored from a recorded revision only when its complete contents are known to be appropriate for that boundary.
- Keep feature implementation in ordinary changes. An empty local merge is convenient, but necessary merge resolutions legitimately make it nonempty; never erase them merely to enforce emptiness.
- If a proposed split cannot compile without a behavioral refactor, report the dependency and seek separate implementation approval. Do not manufacture a compiling stub or duplicate implementation.
- On an unexpected result, inspect current parents, conflicts, and operation history before further mutation. Do not blindly undo or restore an old operation over concurrent user work. Recovery must account for work added since the checkpoint.

## 6. Verify preservation and independence

Compare every preserved integration result with its original commit snapshot:

```bash
jj diff --from <original-commit-id> --to <final-integration-change-id> --summary
```

For a rearrangement-only task, expect no output. Investigate every difference; do not label altered files as a history-only change. If content changes were authorized, explain and verify those differences instead. Per-change diffs may legitimately change as boundaries move, even when the final combined tree is identical.

Also verify:

- Direct parents match the approved graph; independent changes use the intended base.
- No affected revision has unresolved conflicts, not just the current checkout.
- No work was accidentally duplicated, lost, or published.
- Newly independent boundaries pass appropriate compilation or focused checks.
- The final checkout matches the plan.

Keep validation proportional and respect the user's restrictions. Identical content does not need an automatic rerun of every suite. Run builds that share workspace outputs or locks sequentially. Do not install infrastructure or start external services merely to verify a history-only operation.

## 7. Publication and handoff

Local dependency merges and changes whose ancestry includes them must not be pushed accidentally. Publishing a descendant also publishes its ancestry. Usually, publish the independent prerequisite stacks, then rebase dependent implementation onto the landed base before publishing it. Any different stacked-PR strategy needs an explicit plan.

Do not create or move bookmarks, push, or alter unrelated stacks without authorization. Never make repository restructuring a reason to change global Jujutsu settings.

Finish with:

- A compact final graph and useful change IDs.
- Confirmation of whether the combined content changed.
- Validation performed and any limitations.
- Current checkout and what remains future work.

Update an existing designated project note when applicable, separating verified implementation from proposals. Do not create additional documentation files automatically.
