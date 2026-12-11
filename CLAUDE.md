# This directory

Sources of the sandbox Claude runs in (the environment itself is described in the global
`~/.claude/CLAUDE.md`, installed from `claude-global.md` here).
This repository is the central source the global "managed centrally" rule refers to; an agent
working here is the separate agent that maintains it, so it edits these sources directly
instead of proposing changes.
- Home setup in `./`: claude-launcher (the launcher, installed as claude), claude-jail-wrapper (starts Claude Code inside the jail, installed as claude-bin), claude-freeze, hass-curl, hass-sync, curl-bambulab, planka-curl, render-template (fills in the .in templates at install, variables from template-options.ini, addresses last looked up cached in the untracked hosts-cache.ini), claude-access
  (dynamic access: fills the DYNAMIC_ALLOW chain from dynamic-hosts, empty at home), claude-share,
  jail-bin/ (utilities only the jail uses, installed to ~/.claude-code/bin, read-only in the jail and first in its PATH via claude-bin; xclip-standin, installed as xclip: serves the image the launcher saves on Ctrl-V), claude.profile.in (a template), non-local*.net (non-local-and-ha.net.in a template), claude-global.md, grafana-dashboard-rules.md (installed to ~/.claude), install-files (installs the files of all three installers), install-settings (+ automode.json: auto mode
  classifier sections, permissions.json: permission rules, settings.json: other settings, all
  installed into ~/.claude/settings.json).
- Access broker in `access-broker/`: the MCP server on the host through which the agent asks for
  access to what is outside the sandbox, and the user approves in a box the launcher draws over
  claude's screen. SPEC.md has the Brief of the whole and the Spec of each part built so far;
  the package access_broker/ is installed to ~/.claude-code/access-broker (each file listed
  in the FILES table of install-claude.sh).
  The settings are ~/.claude-code/access.json (global; access.json here is its first content,
  installed by the SEEDS table only where there is none) and
  ~/.claude-code/projects/<project path, / as _>.json, each with the resources (each with
  its secret and its rules; a project's file may hold its own rule set for a global
  resource); no sandbox sees them, and the broker writes what the user approves (in the
  dialog box, which also takes the secrets) into them. The launcher (`claude`) imports the installed package and runs the
  broker in a thread of its own (service.py), one per launcher, its socket /tmp/<jail
  name>.sock seen only by that launcher's sandbox; box.py draws the dialog box, and panel.py
  (loaded at the launcher's start) the frames of it and of the Ctrl-E menu, whose b opens the
  broker's menu for editing the settings. Tests:
  `python3 -m pytest` in `access-broker/`; what the launcher itself does with them (keys held
  back, the menu, freeze, the socket in the sandbox) is checked by hand. It needs the
  MCP Python SDK 2.x and jsonschema on the host (Arch: python-mcp, python-jsonschema), and socat
  in the sandbox. The launcher needs socat in its sandbox anyway: Claude Code's
  hooks and status line reach the launcher through its launcher socket with it.
- Claude desktop app in `desktop/`: install-claude-desktop.sh (also run by the home install-claude.sh)
  unpacks the official .deb pinned in `version` into ~/claude-desktop/install/<version>, with a
  `current` symlink; `--bump` re-pins from the signed apt index (key.asc). It also installs
  claude-desktop-launcher (installed as claude-desktop; controller: starts the jail; control window, with the app embedded under xpra,
  and terminal keys for freeze/thaw, paste in, quit), claude-desktop-session (runs inside the
  jail), claude-desktop.profile, ~/.config/xpra/xpra.conf and the app's global CLAUDE.md
  (claude-global.md up to its "# Environment", then desktop/claude-desktop-global.md); the app
  gets its own HOME, ~/claude-desktop/home.
- claude.ai chat instructions in `claude-ai-instructions.md`: the user pastes them into
  claude.ai (Settings → Your Claude → Instructions), not installed; Claude Code doesn't load
  them. They restate the parts of claude-global.md that apply to chats, in the same voice
  ("the agent" is Claude, as their opening line says); a change to such a part of claude-global.md
  goes into this file too, without asking.
- Skills in `skills/<name>/SKILL.md` (with any files of their own next to it).
  Each skill file is listed by hand in the FILES table of both install-claude.sh and in files_table of desktop/install-claude-desktop.sh (the app gets them and the independent-code-review agent in its own ~/.claude).
- Skills of the home setup only in `home-skills/<name>/SKILL.md`, listed in the FILES table of the
  home install-claude.sh: bambulab-printers, planka, home-assistant. Each holds the helper usage
  and details of one system; claude-global.md keeps only the limits on using it (its
  "# Printers, Planka, Home Assistant") and names the skill.
- Agents in `agents/<name>.md`, installed to ~/.claude/agents by the home install-claude.sh
  (hass-reviewer: reviews commits in the HA config clone, whose CLAUDE.md says when; the
  home-assistant skill points to that CLAUDE.md; independent-code-review:
  the code step of the structured-change skill, and the independent-review skill, which passes it
  the changes to review as git diff arguments and any focus questions after its verdict).
- Installed copies live in `~/local/bin`, `~/.config/firejail`, `~/.claude/CLAUDE.md` and `~/.claude/skills`.
  Edit the copies here, not the installed ones (`~/.claude/CLAUDE.md` is writable from the
  sandbox, but a direct edit gets overwritten). The user installs them on the host with
  `install-claude.sh` (shows the files updated since the last install as git log --stat under one
  question, each file changed outside the repo with its own diff and question; backs up) and restarts the session.
  The installer installs from a fresh clone of the last commit on `main` (whichever branch is
  checked out), so changes must be committed there before the user installs; uncommitted
  edits are not picked up. It then sets the local branch `installed` (never pushed) to the
  commit it installed from.
- Commit each change right away, without asking. A later change that belongs to an earlier
  commit (a fix or follow-up to it) amends that commit instead of adding a new one, as long as
  it is not on `origin` yet, nor mirrored to `public` (`public-source`), nor installed (on
  `installed`; check with `git branch -a --contains <commit>`); otherwise it is a new commit.
  An amend that would rewrite later commits needs the user's go-ahead first.
