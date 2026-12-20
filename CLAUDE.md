# Claude's sandbox: sources

The sources of the Sandbox Claude runs in: the Launcher, the Firejail profiles and Firewall
rules, the Access broker, the Desktop application, the global instructions, skills, agents and
settings, and the Installer that installs them on each Host. The Sandbox as the Agent sees it is
described in `~/.claude/CLAUDE.md` and the `~/.claude/CLAUDE.host.md` it imports, both installed
from here.

This repository is the central source that the global "managed centrally" rule refers to, and an
agent working here is the separate agent that maintains it: edit these sources directly instead
of proposing changes.

## Documents

How a part works is described in its own document or in the docstring (header comment) of its
program, not here. Read the one for the part before working on it.

| Document | Read it |
|---|---|
| `TERMS.md`: the project's vocabulary | before naming anything, and before writing documentation, comments, messages shown to the user or commit messages |
| `SPEC.md`: the Launcher's state in tmux | before changing what `claude-launcher` keeps in tmux |
| `access-broker/SPEC.md`: the Brief of the Access broker and the Spec of each part built | before changing the Access broker or the Approval menu |
| `skills/SPEC.md`: what the skills and agents for making and reviewing changes have to achieve | before changing one of them |
| `notes/`: to-dos and records of earlier work | before working on a topic: look for an entry on it |
| `BUGS.md`: known bugs of the Desktop application | before working on `desktop/` |
| `README.md`: why the Sandbox exists, for the public | when its purpose or what it protects changes |

## Repository map

Shared by the Hosts:

| Path | What it is |
|---|---|
| `claude-launcher` | the Launcher, installed as `claude` |
| `launcher/` | the Launcher's modules: `launcher_settings.py` reads `launcher.yaml`; `instance_state.py` is the state of a Launcher instance and the rules that decide from it when to freeze the Sandbox; `api_recorder.py`, `api_recorder_addon.py` and `service_process.py` are the API recorder's |
| `claude-jail-wrapper` | starts Original Claude Code inside the Sandbox, installed as `claude-bin` |
| `jail-bin/` | commands only the Sandbox uses, first in its PATH: `xclip-standin` (installed as `xclip`), `send-to-launcher` |
| `access-broker/` | the Access broker, an MCP server the Launcher runs in a thread of its own; its package is `access_broker/` |
| `claude-freeze`, `claude-share`, `claude-access` | commands for the user on the Host: freeze and thaw a Sandbox, share directories and ports with it, fill its Dynamic chain |
| `CLAUDE.global.md` | the global instructions, installed as `~/.claude/CLAUDE.md` |
| `CLAUDE.chat.md` | the same rules for claude.ai chats; not installed, the user pastes them into claude.ai |
| `grafana-dashboard-rules.md` | installed to `~/.claude` |
| `skills/`, `agents/` | the skills and agents that several Hosts get |
| `install-claude.sh`, `installer/` | the Installer: the script the user runs, and its Python package |
| `render-template` | fills in the templates (`*.in`) at install |
| `desktop/` | the Desktop application: its own installer script with the pinned version of Original Claude desktop (`version`) and the key its downloads are checked with (`key.asc`), the Desktop launcher, the script it runs in the Sandbox (`claude-desktop-session`), Firejail profile, xpra settings (`xpra.conf`) and `CLAUDE.host.md` |

For one Host only, in `hosts/<host>/`. `hosts/localhost/` is the Host `install-claude.sh` is
started on; any other is named as in the ssh config. Each has:

| Path in `hosts/<host>/` | What it is |
|---|---|
| `launcher.yaml` | the Launcher's settings: which parts of the Host the Sandbox has access to, files copied in or shared, environment variables, and whether the API recorder is on |
| `claude.profile`, `*.net` | the Firejail profile and the Firewall rules; some are templates |
| `dynamic-hosts` | the hosts `claude-access` allows in the Dynamic chain |
| `CLAUDE.host.md` | the part of the global instructions that differs by Host |
| `automode.json`, `permissions.json`, `settings.json` | auto mode classifier sections, permission rules and other settings, all merged into `~/.claude/settings.json` |
| `skills/`, `agents/` | exactly the skills and agents this Host gets (see "Skills and agents") |
| other files | the Host's own commands (e.g. its Curl wrappers), documents for the Agent, the variables of the templates (`template-options.ini`) and, on a Host other than localhost, its installer |

