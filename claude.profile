# --- Claude permanent Firejail profile ---
# Base


whitelist-ro ${HOME}/local/bin/claude-bin
whitelist ${HOME}/.claude
whitelist ${HOME}/.claude.json
whitelist ${HOME}/.config/claude
whitelist ${HOME}/.local/state/claude
whitelist ${HOME}/.local/share/claude
whitelist ${HOME}/.cache/claude

# Home Assistant: curl wrapper and its token (curl config with the Authorization header)
whitelist-ro ${HOME}/local/bin/hass-curl
whitelist-ro ${HOME}/.hass.curlrc.for.ai
# Grafana (Home Assistant add-on): curl wrapper and its service account token (curl config)
whitelist-ro ${HOME}/local/bin/hass-grafana-curl
whitelist-ro ${HOME}/.hass-grafana.curlrc.for.ai
# Bambu Lab printers: curl wrapper and one curl config per printer (user bblp, LAN access code)
whitelist-ro ${HOME}/local/bin/curl-bambulab
whitelist-ro ${HOME}/.bambulab-x2d.curlrc.for.ai
whitelist-ro ${HOME}/.bambulab-x1c.curlrc.for.ai
# Home Assistant config sync (hass-sync, host-only): bare repo deployed to HA (read-only),
# and Claude's clone that the host fetches from
whitelist-ro ${HOME}/.hass-config-git
whitelist ${HOME}/.hass-config-git-for-ai

#read-only ${HOME}/.config
#read-write ${HOME}/.config/Cursor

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
# Private /tmp: hides the host tmux server, X11 and dbus-* sockets and other apps'
# temp files. The launcher whitelists /tmp/ai-<name> and sets TMPDIR to it.
private-tmp
# private-tmp keeps /tmp/.X11-unix visible; x11 none hides it plus ~/.Xauthority
# and unsets DISPLAY/XAUTHORITY (see man firejail-profile)
x11 none
# TMUX is kept: Claude needs it to detect tmux (passthrough, truecolor); the socket
# it points to is hidden by private-tmp anyway
rmenv TMUX_PANE

# ---------- /run ----------
# Any whitelist in /run puts a tmpfs on it (firejail keeps /run/firejail and /run/user/$UID):
# hides the host's sockets there (systemd-resolved, journal, ssh-unix-local, polkit, systemd
# varlink). Without the resolved socket, lookups fall through nsswitch to resolv.conf.
# /etc/resolv.conf links to the stub file below; `dns` (Hostname / DNS) mounts onto it, so it
# has to exist. resolved replacing it on the host (VPN connect, link change) drops that mount:
# the jail then sees 127.0.0.53 and DNS fails.
whitelist /run/systemd/resolve/stub-resolv.conf

# ---------- /run/user ----------
# Whitelisting one empty dir hides everything else in /run/user/$UID: session
# D-Bus, ssh agent (gcr/ssh), keyring, IDE/askpass, pipewire, at-spi sockets.
mkdir ${RUNUSER}/ai-jail
whitelist ${RUNUSER}/ai-jail
# Voice mode: ALSA default (99-pulseaudio-default.conf) -> pulse plugin -> pipewire-pulse.
# Pulse protocol is audio-only, unlike pipewire-0 which also exposes cameras.
whitelist ${RUNUSER}/pulse/native
dbus-user none
dbus-system none

# ---------- Devices ----------
# No webcam, U2F keys, input devices or GPU. Sound is allowed for voice mode
# (nosound would also block the pulse socket above)
private-dev
# Sound only through the pulse socket: hide what nosound hides that the whitelists,
# private-tmp and nogroups do not (firejail 0.9.80 fs_dev_disable_sound)
blacklist /dev/snd
blacklist /dev/shm/jack*
novideo
nou2f
noinput
no3d
# No hardware enumeration (lspci, lsusb, udev db). Nothing in the sandbox needs /sys:
# cgroup limits and CPU count have fallbacks (/proc)
blacklist /sys
blacklist /run/udev
# Syslog socket: nothing here logs via syslog; it would let the sandbox write to the journal
blacklist /dev/log

# ---------- Networking ----------
net eno1
netfilter ${HOME}/.config/firejail/non-local-and-ha.net
netfilter6 ${HOME}/.config/firejail/non-local6.net

# ---------- Hostname / DNS ----------
noblacklist /usr/bin/hostname
noblacklist /etc/hostname
noblacklist /etc/hosts
#noblacklist /etc/resolv.conf
# The home router; it also answers for hass.local and the printers
dns LAN_IP

# ---------- Hardening ----------
nonewprivs
nogroups
caps.drop all
# seccomp/restrict-namespaces do not filter socket types (only `protocol` does),
# so netlink should keep working
seccomp
restrict-namespaces
