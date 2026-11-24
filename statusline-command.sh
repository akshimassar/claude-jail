#!/usr/bin/env bash
# Status line: [host] dir @ branch | model @ effort | ctx % [used/total] | Week <days>d %
input=$(cat)
j() { echo "$input" | jq -r "$1 // empty" 2>/dev/null; }

host=$(hostname -s 2>/dev/null)
cwd=$(j '.workspace.current_dir'); [ -z "$cwd" ] && cwd=$(j '.cwd')
dir=$(basename "${cwd:-$PWD}")
branch=""
if [ -n "$cwd" ] && [ -d "$cwd" ]; then
  branch=$(git -C "$cwd" --no-optional-locks symbolic-ref --short -q HEAD 2>/dev/null \
    || git -C "$cwd" --no-optional-locks rev-parse --short HEAD 2>/dev/null)
fi

out="[$host] $dir"
[ -n "$branch" ] && out="$out @ $branch"

model=$(j '.model.display_name')
effort=$(j '.effort.level')
[ -z "$effort" ] && effort=$(jq -r '.effortLevel // empty' "$HOME/.claude/settings.json" 2>/dev/null)
if [ -n "$model" ]; then
  seg="$model"; [ -n "$effort" ] && seg="$seg @ $effort"
  out="$out | $seg"
fi

pct=$(j '.context_window.used_percentage')
size=$(j '.context_window.context_window_size')
used=$(j '.context_window.total_input_tokens')
if [ -n "$pct" ]; then
  seg=$(printf 'ctx %.0f%%' "$pct")
  if [ -n "$size" ] && [ -n "$used" ]; then
    seg="$seg $(awk -v u="$used" -v s="$size" 'BEGIN{printf "[%.0fk/%.0fk]", u/1000, s/1000}')"
  fi
  out="$out | $seg"
fi

week=$(j '.rate_limits.seven_day.used_percentage')
reset=$(j '.rate_limits.seven_day.resets_at')
if [ -n "$week" ]; then
  seg="Week"
  if [ -n "$reset" ]; then
    # resets_at may be epoch seconds or an ISO timestamp
    [[ "$reset" =~ ^[0-9]+$ ]] || reset=$(date -d "$reset" +%s 2>/dev/null)
    [ -n "$reset" ] && seg="$seg $(awk -v r="$reset" -v n="$(date +%s)" 'BEGIN{d=(r-n)/86400; if(d<0)d=0; printf "%.1fd", d}')"
  fi
  out="$out | $seg $(printf '%.0f%%' "$week")"
fi

printf '%s' "$out"
