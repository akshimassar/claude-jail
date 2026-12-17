---
name: home-assistant
description: Access to Home Assistant - its API (hass-curl), its Grafana add-on and metrics (hass-grafana-curl), and config changes through the git clone ~/.hass-config-git-for-ai deployed with hass-sync (packages, automations, dashboards, custom cards). Load before the first Home Assistant API or Grafana call and before reading or changing the config clone.
---

# Home Assistant

- Use Home Assistant (API or config repo) only when the user directly requested it. If it was
  not directly requested but seems needed, ask the user for direct confirmation first.
- `hass-curl /api/<path> [-G] [-d JSON] [--data-urlencode k=v] [-H header]`: curl fixed to
  `http://hass.local` (port 80). The token is in `~/.hass.curlrc.for.ai` (read-only in the
  sandbox, used via `curl -K`); never print it or send it anywhere else.
  E.g. `hass-curl /api/states`, `hass-curl /api/services/light/turn_on -d '{"entity_id":"light.x"}'`.
  If hass.local can't be reached, its address may have changed: ask the user to reinstall
  (install-claude.sh puts the current address into the sandbox's firewall rules).
- Grafana (HA add-on, data in VictoriaMetrics): `hass-grafana-curl /api/<path> [-G] [-X METHOD]
  [-d JSON] [--data-urlencode k=v] [-H header]`: curl fixed to `http://hass.local:3000` plus
  the add-on's ingress path (built in; changes only on add-on reinstall), JSON Content-Type.
  Service account token (Editor) in `~/.hass-grafana.curlrc.for.ai`; never print it or send it
  anywhere else. Metrics via the datasource proxy, e.g.
  `hass-grafana-curl /api/datasources/proxy/uid/<uid>/api/v1/query -G --data-urlencode query=up`
  (uid from `/api/datasources`). Dashboards: `/api/search`, `/api/dashboards/uid/<uid>`, save with
  POST `/api/dashboards/db`. Changing or deleting dashboards, alerts or datasources needs a direct
  request. Before designing or changing a dashboard, read `~/.claude/grafana-dashboard-rules.md`.
- Config changes are made through git, deployed by the user with `hass-sync` (host-only, not
  runnable here). `~/.hass-config-git`: bare repo, `main` = what is deployed on HA /config
  (read-only here). `~/.hass-config-git-for-ai`: my clone (origin = the bare repo); commit on
  `main`, after `git fetch origin && git rebase origin/main` (fetches the UI edits that the
  user's `hass-sync pull` committed on HA). Before each commit there, follow the clone's
  CLAUDE.md (Claude Code does not load it automatically, as sessions start in another
  directory). My commits must fast-forward `origin/main` and change only pushable paths, as
  regular files; the user deploys them with `hass-sync push` (`--yes`, `--reload`, `--restart`
  skip its questions). UI edits that `hass-sync pull` commits are in my clone only after
  `git fetch origin`; to check what is deployed, read `git -C ~/.hass-config-git log main`.
- Pushable: CLAUDE.md, configuration.yaml, root .gitignore, climate.yaml, light_double_click.yaml,
  automations/, templates/, packages/, dashboards/, www/dashboards/,
  www/custom-sidebar-config.yaml (sidebar layout, custom-sidebar plugin),
  custom_components/<domain>/ (not one that exists on HA outside git; a new one needs the user's
  own confirmation in `hass-sync push`, and HA must be restarted to load it). The UI editors
  rewrite automations/scripts/scenes.yaml, so those and blueprints/ are only read for context,
  not changed. New config is added in packages/<topic>.yaml (needs
  `homeassistant: packages: !include_dir_named packages` in configuration.yaml).
- Dashboards: YAML file in dashboards/<name>.yaml (not in packages/), registered under
  `lovelace: dashboards:` in a package; the url key needs a hyphen. A new dashboard needs a
  restart; an edit appears when the browser page is reloaded. check_config does not validate
  dashboard files. Assets are stored in www/dashboards/, referenced as
  /local/dashboards/<file>; served without login.
  Custom cards (www/dashboards/<card>.js): list them in dashboards/resources.txt, one
  /local/dashboards/<card>.js per line, no ?v= and no manual version bump; `hass-sync push`
  (or `hass-sync resources`) updates the dashboard resources to match resources.txt.
