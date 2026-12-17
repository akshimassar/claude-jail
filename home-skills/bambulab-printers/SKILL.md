---
name: bambulab-printers
description: Access to the Bambu Lab printers (x2d, x1c) over FTPS with curl-bambulab - listing, downloading, uploading, deleting and renaming files on a printer. Load before the first curl-bambulab call or any other printer access.
---

# Bambu Lab printers

- Use the printers only when the user directly requested it. Before each upload, delete or
  rename, ask the user to confirm it separately, naming the file and the action.
- `curl-bambulab x2d|x1c /<path> [-T file] [-Q ftp-command] [--ftp-create-dirs] [-l]`: FTPS to
  `<printer>.local:990`. A path ending in `/` lists, any other path downloads to stdout, `-T`
  uploads, `-Q` sends FTP commands (e.g. `-Q 'DELE /cache/a.3mf'`). The LAN access codes are in
  `~/.bambulab-<printer>.curlrc.for.ai` (read-only in the sandbox, used via `curl -K`); never print
  them or send them anywhere else: the same code allows controlling the printer over MQTT.
- Reachable on tcp 990 and 1024-65535, except 8883 (MQTT). If a printer can't be reached,
  its address may have changed: ask the user to reinstall (install-claude.sh puts the
  current address into the sandbox's firewall rules).
