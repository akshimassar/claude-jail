# --- Claude desktop app Firejail profile (used by the claude-desktop launcher) ---
# The launcher adds: --x11 (Xephyr), or --x11=none for xpra (the xephyr-* options must come
# before --x11, so the X11 mode is given there, not here), --whitelist for shared directories and
# TMPDIR, and HOME=the jail home below.
# Unlike claude.profile: no Home Assistant or printer access (web pages run in this jail and
# can prompt-inject the agent), and Chromium's own renderer sandbox stays on.

# App install (read-only: nothing in the jail can change the app's code) and the in-jail script
whitelist-ro ${HOME}/.claude-desktop/install
whitelist-ro ${HOME}/local/bin/claude-desktop-session
# HOME inside the jail: app data, its own ~/.claude, downloaded Claude Code, keyring
whitelist ${HOME}/.claude-desktop/home
# A host XDG_* pointing into the real home would send app data to the jail's empty, discarded home
rmenv XDG_CONFIG_HOME
rmenv XDG_DATA_HOME
rmenv XDG_CACHE_HOME
rmenv XDG_STATE_HOME
rmenv TMUX
rmenv TMUX_PANE

blacklist ${HOME}/Downloads
blacklist ${HOME}/Documents
blacklist ${HOME}/Pictures
blacklist ${HOME}/Videos

# ---------- Mounted drives ----------
blacklist /mnt
blacklist /media
blacklist /run/media
blacklist /srv

# ---------- /tmp ----------
# Private /tmp; the launcher whitelists /tmp/ai-desktop and sets TMPDIR to it. The X server is
# firejail's Xephyr (firejail exposes only its socket), or for xpra one the session script starts
# in the jail (--x11=none hides the host's /tmp/.X11-unix; it uses its abstract socket). The
# network namespace below hides the host's abstract X11 sockets.
private-tmp

# ---------- /run/user ----------
# Hide the host session D-Bus, keyring, ssh agent, pipewire etc.; the session script runs its own
# D-Bus and gnome-keyring inside the jail.
mkdir ${RUNUSER}/ai-jail
whitelist ${RUNUSER}/ai-jail
# Microphone and sound, as in claude.profile: ALSA default (99-pulseaudio-default.conf) -> pulse
# plugin -> pipewire-pulse. Pulse protocol is audio-only, unlike pipewire-0 which also exposes
# cameras.
whitelist ${RUNUSER}/pulse/native
dbus-user none
dbus-system none

# ---------- Devices ----------
# No webcam, U2F keys, input devices or GPU (software rendering). Sound is allowed, through the
# pulse socket above (nosound would also block it)
private-dev
# Sound only through the pulse socket: hide what nosound hides that the whitelists,
# private-tmp and nogroups do not (firejail 0.9.80 fs_dev_disable_sound)
blacklist /dev/snd
blacklist /dev/shm/jack*
novideo
nou2f
noinput
no3d
# As in claude.profile: no hardware enumeration (lspci, lsusb, udev db). Being tried for the app:
# Chromium reads /sys and udev for CPU, memory pressure and device information; if the app
# misbehaves, look for /sys or udev errors in /tmp/ai-desktop/app.log
blacklist /sys
blacklist /run/udev
# Syslog socket: nothing here logs via syslog; it would let the sandbox write to the journal
blacklist /dev/log

# ---------- Networking ----------
net eno1
netfilter ${HOME}/.config/firejail/non-local.net
netfilter6 ${HOME}/.config/firejail/non-local6.net

# ---------- Hostname / DNS ----------
noblacklist /usr/bin/hostname
noblacklist /etc/hostname
noblacklist /etc/hosts

# ---------- Hardening ----------
# As firejail's chromium-common-hardened: Chromium's namespace sandbox needs new user, pid and
# net namespaces (so no restrict-namespaces) and chroot (seccomp !chroot). The setuid helper
# (chrome-sandbox) cannot work under nonewprivs; install-claude-desktop.sh drops its setuid bit.
nonewprivs
nogroups
caps.drop all
protocol unix,inet,inet6,netlink
seccomp !chroot
