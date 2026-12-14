# Bugs

## Desktop: keep hover on while dictating

Hover went off (`HOVER_OFF_AFTER`, 60 s without input to the app) during a dictation over a
minute long in the app's own voice input: speaking is not keyboard or pointer input, so the
controller saw none.

The app records through the host pulse socket (pipewire-pulse), where each recording is a
source output. The controller (`desktop/claude-desktop-launcher`) runs host-side and can see them.

Plan:
1. Once a second, next to the hover-off check, run `pactl list source-outputs` and look for
   one that is not corked and comes from the app. While there is one, update the last-input
   time, so hover stays on (or comes back on). The same time also drives the `--idle`
   auto-freeze, so a long dictation would not freeze the app either. Note it at
   `HOVER_OFF_AFTER` and in the usage text.
2. Match the app by its stream's properties, not any recording: pavucontrol keeps uncorked
   "Peak detect" source outputs open while it runs. Still to find out: how the app's stream is
   labelled (`application.name`, `application.process.binary`). Run the pactl command while
   voice input is on in the app.
3. An open stream is enough (the app opens the mic only for voice input); no need to check the
   audio level.

## Desktop: focus problems, and host Chromium windows not loading

While claude-desktop runs there are still focus problems. Also, new Chromium windows outside the
jail, unrelated to the app, sometimes don't render or load. Quitting claude-desktop with the
control window's quit button makes the waiting Chromium window render and load right away.

Still to find out:
1. What the focus problems are exactly (which window loses or keeps focus, when).
2. The app's state when Chromium hangs (running, frozen, hover off), and whether only quitting
   helps or thawing / hover on does too.

## Launcher: the pending-review icon stays after a restart

After Ctrl-E n (new conversation), the 💡 stayed on the instance's icon. Ctrl-E r (restart) most
likely does the same (not checked).

Likely cause (from the code, not tested): each start of claude makes a new `Run`, whose
`self.pending` and `self.icon` start as None. The tmux pane option `@claude-pending`
(`PANE_PENDING`) still holds the old icon, and `show_icon` calls `mark_pending` only when the
icon differs from `self.icon`, so setting None never unsets the option. Nothing unsets it
when a `Run` ends either.

Fix: unset the pane option when claude stops or restarts (e.g. `mark_pending(None)` in
`Run.stop`, or when a new `Run` starts).
