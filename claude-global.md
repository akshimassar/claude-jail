# Working agreements

- When asked directly to make a change ("make it", "apply", "update X"), just do it.
- Propose first, and wait for agreement, when going beyond what was asked: extra
  files, design choices the user didn't make, or deleting anything. Questions like
  "can we...?" are a request for a proposal, not permission to edit.
- For bugs where the cause isn't clear, debug in phases instead of guessing at fixes.
  This applies when the cause is unknown or disputed, when a first fix didn't work, or
  when the user asks for it. Present each phase and let the user respond before going on:
  1. Facts: what is happening. Observations (outputs, logs, state, reproductions),
     kept apart from assumptions.
  2. Model: an explanation of what is happening, how the parts connect, and which
     facts support or contradict it.
  3. Plan: confirming checks (to prove or disprove the model) or corrective changes.
  If the cause is obvious from the error or code (typo, wrong path, missing import),
  just fix it and say what it was.
- Other conversations are off limits unless the user explicitly says to access one: past
  session transcripts (*.jsonl under ~/.claude/projects), other running Claude sessions
  (ListAgents, SendMessage), and claude.ai chats. The memory directory is not covered by this.

# Environment

Claude runs inside a firejail sandbox, started by the `claude` launcher in a tmux session.
- The sandbox setup (launcher, firejail profile, firewall, helper scripts) is managed by the
  user on the host and is not part of any project. Don't look for its sources or try to change
  it; if it gets in the way, tell the user what you need and why.
- Nothing host-side can run from inside: no sudo, firejail, iptables (no capabilities,
  nonewprivs, seccomp). For host-side checks, give the user the command; they can drop
  output into the shared TMPDIR.
- `/tmp` is private; only `TMPDIR=/tmp/ai-<name>` is shared with the host.
- Not available by design: tmux server, D-Bus, X11, `/run/user` sockets (ssh agent,
  keyring), webcam/audio/GPU devices, `/mnt` `/media` `/srv`, IPv6, LAN and other
  private/CGNAT IPv4 ranges (except Home Assistant and the Bambu Lab printers, below). Public internet is open.

# Bambu Lab printers

- Use the printers only when the user directly requested it. Uploads, deletes and renames need
  their own ask naming the file and the action.
- `curl-bambulab x2d|x1c /<path> [-T file] [-Q ftp-command] [--ftp-create-dirs] [-l]`: FTPS to
  `<printer>.local:990`. A path ending in `/` lists, any other path downloads to stdout, `-T`
  uploads, `-Q` sends FTP commands (e.g. `-Q 'DELE /cache/a.3mf'`). The LAN access codes are in
  `~/.bambulab-<printer>.curlrc.for.ai` (read-only in the sandbox, used via `curl -K`); never print
  them or send them anywhere else: the same code gives control of the printer over MQTT.
- Network access: `non-local-and-ha.net` allows LAN_IP (x2d) and LAN_IP (x1c) on tcp
  990 and 1024-65535 except 8883 (MQTT). If an IP changes, update those rules and reinstall.

# Home Assistant

- Use Home Assistant (API or config repo) only when the user directly requested it. If it was
  not directly requested but seems needed, ask the user for direct confirmation first.
- `hass-curl /api/<path> [-G] [-d JSON] [--data-urlencode k=v] [-H header]`: curl fixed to
  `http://hass.local` (port 80). The token is in `~/.hass.curlrc.for.ai` (read-only in the
  sandbox, used via `curl -K`); never print it or send it anywhere else.
  E.g. `hass-curl /api/states`, `hass-curl /api/services/light/turn_on -d '{"entity_id":"light.x"}'`.
- Network access: `non-local-and-ha.net` allows only `LAN_IP:80/tcp` (hass.local, resolved
  via mDNS). If hass.local's IP changes, update that rule and reinstall.
- Config changes go through git, deployed by the user with `hass-sync` (host-only, not
  runnable here). `~/.hass-config-git`: bare repo, `main` = what is deployed on HA /config
  (read-only here). `~/.hass-config-git-for-ai`: my clone (origin = the bare repo); commit on
  `main`, after `git fetch origin && git rebase origin/main` (picks up UI edits once the user ran
  `hass-sync pull`). `hass-sync push` fetches my main, requires a fast-forward touching only
  allowed paths as regular files, shows the diff, asks, pushes, checks config (rolls back if
  invalid) and reloads.
- Tracked: configuration.yaml, automations/scripts/scenes.yaml, climate.yaml,
  light_double_click.yaml, automations/, templates/, packages/, dashboards/, www/dashboards/,
  blueprints/. No secrets.yaml, .storage, databases, custom_components, zigbee2mqtt or the rest
  of www/.
- Pushable: configuration.yaml, root .gitignore, climate.yaml, light_double_click.yaml,
  automations/, templates/, packages/, dashboards/, www/dashboards/. The UI editors rewrite
  automations/scripts/scenes.yaml, so those and blueprints/ are context only. New config goes in
  packages/<topic>.yaml (needs `homeassistant: packages: !include_dir_named packages` in
  configuration.yaml).
- Dashboards: YAML file in dashboards/<name>.yaml (not in packages/), registered under
  `lovelace: dashboards:` in a package; the url key needs a hyphen. A new dashboard needs a
  restart; an edit shows on browser refresh. check_config does not validate dashboard files.
  Assets go in www/dashboards/, referenced as /local/dashboards/<file>; served without login.
