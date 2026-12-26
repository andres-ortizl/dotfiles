# Agent profiles

Personal rules per repository, added on top of the generic stack. They are the user's, not the team's: nothing here is committed to the repository it applies to.

## Layers

| Layer | File | Loaded for |
|---|---|---|
| Generic rules | `dotfiles/AGENTS.md` (= `~/.claude/CLAUDE.md`) | every session and subagent, every repo |
| Generic agents | `config/agents/roles/{explorer,coder,reviewer,designer}.md` | the agent of that name, every repo |
| Repo rules (team) | the repo's own `CLAUDE.md`, `CONTRIBUTING.md`, `.greptile/` | everyone working in that repo |
| Repo profile (personal) | `config/agents/profiles/<repo>/<role>.md` | the user's sessions in that repo only |
| Kinds of change (generic) | the `coding` skill | a change of that kind, every repo |
| Kinds of change (personal) | `config/agents/profiles/<repo>/coding/<topic>.md`, indexed in `main.md` | a change of that kind, that repo |
| Repo delivery (personal) | `config/atelier/<folder name>.toml`: `immutable_paths` (files that keep old text) and `[delivery]` with `mode` (`stack` with `max_prs`, or `single` with `reason`) and `bot`, and `[agents]` (`coder = "pi:openai/gpt:high"`) for loops that mix harnesses | the `atelier` program; without a file, `stack` with 10 |
| Facts | auto-memory (`~/.claude/projects/.../memory/`) | the main agent only; subagents never see it |

The `retro` skill says in which layer a rule goes and how it changes.

## Roles

| Role | Agent | Profile file |
|---|---|---|
| main | the session you talk to | `main.md` |
| explorer | `explorer` | `explorer.md` |
| coder | `coder` | `coder.md` |
| reviewer | `reviewer` | `reviewer.md` |

The model of each role in each harness is in `config/agents/models.toml`. After a change there or in `config/agents/roles/`, run `atelier install ~/code/dotfiles/config/agents`: it writes the roles for Claude Code, OpenCode and Pi.

Any other agent type gets no profile. The built-in `Explore` agent is denied (`permissions.deny: ["Agent(Explore)"]`) because it skips `CLAUDE.md`.

## How a profile is loaded

`config/claude/hooks/profile.sh` runs on two hooks in `~/.claude/settings.json`:

- `SessionStart` adds `main.md` to the main agent.
- `SubagentStart` adds the role's file to each subagent. `SessionStart` context never reaches subagents, so they need their own hook.

The hook finds the profile from the session's directory: `git remote -v` must contain `anyformat-ai/anyformat-monorepo` for the `anyformat` profile. This matches every worktree of the repo. Anything else (another repo, no git, a missing file, bad input) prints `{}` and adds nothing.

## Add a profile for another repo

1. Create `profiles/<name>/` with the role files you need. A missing file means no extra rules for that role.
2. Add a branch to the `case "$remotes"` block in `profile.sh` that matches the repo's remote and sets `profile=<name>`.
3. Check it: `echo '{"hook_event_name":"SubagentStart","cwd":"<repo path>","agent_type":"coder"}' | config/claude/hooks/profile.sh`

## Change a rule

Follow the `retro` skill. A profile applies from the next session or subagent. A role applies after `atelier install`.
