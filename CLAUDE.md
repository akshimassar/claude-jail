# This directory

Sources of the sandbox Claude runs in (the environment itself is described in the global
`~/.claude/CLAUDE.md`, installed from `CLAUDE.global.md` here, and the
`~/.claude/CLAUDE.host.md` it imports).
This repository is the central source the global "managed centrally" rule refers to; an agent
working here is the separate agent that maintains it, so it edits these sources directly
instead of proposing changes.
- Shared by the hosts, in the root: claude-launcher (the launcher, installed as claude),
  claude-jail-wrapper (starts Claude Code inside the jail, installed as claude-bin),
  claude-freeze, claude-share, claude-access (dynamic access: fills the DYNAMIC_ALLOW chain from
  the host's dynamic-hosts), render-template (fills in the .in templates at install, variables
  from template-options.ini next to the template, addresses last looked up cached in the
  untracked hosts-cache.ini), jail-bin/ (utilities only the jail uses, installed to
  ~/.claude-jail/bin, read-only in the jail and first in its PATH via claude-bin; xclip-standin,
  installed as xclip: outputs the image the launcher saves on Ctrl-V; send-to-launcher: sends the
  input of the hooks and of the status line command in settings.json to the launcher's socket),
  CLAUDE.global.md (see below), grafana-dashboard-rules.md (installed to ~/.claude), installer/
  (the Python package the installers run, see its __init__.py; tests:
  `python3 -m pytest installer/tests`).
- For one host only, in `hosts/<host>/`: localhost is the host install-claude.sh is started on,
  any other is named as in the ssh config. Each has its launcher.yaml (the launcher's settings:
  which parts of the host the sandbox has access to, files copied in or shared, env, and the
  API recorder's switch; read at its start from ~/.claude-jail/launcher.yaml, which no sandbox has access to), dynamic-hosts,
  firejail profile, network filters, CLAUDE.host.md and the settings (automode.json: auto mode
  classifier sections, permissions.json: permission rules, settings.json: other settings, all
  merged into ~/.claude/settings.json).
- `hosts/localhost/` also has hass-curl, hass-grafana-curl, hass-sync, curl-bambulab and
  planka-curl; claude.profile.in and non-local-and-ha.net.in are templates.
- The launcher's modules in `launcher/`, installed to ~/.claude-jail/launcher, which no sandbox
  has access to (listed in FILES of both installers): launcher_settings.py reads launcher.yaml;
  the API recorder's are below; instance_state.py is the state of a launcher instance (the
  agent and user phases, the session state) and the rules that decide from it when to freeze
  the sandbox. It knows nothing of the terminal, tmux, systemd or file descriptors:
  claude-launcher passes the events to it and carries out the effects. Tests:
  `python3 -m pytest launcher/tests` (also of the commands in settings.json that call the
  launcher; needs mitmproxy and socat); what claude-launcher does with the modules is checked by
  hand.
- API recorder (on both hosts; api_recorder in launcher.yaml): all API requests of Claude Code go
  through it (ANTHROPIC_BASE_URL), to a socat in the sandbox, then on the host a socat and a
  mitmdump (Arch: mitmproxy), which records them in ~/.claude-jail/api-dumps. These files hold
  whole conversations; no sandbox has access to them. In `launcher/`: api_recorder.py runs the
  programs (each a ServiceProcess of service_process.py), api_recorder_addon.py is loaded by
  mitmdump. When one of the programs ends, the launcher stops claude. What it costs and the
  alternative: `notes/API recorder trade-offs.md`.
- Global instructions: `CLAUDE.global.md`, installed as ~/.claude/CLAUDE.md, the same in
  every sandbox: the rules, then under "# Environment" what is true in every launcher's sandbox,
  ending with an @import of ~/.claude/CLAUDE.host.md. Each host has its own `CLAUDE.host.md`,
  and so does the desktop app (in `desktop/`), installed next to it, with what differs by host.
- Access broker in `access-broker/`: the MCP server on the host through which the agent asks for
  access to what is outside the sandbox, and the user approves it in a dialog box the launcher draws over
  claude's screen. SPEC.md has the Brief of the whole and the Spec of each part built so far;
  the package access_broker/ is installed to ~/.claude-jail/access-broker (each file listed
  in FILES of installer/broker.py, which both installers use).
  The settings are ~/.claude-jail/broker/global.json and
  ~/.claude-jail/broker/projects/<project path, / as _>.json (the installer doesn't write
  them), each with the resources (each with
  its secret and its rules; a project's file may contain its own rule set for a global
  resource); no sandbox has access to them, and the broker writes what the user approves (in the
  dialog box, where the user also enters the secrets) into them. The launcher (`claude`) imports the
  installed package and runs the broker in a thread of its own (service.py), one per
  launcher, its socket /tmp/<jail name>.sock accessible only to that launcher's sandbox; box.py draws the dialog box, and panel.py
  (loaded at the launcher's start) the frames of it and of the Ctrl-E menu, whose key b opens the
  broker's menu for editing the settings. Tests:
  `python3 -m pytest` in `access-broker/`; what the launcher itself does with them (keys it intercepts
  and doesn't pass to claude, the menu, freeze, the socket in the sandbox) is checked by hand. It needs the
  MCP Python SDK 2.x and jsonschema on the host (Arch: python-mcp, python-jsonschema), and socat
  in the sandbox. The launcher needs socat in its sandboxes anyway: Claude Code's
  hooks and status line connect to the launcher's socket with it.
- Claude desktop app in `desktop/`: install-claude-desktop.sh (its part of installer/, installer/desktop.py, is also run by the home install-claude.sh)
  unpacks the official .deb pinned in `version` into ~/claude-desktop/install/<version>, with a
  `current` symlink; `--bump` pins the latest version in the signed apt index (key.asc). It also installs
  claude-desktop-launcher (installed as claude-desktop; controller: starts the jail; control window, with the app embedded under xpra,
  and terminal keys for freeze/thaw, paste in, restart, quit), claude-desktop-session (runs inside the
  jail), claude-desktop.profile, ~/.config/xpra/xpra.conf, CLAUDE.global.md and
  desktop/CLAUDE.host.md; the app has its own HOME, ~/claude-desktop/home.
- claude.ai chat instructions in `CLAUDE.chat.md`: the user pastes them into
  claude.ai (Settings → Your Claude → Instructions), not installed; Claude Code doesn't load
  them. They are the rules of CLAUDE.global.md before its "# Environment", word for word, all
  of them (chats can run commands too); "the agent" is Claude, as their opening line says. A change
  to those rules is made in this file too, without asking.
- What the skills and the agents for making and reviewing changes have to achieve: `skills/SPEC.md`,
  not installed.
- Skills, each in a directory of its name with its SKILL.md and any files of its own (its tests/
  and CLAUDE.md, for working on it, aren't installed), and agents (`<name>.md`). A host gets exactly those in its
  `hosts/<host>/skills/` and `hosts/<host>/agents/`: the ones only it gets are there, the ones
  several hosts share are in `skills/` and `agents/` in the root, and each of these hosts has a
  link to them. So a new shared one needs a link in each host's directory, which installs it;
  there is no list (see installer/claude_dir.py). A link leading out of the repository stops the
  install. The desktop app gets no skills or agents: the user uses it only to chat.
- Skills of localhost only: bambulab-printers, planka, home-assistant. Each contains the helper
  usage and details of one system; its CLAUDE.host.md contains only the limits on using it (its
  "# Printers, Planka, Home Assistant") and names the skill.
- The agents (hass-reviewer: reviews commits in the HA config clone, whose CLAUDE.md says when;
  the home-assistant skill points to that CLAUDE.md; independent-reviewer: used by the Code step
  of the structured-change skill and by the independent-review and architecture-review skills,
  which pass it the git diff command that shows the changes, the requirements and the readable
  files description; it has the changes reviewed by independent-reviewer-satellite agents, which
  it chooses, and composes their reports). Their general rules, the skill
  independent-reviewer-rules, which both preload, are composed by hand from CLAUDE.global.md
  without its final import, by meaning: copied where a rule means the same for a reviewer
  (mentions of the user included), adjusted where it means something else, left out where it
  means nothing or where the skill `layered-architecture` already covers it. E.g. an
  assumption the reviewer has to make means the requirements or the readable files lack
  information, which may show communication between layers that shouldn't happen. A change to
  such a rule in CLAUDE.global.md is made in that skill too, without asking; the user is told
  when it was adjusted or left out.
- Installed copies are in `~/local/bin`, `~/.config/firejail`, `~/.claude/CLAUDE.md`, `~/.claude/CLAUDE.host.md` and `~/.claude/skills`.
  Edit the copies here, not the installed ones (`~/.claude/CLAUDE.md` is writable from the
  sandbox, but a direct edit gets overwritten). The user installs them on the host with
  `install-claude.sh` (first offers to install the missing Arch packages, see installer/packages.py; then asks all its questions: the files updated since the last install as git log and git diff --stat under
  one question, each file changed outside the repo with its own question; then writes the files, backing up the ones it replaces, and sends SIGUSR1 to every running launcher, which restarts with its sandbox in the new version, see installer/launchers.py).
  The installer installs from a fresh clone of the last commit on `main` (whichever branch is
  checked out), so changes must be committed there before the user installs; uncommitted
  edits are not installed. It then sets the local branch `installed` (never pushed) to the
  commit it installed from (localhost only).
- Commit a small change right away, without asking. Make a large change in a git worktree;
  the user explicitly says when to fast-forward `main`. If a small change belongs to a
  previous commit that hasn't been installed or published, fix up that commit; rebasing
  other commits in the process is allowed as well.
- Notes in `notes/`: to-dos and records of earlier work. Before working on a topic, look there
  for an entry on it: it may record additional details. When the work on an entry is completed,
  remove the entry. Notes of trade-offs stay.
