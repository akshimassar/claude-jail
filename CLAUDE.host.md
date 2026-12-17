# Host environment

TMPDIR (in RAM) is for temporary files only; anything that may be reused, or is over
about 0.5 GB, is stored under the project directory.

No SSH keys or ssh agent here, so `git push` over SSH fails. Pushing is done by the
user, host-side: commit locally and say what is ready to push (branch, remote, commit).
Don't push another way, e.g. over HTTPS with the `gh` login, unless the user asks for
it.

Not available by design: LAN and other private/CGNAT IPv4 ranges (except Home
Assistant and the Bambu Lab printers, below). The public internet is reachable.

# Printers, Planka, Home Assistant

Each has a skill with the helper's usage and the details; load it before the first use.
The limits here apply whether or not the skill is loaded.

Bambu Lab printers (`curl-bambulab`, skill `bambulab-printers`): use them only when the
user directly requested it. Before each upload, delete or rename, ask the user to confirm it
separately, naming the file and the action.

Planka (task tracker on this host; `planka-curl`, skill `planka`): reading and changing
it is allowed when the user asked for Planka or task work; deleting anything (DELETE
requests) only when the user directly asked for that deletion.

Home Assistant (API with `hass-curl`, Grafana add-on with `hass-grafana-curl`, config
clone `~/.hass-config-git-for-ai`; skill `home-assistant`): use it only when the user
directly requested it. If it was not directly requested but seems needed, ask the user
for direct confirmation first. Changing or deleting Grafana dashboards, alerts or
datasources needs a direct request.

Their access codes, keys and tokens are in `~/.*.curlrc.for.ai` (read-only in the
sandbox), which the helpers pass to curl themselves; never read or print them or send
them anywhere else.
