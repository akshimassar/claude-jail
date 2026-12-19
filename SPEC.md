# claude-launcher

TODO: move the description from the launcher's docstring here.

## tmux state

Each launcher keeps its state in tmux options and reads the other launchers' from tmux. tmux
draws the terminal title and the status bar.

Terms, as tmux uses them:

| Term | What it is |
|---|---|
| option | A named value a client sets (`set-option`), at server, session, window or pane level. User options are named `@...`. |
| variable | A value tmux works out from its own state, e.g. `pane_id`, `pane_active`, `session_name`, `window_zoomed_flag`. It cannot be set. |
| format | A template in which `#{name}` is replaced by a variable's or an option's value. It can also hold conditions (`#{?...}`), comparisons and loops over windows and panes (`#{W:...}`, `#{P:...}`); inside a loop, the names refer to the window or pane looped over. |

Options a launcher sets:

| Option | Level | Value |
|---|---|---|
| `@claude-launcher` | its pane | its sandbox name, so its instance number |
| `@claude-launcher-pid` | its pane | its pid (Ctrl-Q stops the others through it) |
| `@claude-icon` | its pane | its icon: the access broker's, its attention icon or the autonomous mode's; unset when it has none |
| `@claude-session-name` | its pane | Claude Code's session name |
| `@claude-previous` | window | the pane a double Ctrl-E goes back to; set at each switch |
| `set-titles-string` | session | the terminal title: the format `SESSION_LABEL` + `INSTANCE_FLAGS` |
| `status-left` | session | the same format, in `[ ]` |

The pane options are cleared when the launcher ends; `@claude-icon` and
`@claude-session-name` also at its start, as a killed launcher leaves them. The session options are set at its
start, so the last launcher started sets them for all.

What a launcher reads:

| Command | What |
|---|---|
| `display-message` | its pane's variables: `window_zoomed_flag` and `pane_active` (whether it is hidden), `window_id`, `session_id` |
| `list-panes` | the window's panes with their `pane_id` and options: the instances, their names and pids |
| `show-options` | `@claude-previous` |

The title: tmux expands the `set-titles-string` format itself at each redraw and sends the
result to the terminal (tmux's `set-titles` must be on). The format is one long string with
conditions and loops; tmux formats have no functions, so its parts are repeated:

1. The session label: `session_name` with `AI-` replaced by `👾 `.
2. For each instance number in turn, a loop over the panes. On the pane whose
   `@claude-launcher` is that number's sandbox name, it puts out the instance's icon (see the
   docstring), in `[ ]` when that pane is the active one and more than one instance runs.

TODO: replace this templated title with code in the launcher that sets the title itself,
regularly.

After changing an icon option, a launcher has tmux redraw at once (`refresh-client -S`).
