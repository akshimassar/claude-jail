"""The installer: install-claude.sh and desktop/install-claude-desktop.sh run it with
python3 -I from a fresh clone (another installer from a copy).

Each run has two phases: every question is asked first (core.Plan collects what to write),
then everything is written. Declining a file question or Ctrl-C while asking stops with
nothing written; Ctrl-C while writing leaves what was written so far."""
