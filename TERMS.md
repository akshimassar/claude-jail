# Terms

The project's vocabulary (skill `ubiquitous-language`). Not covered yet: the access
broker's own terms, and what happens inside a Claude Code process (skills, subagents);
see `notes/To do - vocabulary.md`.

## Host layer

Things:
- **Host**: a computer the **Application** runs on: the home host or the work host.
  - Avoid: setup (say **Host** or **Application type**, whichever is meant)
- **Application**: what runs the **Agent** in a **Sandbox** on a **Host**, of either
  **Application type** (CLI application, desktop application).
- **Application type**: the CLI application (Claude Code, run by the **Launcher**) or the
  desktop application (the **Claude desktop app**, run by the **Desktop launcher**).
- **Installer**: `install-claude.sh` with the package `installer/`; installs this
  repository's files on a **Host**.

## Sandbox layer

Things:
- **Sandbox**: the isolated environment an **Application** runs the **Agent** in,
  implemented with Firejail: one per **Launcher instance** (`ai-<name>`, `ai-<name>-N`), or
  the **Claude desktop app**'s (`ai-desktop`); `firejail` is only the process or command.
  - Avoid: jail
- **Systemd scope**: `<sandbox name>.scope`, the systemd user scope holding `firejail` with the
  **Sandbox** (for the **Claude desktop app**, also the **xpra client**); what is frozen and
  stopped.
  - Avoid: scope (alone), unit
- **Firejail profile**: the firejail settings a **Sandbox** starts with (`claude.profile`).
- **Firewall rules**: the netfilter rules of a **Sandbox**'s network (`non-local*.net`).
- **`DYNAMIC_ALLOW` chain**: the firewall chain of the **Firewall rules** that
  `claude-access dynamic` fills with the addresses of the hosts listed in
  `dynamic-hosts`.
  - Avoid: dynamic access
- **Curl wrapper**: a host-side command that calls one service with curl and adds its
  **Secret** (`hass-curl`, `hass-grafana-curl`, `planka-curl`, `curl-bambulab`).
  - Avoid: helper
- **Secret**: what gives access to a service: a password, token, API key or access code.
  - Avoid as the general name: credential, token, access code
- **Project directory**: the directory the **Launcher** runs the **Agent** in. A process's
  current directory is its working directory, in the Linux sense. The **Claude desktop
  app** has none: it runs in a home of its own, with the directories given to the
  **Desktop launcher**.
  - Avoid: project, workdir, work directory

Actions:
- **Freeze** a **Systemd scope**: suspend all its processes, when idle or by the user.
- **Thaw** a **Systemd scope**: resume them.

## Launcher layer

### CLI application

Things:
- **Launcher**: the command `claude` (`claude-launcher`); runs the **Agent** in a **Sandbox**
  on a pty of its own and stays in between.
- **Launcher instance**: one of up to 4 **Launchers** of one **Project directory**, each
  with its own **Sandbox** and tmux pane. Tmux's own terms (pane, window, tmux session) are
  used only for tmux.
- **Launcher menu**: what Ctrl-E shows in place of the **Agent**'s screen.
  - Avoid: Ctrl-E menu
- **Access broker part of the Launcher menu**: where the access broker's settings are
  edited.
  - Avoid: broker's menu
- **Approval menu**: the part of the **Launcher menu** that comes up when the access
  broker has a request for the user.
  - Avoid: dialog box, box, approval box
- **Autonomous mode**: a **Launcher instance**'s mode in which the **Agent** works
  without the user for a given time, with longer freeze timeouts. The skill of that name
  is called the autonomous skill.
- **Attention icon**: a **Launcher instance**'s icon in the terminal title that shows the
  **Agent** waits for the user (💡 finished, ❗ API error, ❓ asks).
  - Avoid: pending-review icon

Actions:
- **Restart the Agent**: start Claude Code again, in a new **Sandbox** of the same name
  (each run of the **Agent** has its own), within the running **Launcher**; with the same
  **Session** (r in the **Launcher menu**, or Enter after it exited) or a new one
  (n).
- **Restart the Launcher**: the **Launcher** stops its **Sandbox** and runs its installed
  file again, new code included, as the same **Launcher instance** (Ctrl-R in the
  **Launcher menu**, or `SIGUSR1`).
  - Avoid: reload

A restart is always named with what it restarts.

### Desktop application

The **Claude desktop app** in its **Sandbox**, under `desktop/`.

Things:
- **Claude desktop app**: the official Electron app, run in the **Sandbox**. Always named
  in full.
  - Avoid: app, desktop app
- **Desktop launcher**: `claude-desktop` (`desktop/claude-desktop-launcher`), the process on
  the host, outside the **Systemd scope**, that starts and stops it and owns the
  **Control bar**.
  - Avoid: launcher (alone: that is the **Launcher**)
- **Control bar**: the **Desktop launcher**'s window with the state and the buttons. With
  xpra, it also holds the **Claude desktop app**'s main window under the bar.
  - Avoid: control window
- **xpra server**: runs in the **Sandbox** with its own X server (Xvfb), which the
  **Claude desktop app** draws on.
- **xpra client**: shows the **Claude desktop app**'s windows on the host's desktop; in the
  **Systemd scope**, outside the **Sandbox**.

Actions:
- **Restart the Desktop launcher**: **Stop** the **Systemd scope**, then the **Desktop
  launcher** runs itself again with the same arguments, which **Start**s a new one; the
  **Control bar** closes and reopens.
- **Start** the **Systemd scope**: the **Desktop launcher** runs `firejail` in a new
  **Systemd scope**.
- **Stop** the **Systemd scope**: **Thaw**, end the **xpra client**, then stop all its
  processes.
  - Avoid: stop the app
- **Quit**: **Stop** the **Systemd scope**, and the **Desktop launcher** exits.

## Agent layer

Claude Code seen from outside, as one program.

Things:
- **Agent**: Claude Code running in a **Sandbox**.
  - Avoid: claude (other than as the command)
- **Session**: one dialogue of the **Agent** with the user, kept in its **Transcript**; it
  can be resumed later (in the CLI application with `--continue` or `--resume`). Other sessions are qualified (tmux session,
  login session).
  - Avoid: conversation, dialog, Claude Code session, agent session
- **Transcript**: the file Claude Code keeps a **Session** in.
- **Hook**: Claude Code's mechanism that runs a command, triggered by one of the
  **Session** events (settings.json `hooks`); the **Launcher**'s hooks send the event to
  it.
- **Status line**: Claude Code's status line; its content is computed by the
  **Launcher**, to which the status line command passes Claude Code's status JSON.
