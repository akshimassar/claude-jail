# Terms

## Desktop setup

The Claude desktop app in its sandbox, under `desktop/`.

Things:
- **Claude desktop app**: the official Electron app, run in the **Sandbox**. Always named
  in full.
  - Avoid: app, desktop app
- **Desktop launcher**: `claude-desktop` (`desktop/claude-desktop-launcher`), the process on
  the host, outside the **Systemd scope**, that starts and stops it and owns the
  **Control bar**.
  - Avoid: launcher (alone: that is `claude-launcher`)
- **Control bar**: the **Desktop launcher**'s window with the state and the buttons. With
  xpra, it also holds the **Claude desktop app**'s main window under the bar.
  - Avoid: control window
- **Systemd scope**: `ai-desktop.scope`, the systemd user scope holding `firejail` with the
  **Sandbox** and, with xpra, the **xpra client**; what is frozen and stopped.
  - Avoid: scope (alone), unit
- **Sandbox**: the isolated environment the **Claude desktop app** runs in, named
  `ai-desktop`, implemented with Firejail; `firejail` is only the process or command.
  - Avoid: jail
- **xpra server**: runs in the **Sandbox** with its own X server (Xvfb), which the
  **Claude desktop app** draws on.
- **xpra client**: shows the **Claude desktop app**'s windows on the host's desktop; in the
  **Systemd scope**, outside the **Sandbox**.

Actions:
- **Start** the **Systemd scope**: the **Desktop launcher** runs `firejail` in a new
  **Systemd scope**.
- **Stop** the **Systemd scope**: **Thaw**, end the **xpra client**, then stop all its
  processes.
  - Avoid: stop the app
- **Quit**: **Stop** the **Systemd scope**, and the **Desktop launcher** exits.
- **Restart**: **Stop** the **Systemd scope**, then the **Desktop launcher** runs itself
  again with the same arguments, which **Start**s a new one; the **Control bar** closes and
  reopens.
- **Freeze** the **Systemd scope**: suspend all its processes. **Thaw**: resume them.
