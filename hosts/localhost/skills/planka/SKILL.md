---
name: planka
description: Access to Planka, the user's task tracker on this host, with planka-curl - reading and changing boards, lists, cards and tasks. Load before the first planka-curl call, or when the user asks for Planka or task-tracker work.
---

# Planka

- Planka (task tracker, v2) runs on this host. `planka-curl /api/<path> [-G] [-X METHOD] [-d JSON]
  [--data-urlencode k=v] [-H header]`: curl fixed to Planka's API through the socket created by
  `claude-share localhost:1337` (JSON Content-Type); if the share isn't running, it says so: ask
  the user to run that command host-side. The API key is in `~/.planka.curlrc.for.ai` (read-only
  in the sandbox, used via `curl -K`); never print it or send it anywhere else.
- Reading and changing Planka is allowed when the user asked for Planka or task work; deleting
  anything (DELETE requests) only when the user directly asked for that deletion.
