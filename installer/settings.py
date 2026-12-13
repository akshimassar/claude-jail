"""Settings into the Claude user settings ($CLAUDE_SETTINGS, default ~/.claude/settings.json).
Each rules file has the settings shape; with several, later files win on the same key.
- autoMode: each section given (environment, allow, soft_deny, hard_deny, classifyAllShell, ...)
  replaces the same section; sections left out are kept.
- permissions: allow/ask/deny rules missing from the settings are added. Rules in those lists
  that no rules file gives (e.g. added by "always allow" at a prompt) are deleted, unless the
  answer to the question is k. Other permissions keys (defaultMode, ...) replace the same key.
- Any other key replaces the same key.
Keys no rules file gives are kept. Shows one diff (with those rules deleted), lists those rules,
asks once (N skips, without stopping the install), and backs up the settings before writing."""
from __future__ import annotations

import copy
import json
import os
import shutil
import tempfile
from pathlib import Path

from . import core
from .core import ask, say

LISTS = ("allow", "ask", "deny")


def settings_path():
    return os.environ.get("CLAUDE_SETTINGS", core.HOME + "/.claude/settings.json")


def dump(value):
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def load_rules(path):
    """The rules file at PATH, checked: a settings object with list-valued permissions"""
    value = json.loads(Path(path).read_text())
    ok = isinstance(value, dict) and isinstance(value.get("autoMode", {}), dict)
    perms = value.get("permissions", {}) if ok else None
    ok = ok and isinstance(perms, dict) and all(
        isinstance(perms.get(l, []), list) and all(isinstance(x, str) for x in perms.get(l, []))
        for l in LISTS)
    if not ok:
        raise RuntimeError(f"install-settings: {path} is not a settings object with list-valued permissions")
    return value


def combine(files):
    """All rules files combined into one"""
    rules = {}
    for value in files:
        for key, v in value.items():
            if key == "autoMode":
                rules["autoMode"] = {**rules.get("autoMode", {}), **v}
            elif key == "permissions":
                perms = rules.setdefault("permissions", {})
                for k, pv in v.items():
                    if k in LISTS:
                        have = perms.get(k, [])
                        perms[k] = have + [x for x in pv if x not in have]
                    else:
                        perms[k] = pv
            else:
                rules[key] = v
    return rules


def extra_rules(old, rules):
    """(list, rule) for each permission rule in OLD that no rules file gives"""
    if "permissions" not in rules:
        return []
    have = old.get("permissions") or {}
    want = rules["permissions"]
    return [(l, x) for l in LISTS for x in (have.get(l) or []) if x not in want.get(l, [])]


def merged(old, rules, delete):
    """OLD with RULES merged in; DELETE deletes the rules extra_rules() gives."""
    new = copy.deepcopy(old)
    for key, v in rules.items():
        if key == "autoMode":
            new["autoMode"] = {**(new.get("autoMode") or {}), **v}
        elif key == "permissions":
            perms = {**(new.get("permissions") or {}), **{k: pv for k, pv in v.items() if k not in LISTS}}
            for l in LISTS:
                want = v.get(l, [])
                have = perms.get(l) or []
                value = [x for x in have if not delete or x in want] + [x for x in want if x not in have]
                if value:
                    perms[l] = value
                else:
                    perms.pop(l, None)
            new["permissions"] = perms
        else:
            new[key] = v
    return new


def ask_settings(plan, rule_paths):
    """Ask about writing the rules files RULE_PATHS into the settings; add the write to PLAN."""
    path = settings_path()
    rules = combine([load_rules(p) for p in rule_paths])
    p = Path(path)
    old = json.loads(p.read_text()) if p.exists() and p.stat().st_size else {}
    extra = extra_rules(old, rules)
    new = merged(old, rules, True)
    if dump(old) == dump(new):
        say(f"unchanged  {path}")
        return
    core.show_text_diff(path, path[:-5] + ".new.json" if path.endswith(".json") else path + ".new.json",
                        dump(old), dump(new))
    if extra:
        say("Permission rules the repo does not give, deleted above:")
        for l, x in extra:
            say(f"  {l}  {x}")
        answer = ask(f"Write {path}? [y/N/k=write but keep these rules]")
    else:
        answer = ask(f"Write {path}? [y/N]")
    if answer == "k" and extra:
        new = merged(old, rules, False)
    elif answer != "y":
        say(f"skipped    {path}")
        return
    if dump(old) == dump(new):
        say(f"unchanged  {path}")
        return
    plan.add(lambda: write(path, dump(new)))


def write(path, text):
    """Back up PATH, then write TEXT there by rename, its mode kept"""
    if os.path.exists(path):
        backup = f"{path}.bak.{core.STAMP}"
        shutil.copy2(path, backup)
        say(f"backup     {backup}")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".", dir=os.path.dirname(path))
    with os.fdopen(fd, "w") as f:
        f.write(text)
    if os.path.exists(path):
        os.chmod(tmp, core.file_mode(path))
    os.replace(tmp, path)
    say(f"installed  {path}")