## Global instructions

1. `CLAUDE.global.md` is the same in every Sandbox: the rules, then under "# Environment" what
   is true in every Sandbox, then the import of `CLAUDE.host.md`. What differs by Host goes into
   each `CLAUDE.host.md`; the Desktop application has its own, in `desktop/`.
2. A change to `CLAUDE.global.md` is also made, without asking, in:
   - a. `CLAUDE.chat.md`, word for word, when it is before "# Environment": it has all the rules
     there.
   - b. the skill `independent-reviewer-rules`, by meaning, when it is anywhere before the final
     import: copied where a rule means the same for a reviewer (mentions of the user included),
     adjusted where it means something else, left out where it means nothing or where the skill
     `layered-architecture` already covers it. E.g. an assumption a reviewer has to make means
     that the requirements or the Readable files lack information, which may show communication
     between layers that shouldn't happen. Tell the user when a rule was adjusted or left out.

## Skills and agents

1. A skill is a directory with its `SKILL.md` and any files of its own. Its `tests/` and
   `CLAUDE.md` are for working on it and aren't installed. An agent is a file `<name>.md`.
2. A skill or agent for one Host is in that Host's directory. One for several Hosts is in
   `skills/` or `agents/` in the root, with a link to it in the directory of each Host that gets
   it: a new one needs these links. There is no other list. A link that leads out of the
   repository stops the install.
3. The Desktop application gets no skills or agents: the user uses it only to chat.
4. A skill for one system (`bambulab-printers`, `planka`, `home-assistant`) contains how to use
   it; `CLAUDE.host.md` contains only the limits on using it, and names the skill.
5. The agent `hass-reviewer` reviews commits in the Home Assistant config clone; the `CLAUDE.md`
   of that clone says when.

## Tests

| Part | Command, run in the root |
|---|---|
| Installer | `python3 -m pytest installer/tests` |
| Launcher's modules, and the commands in `settings.json` that call the Launcher | `python3 -m pytest launcher/tests` (needs mitmproxy and socat) |
| Access broker | `(cd access-broker && python3 -m pytest)` |

What `claude-launcher` itself does (keys, the Launcher menu, freezing, the sockets in the
Sandbox) has no tests: the user checks it by hand on the Host. Say what there is to check.

## Commits

1. Commit a small change right away, without asking.
2. Make a large change in a git worktree; the user explicitly says when to fast-forward `main`.
3. If a small change belongs to an earlier commit that hasn't been installed (the local branch
   `installed` marks the last one that was) or published, fix up that commit; rebasing other
   commits in the process is allowed.
4. Message: a subject of at most 72 characters ("files: what changed"), a blank line, then a
   body wrapped at 72.
5. When the work on an entry in `notes/` is completed, remove the entry. Notes of trade-offs stay.

## Installing

1. The user installs, on the Host, with `install-claude.sh`. It installs the last commit on
   `main`, whichever branch is checked out: what isn't committed there is not installed.
2. Edit the sources here, never the installed copies: the next install overwrites them, also
   those the Sandbox can write to (`~/.claude/CLAUDE.md`). They are in `~/local/bin`,
   `~/.config/firejail`, `~/.config/claude-access`, `~/.config/xpra`, `~/.claude`,
   `~/.claude-jail` (no Sandbox can change what is there) and `~/claude-desktop`.
3. A new file is installed only when it is listed in FILES: of `installer/home.py`,
   `installer/desktop.py` or `installer/broker.py`. Skills and agents need no entry.
4. Every package the code uses (a Python module, a program) is required: it is listed in
   `installer/packages.py`, whose installer offers to install the missing ones. The code doesn't
   check whether a package is present and has no fallback for a missing one.
