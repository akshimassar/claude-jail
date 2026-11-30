# Grafana dashboard rules

## Purpose first

1. A dashboard serves a purpose: it answers questions a human asks at a glance. It is not
   built from whatever metrics are available.
2. Each section answers its own question, for example:
   1. System and CPU: how loaded is the host, is it CPU bound, is it memory bound.
   2. Disks: how much space is left, how the disks age, are there critical errors.
3. If it's unclear what question a dashboard or a section should answer, ask the user before
   building it.
4. The dashboard gives an overview. Detailed debugging is likely done by an agent querying
   the metrics directly, so details don't need to be on the dashboard.

## Style

1. Use Grafana's defaults (display style, colors, line style, etc.). Override them only when
   something specific needs it, or when the user asked for it.
2. Graphs take the full width of the dashboard, one under another, so events that happen at
   the same time line up and are easy to correlate.
3. Shared crosshair and shared tooltip across all graphs (dashboard graph tooltip setting
   "Shared tooltip", `graphTooltip: 2`).
4. Tooltips show all series (tooltip mode "All", `tooltip.mode: multi`).
5. Legend as a table with min, max, mean and last (`displayMode: table`,
   `calcs: [min, max, mean, lastNotNull]`).
6. No single-number displays (stat panels). Show values as graphs.

## Choosing metrics

1. At most 3 to 4 metrics per graph. When more are available, pick the most telling ones and
   drop the rest.
2. Prefer one metric that summarizes over several detailed ones. For CPU: overall CPU usage %
   (active) and load average, not user, system, iowait, etc.
3. Balance metrics between the graphs of a section (e.g. 2 and 3) rather than one crowded
   graph and one nearly empty. E.g. CPU usage % and load average on one graph; available
   memory and reboots on another.
4. Don't show two metrics with the same meaning (e.g. used % and free % of a disk). Use the
   one that reads more clearly; for disks that is the space left. Showing the same thing both
   as % and as bytes can still be useful.
5. Values that only grow steadily (uptime) are not graphed. Show the event instead: an
   indication that the host rebooted, not a count of reboots.
6. Several instances of the same thing (disks, network interfaces): for an overview, show
   the worst value across all instances (e.g. the fullest disk), not one line per instance.
7. Leave out what rarely matters or isn't actionable: inodes (rarely run out), disk power-on
   hours.

## Two axes

1. The left Y axis holds the primary metric, the one that gives the overview; the right Y
   axis holds a secondary one.
2. Throughput and operations (disk, network): throughput on the left axis, operations per
   second on the right.
3. If an overall load % exists (e.g. disk busy %), it is the primary metric on the left axis,
   throughput moves to the right axis, and operations per second are not shown.

## Specific sections

1. CPU and memory: CPU usage % and load average; available memory; reboot indication.
2. Disk usage: space left, per the rules above.
3. SMART: 2 or 3 metrics: an indication of disk age (e.g. wear) and an indication of the disk
   failing (correctable and uncorrectable errors). Disks are looked at over a long time range.
