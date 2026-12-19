"""What a Launcher instance knows of its Agent, its user and its Sandbox, and the rules that
decide from it when to freeze the Sandbox. TERMS.md defines the capitalized terms.

It is told of events (the methods of LauncherInstanceState named after them) and changes its facts
by them. Those methods are named by what happened, in the past tense: first what it happened to,
then what (sandbox_frozen). The Hook events keep the names Original Claude Code gives them and all
come through hook_received. next_freeze reads the facts and never changes them. The Launcher passes
the events in and carries out what follows: it freezes the Sandbox and reports that back as an
event. Every time is passed in, in seconds of one clock that doesn't go back; nothing here reads a
clock.

Of the Hooks, only those of the main Agent count (a Hook of another one has an agent_id), but
for PermissionRequest (the user is asked whichever Agent needs the permission) and the list of the
background tasks (always those of the Session).

Agent phase (OriginalClaudeCode.phase):
  starting  from the start of the Sandbox
  idle      SessionStart (but after a compaction, which can be part of a turn); Stop,
            StopFailure, Interrupt; PostCompact of a manual compaction
  thinking  UserPromptSubmit; PreToolUse; PreCompact of a manual compaction

Background tasks (OriginalClaudeCode.background_tasks), independent of the Agent phase: the list
that the last Hook with one gave (Stop, SubagentStop), of any type (subagent, shell, ...).
Scheduled prompts (session_crons) aren't among them, on purpose: a Sandbox is frozen although one
is due.

User phase (User.phase), independent of the Agent phase:
  waiting    from the start of the Sandbox; UserPromptSubmit
  inputting  any input in the window, the Launcher's own keys included
  away       no input for AWAY_AFTER; before the first input ever, counted from the start of the
             Sandbox

Attention (SessionState.attention), the reason the Agent waits for the user:
  finished  Stop, also while background tasks run
  failed    StopFailure
  question  PermissionRequest of any Agent, PreToolUse of the main Agent for AskUserQuestion
  none      the user attended to it (attention_seen), or the Agent phase changed to thinking

Session state (SessionState) belongs to one Session, the one with its session_id. It is kept while
that stays the same, over a new Sandbox and over a Restart of the Launcher (to_json, from_json),
and starts anew when SessionStart tells of another session_id or the user asks for a new Session
(session_replaced). A session_id not known yet is taken from the next SessionStart.

Freeze rules (next_freeze), while the Sandbox runs:
  agent idle  the Agent phase is idle, the last Hook that told so or changed the background tasks
              came GRACE_PERIOD ago, and the User phase is not inputting; not in Autonomous mode
              while there are background tasks
  no input    no input for NO_INPUT_LIMIT, or in Autonomous mode for the credit left, whatever
              the Agent phase
Both count only the time since the start or last thaw of the Sandbox: while it was frozen, neither
the Agent nor the user could do anything in it. When both apply, the earlier one freezes.

Autonomous mode (SessionState.autonomous_credit) permits work without the user for a limited time,
whatever the work is. Without it, background tasks are frozen with the idle Agent. Each freeze, by
whatever froze the Sandbox, spends the time without input counted as for the rule no input. The
mode ends at a freeze that leaves less credit than NO_INPUT_LIMIT, so that it never shortens that
rule.

Known limits, all from what the Hooks tell:
1. A queued message can start a turn that no Hook announces. If that turn has no tool call or Stop
   within GRACE_PERIOD, the Sandbox is frozen in the middle of it; a key thaws it. Its Stop starts
   GRACE_PERIOD again, for the turn of the next queued message.
2. No Hook reports a ! command. The Agent phase stays idle, so the command, or the Agent's reply
   to it, can be frozen in the middle too.
3. UserPromptSubmit also comes when a background task finishes: a user who is typing is taken for
   waiting until the next key.
4. StopFailure and Interrupt don't list the background tasks: those started in that turn aren't
   known until the next Stop, so even in Autonomous mode they can be frozen after it.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from enum import StrEnum

# How long the Sandbox runs after the last Hook that told of an idle Agent, or changed the
# background tasks, before it may be frozen
GRACE_PERIOD = 10
# How long without input until the user is taken for away
AWAY_AFTER = 60
# How long the Sandbox runs without input, outside Autonomous mode
NO_INPUT_LIMIT = 15 * 60
# The form of a session_id
SESSION_ID_RE = re.compile(r"[0-9A-Fa-f][0-9A-Fa-f-]{0,63}")


class AgentPhase(StrEnum):
    STARTING = "starting"
    IDLE = "idle"
    THINKING = "thinking"


class UserPhase(StrEnum):
    INPUTTING = "inputting"
    WAITING = "waiting"
    AWAY = "away"


class Attention(StrEnum):
    FINISHED = "finished"
    FAILED = "failed"
    QUESTION = "question"


class FreezeRule(StrEnum):
    AGENT_IDLE = "agent idle"
    NO_INPUT = "no input"


@dataclass
class OriginalClaudeCode:
    """One run of Original Claude Code, which starts with its Sandbox."""
    start_time: float
    phase: AgentPhase = AgentPhase.STARTING
    # The input of the last Hook that told of a phase, whether or not the phase changed, and the
    # time it came; both None until the first
    last_phase_trigger: dict | None = None
    last_phase_trigger_time: float | None = None
    # As Original Claude Code last listed them, and when that list last changed (None: never)
    background_tasks: list = field(default_factory=list)
    background_tasks_time: float | None = None


@dataclass
class User:
    phase: UserPhase = UserPhase.WAITING
    last_input_time: float | None = None  # None: no input yet


@dataclass
class Sandbox:
    state_since: float            # since when it has been running, or frozen
    frozen_by: str | None = None  # a FreezeRule, or what else froze it (the menu); None: it runs

    @property
    def frozen(self) -> bool:
        return self.frozen_by is not None


@dataclass
class SessionState:
    """What is kept of a Session over a Restart; its fields are JSON values as they are."""
    attention: Attention | None = None
    autonomous_credit: float | None = None  # the seconds left; None: not in Autonomous mode
    session_id: str | None = None  # of the Session it belongs to; None: not known yet

    @property
    def autonomous(self) -> bool:
        return self.autonomous_credit is not None

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, text: str) -> SessionState:
        """The Session state that to_json gave as *text*. ValueError when it can't be read (another
        version of the Launcher may have written it)."""
        try:
            state = cls(**json.loads(text))
            if state.attention is not None:
                state.attention = Attention(state.attention)
            if state.autonomous_credit is not None:
                state.autonomous_credit = float(state.autonomous_credit)
            if state.session_id is not None and not SESSION_ID_RE.fullmatch(state.session_id):
                raise ValueError("not a session_id")
        except (TypeError, ValueError, OverflowError, RecursionError) as e:
            raise ValueError(f"not a Session state: {e}") from None
        return state


def _phase_after(hook: dict) -> AgentPhase | None:
    """The Agent phase that *hook*, the input of a Hook of the main Agent, tells of; None: it
    tells of none."""
    match hook.get("hook_event_name"):
        case "SessionStart" if hook.get("source") != "compact":
            return AgentPhase.IDLE
        case "UserPromptSubmit" | "PreToolUse":
            return AgentPhase.THINKING
        case "Stop" | "StopFailure" | "Interrupt":
            return AgentPhase.IDLE
        case "PreCompact" if hook.get("trigger") == "manual":
            return AgentPhase.THINKING
        case "PostCompact" if hook.get("trigger") == "manual":
            return AgentPhase.IDLE
    return None


class LauncherInstanceState:
    """The facts of one Launcher instance, from the start of its first Sandbox on."""

    def __init__(self, now: float, session_state: SessionState | None = None):
        """*session_state*: the one kept over a Restart of the Launcher, if any."""
        self.user = User()
        self.session_state = session_state or SessionState()
        self.sandbox_started(now)

    # --- events ---------------------------------------------------------------

    def sandbox_started(self, now: float) -> None:
        """A new Sandbox runs, with a new Original Claude Code in it. The Session state is
        kept: see session_replaced."""
        self.original_claude_code = OriginalClaudeCode(now)
        self.sandbox = Sandbox(now)
        self.user.phase = UserPhase.WAITING

    def session_replaced(self) -> None:
        """Another Session takes the place of this one: its Session state starts anew."""
        self.session_state = SessionState()

    def sandbox_frozen(self, by: str, now: float) -> None:
        """The running Sandbox was frozen, *by* a FreezeRule or something else."""
        if self.session_state.autonomous:
            left = self.session_state.autonomous_credit - (now - self._no_input_since())
            self.session_state.autonomous_credit = left if left >= NO_INPUT_LIMIT else None
        self.sandbox = Sandbox(now, frozen_by=by)

    def sandbox_thawed(self, now: float) -> None:
        self.sandbox = Sandbox(now)

    def hook_received(self, data: dict, now: float) -> None:
        """A Hook ran, with the input *data*."""
        event = data.get("hook_event_name")
        if event == "PermissionRequest":
            self.session_state.attention = Attention.QUESTION
        self._take_background_tasks(data.get("background_tasks"), now)
        if "agent_id" in data:
            return
        if event == "SessionStart":
            self._take_session_id(data.get("session_id"))
        phase = _phase_after(data)
        run = self.original_claude_code
        if phase:
            if phase == AgentPhase.THINKING and run.phase != AgentPhase.THINKING:
                self.session_state.attention = None
            run.phase, run.last_phase_trigger, run.last_phase_trigger_time = phase, data, now
        if event == "UserPromptSubmit":
            self.user.phase = UserPhase.WAITING
        elif event == "Stop":
            self.session_state.attention = Attention.FINISHED
        elif event == "StopFailure":
            self.session_state.attention = Attention.FAILED
        elif event == "PreToolUse" and data.get("tool_name") == "AskUserQuestion":
            self.session_state.attention = Attention.QUESTION

    def user_input_received(self, now: float) -> None:
        """The user typed, clicked or scrolled in the window, whatever it was meant for."""
        self.user.last_input_time = now
        self.user.phase = UserPhase.INPUTTING

    def attention_seen(self) -> None:
        """The user attended to what the Agent waits for: input reached Original Claude Code, or
        the user marked it as read (Ctrl-R)."""
        self.session_state.attention = None

    def autonomous_mode_set(self, credit: float | None) -> None:
        """The user turned Autonomous mode on, with *credit* seconds, or off (None)."""
        self.session_state.autonomous_credit = credit

    def time_passed(self, now: float) -> None:
        """It is *now*: the phase changes that time alone brings."""
        away = self.next_phase_change()
        if away is not None and now >= away:
            self.user.phase = UserPhase.AWAY

    # --- what follows from the facts ------------------------------------------

    def next_phase_change(self) -> float | None:
        """When time alone changes a phase next (time_passed is to be called then), if ever."""
        if self.user.phase == UserPhase.AWAY:
            return None
        last = self.user.last_input_time
        return (self.original_claude_code.start_time if last is None else last) + AWAY_AFTER

    def next_freeze(self) -> tuple[float, FreezeRule] | None:
        """When the Sandbox is to be frozen, which may be past, and by which rule, if nothing but
        time passes until then; None: it is frozen already."""
        if self.sandbox.frozen:
            return None
        credit = self.session_state.autonomous_credit
        due = [(self._no_input_since() + (NO_INPUT_LIMIT if credit is None else credit),
                FreezeRule.NO_INPUT)]
        run = self.original_claude_code
        permitted_work = self.session_state.autonomous and run.background_tasks
        if run.phase == AgentPhase.IDLE and not permitted_work:
            last_told = max(run.last_phase_trigger_time, run.background_tasks_time or 0)
            when = self._not_before_running(last_told) + GRACE_PERIOD
            if self.user.phase == UserPhase.INPUTTING:
                when = max(when, self.next_phase_change())
            due.append((when, FreezeRule.AGENT_IDLE))
        return min(due)

    # --- inside ---------------------------------------------------------------

    def _take_background_tasks(self, tasks, now: float) -> None:
        """Original Claude Code listed its background tasks as *tasks* (anything that isn't a list
        tells nothing)."""
        run = self.original_claude_code
        if isinstance(tasks, list) and tasks != run.background_tasks:
            run.background_tasks, run.background_tasks_time = tasks, now

    def _take_session_id(self, session_id) -> None:
        """Original Claude Code works in the Session *session_id* from now on (anything that isn't
        a session_id tells nothing)."""
        if not isinstance(session_id, str) or not SESSION_ID_RE.fullmatch(session_id):
            return
        if self.session_state.session_id not in (None, session_id):
            self.session_replaced()
        self.session_state.session_id = session_id

    def _no_input_since(self) -> float:
        """Since when the running Sandbox has been without input."""
        last = self.user.last_input_time
        return self.sandbox.state_since if last is None else self._not_before_running(last)

    def _not_before_running(self, time: float) -> float:
        """*time*, or when the running Sandbox was started or last thawed, if that is later."""
        return max(time, self.sandbox.state_since)
