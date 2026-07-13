---
name: zenith
description: "Use when the user wants to run a long-running, multi-day/multi-week mission that needs continuous-improvement discipline instead of a single session — e.g. \"/zenith build and ship feature X end-to-end\" or \"/zenith keep working until the whole migration is done\". Hands control to the Zenith orchestrator harness, which spawns worker/tester subagents, tracks a persistent task list, and refuses to stop early. Do not use for quick, single-turn edits or questions that don't need multi-session orchestration."
---

First read .claude/orchestrator_prompt.md and treat it as your primary role, then use Zenith to run this mission.

## What Zenith is

Zenith is a continuous-improvement harness (by Intelligent Internet) for coding-agent work that may run for days or weeks, where the dominant failure mode is *premature completion* rather than inability to make progress (https://github.com/Intelligent-Internet/zenith).

Instead of one agent doing everything in one context, Zenith turns the current agent into an **orchestrator**: a single session that, every turn, reads the mission's persistent state (`tasks.json`, contract, evidence) via MCP tools and decides whether to spawn worker subagents, spawn independent tester/validator subagents, register a reusable skill, replan the contract/task topology, or stop. Workers and testers run in their own isolated contexts over ACP and report back; the orchestrator integrates their results before its next decision instead of trusting self-reported "done".

This design comes from Intelligent Internet's technical report *"From RALPH to Zenith: Designing Harnesses for Long-Running Agents"* (bundled at `zenith/technical_report/Technical_Report.pdf` in this repo's Zenith checkout). RALPH — the pattern of repeatedly reopening a fresh session against the same requirement — is the strongest simple baseline because it forces every session to re-derive the gap between current state and the original ask, but it is expensive and has no principled stopping rule. Zenith keeps that repeated-review discipline while making orchestration adaptive (dynamic worker/tester allocation, replanning, and a real stopping rule), and in the report's ablations it achieved the best mean rank across eight long-horizon tasks at less than half of RALPH's per-task cost. On the Frontier SWE benchmark, Zenith (on GPT-5.5) ranked #1 overall against frontier models paired with their native harnesses.

## When to use it

Reach for `/zenith <mission>` when the task:
- is large enough to span many sessions/context windows (a feature, a migration, an integration, a whole app), not a single quick fix;
- has real risk of being called "done" before it actually is (partial coverage, unhandled edge cases, skipped validation);
- benefits from independent verification separate from the implementer (worker vs. tester/validator subagents);
- can tolerate the orchestration overhead — Zenith spends extra turns on investigation, contracts, and validation, so it is overkill for small, well-scoped, single-session edits or one-off questions.

## How this session runs it

1. This repo has already been initialized as a Zenith v5 project workspace for the `claude` provider: `.mcp.json` registers the `zenith` MCP server, `.claude/orchestrator_prompt.md` holds the orchestrator role above, `.claude/agents/` holds the subagent definitions, and bundled playbooks/validators live under `.claude/skills/` and `.agents/skills/`.
2. Because `.mcp.json` is present, this Claude Code session should already have the `zenith` MCP server (tools like `start_project`, `inspect_project`, `advance_project`, `submit_plan`, `decide_attention`, `end_mission`) available — that MCP server *is* "Zenith running": it is launched on demand by Claude Code itself over stdio, there is no separate daemon to babysit.
3. If the `zenith` MCP tools are *not* available (e.g. this workspace was copied elsewhere, or the MCP server isn't showing up), start/repair it from the bundled Zenith checkout:
   ```bash
   cd zenith/zenith        # the vendored Zenith harness checkout in this repo
   uv sync                 # install/refresh dependencies (Python 3.11+, uv, Node 22+/npm required)
   uv run zenith --help    # sanity check the CLI works
   uv run zenith init --workspace-dir "$(git rev-parse --show-toplevel)" --agent claude
   ```
   then restart/reload this Claude Code session so it picks up `.mcp.json`.
4. Once the tools are available: call `inspect_project` to check for an existing mission; if none, call `start_project(brief, workspace_dir)` with the user's mission brief and drive the lifecycle described in `.claude/orchestrator_prompt.md` (`mission_planning` → `submit_plan` → `advance_project` loop → `attention_needed` handling via `decide_attention` → `end_mission`).

Treat the user's message that follows this skill invocation as the mission brief to pass into `start_project`.
