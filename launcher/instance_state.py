"""What a Launcher instance knows of its Agent, its user and its Sandbox, and the rules that
decide from it when to freeze the Sandbox and whether a Restart would interrupt the Agent. TERMS.md
defines the capitalized terms.

It is told of events (the methods of LauncherInstanceState named after them) and changes its facts
by them. Those methods are named by what happened, in the past tense: first what it happened to,
then what (sandbox_frozen). The Hook events keep the names Original Claude Code gives them and all
come through hook_received. next_freeze reads the facts and never changes them. The Launcher passes
the events in and carries out what follows: it freezes the Sandbox and reports that back as an
event. Every time is passed in, in seconds of one clock that doesn't go back; nothing here reads a
clock. Nor does anything here know of the terminal, tmux, systemd or file descriptors: those are
the Launcher's.

Of the Hooks, only those of the main Agent count (a Hook of another one has an agent_id), but
for PermissionRequest (the user is asked whichever Agent needs the permission) and the list of the
background tasks (always those of the Session).

Agent phase (OriginalClaudeCode.phase), which follows from the turn and the Background tasks:
  thinking  a turn runs, or there are Background tasks
  starting  neither, and no Hook has told of a turn since the start of the Sandbox
  idle      neither, otherwise

Turn (OriginalClaudeCode.turn_runs); a manual compaction counts as one:
  runs   UserPromptSubmit; PreToolUse; PreCompact of a manual compaction
  ended  SessionStart (but after a compaction, which can be part of a turn); Stop, StopFailure,
         Interrupt; PostCompact of a manual compaction

Background tasks (OriginalClaudeCode.background_tasks): the list that the last Hook with one gave
(Stop, SubagentStop), of any type (subagent, shell, ...).
Scheduled prompts (session_crons) aren't among them, on purpose: a Sandbox is frozen although one
is due.

User phase (User.phase), independent of the Agent phase:
  waiting    from the start of the Sandbox; UserPromptSubmit
  inputting  any input in the window, the Launcher's own keys included
  away       no input for AWAY_AFTER; before the first input ever, counted from the start of the
             Sandbox

Attention (SessionState.attention), the reason the Agent waits for the user, decided in one place
(_attention_after):
  question  PermissionRequest of any Agent, PreToolUse of the main Agent for AskUserQuestion; until
            the user attends to it
  failed    StopFailure; until the user attends to it, a turn starts, or a Stop makes it finished
  finished  Stop without Background tasks; after the end of the turn, the end of the last
            Background task, unless it failed; until the user attends to it or the Agent phase is
            thinking again
  none      otherwise
The user attends to it (attention_seen) by input that reaches Original Claude Code, or by marking
it as read (Ctrl-R), which counts as such input. Assumption: a question is never settled without
the user, so nothing else ends or replaces it.

Session state (SessionState) belongs to one Session, the one with its session_id. It is kept while
that stays the same, over a new Sandbox and over a Restart of the Launcher (to_json, from_json),
and starts anew when SessionStart tells of another session_id or the user asks for a new Session
(session_replaced). A session_id not known yet is taken from the next SessionStart.

Freeze rules (next_freeze), while the Sandbox runs:
  agent idle  the Agent phase is idle, the last Hook that told of a turn or changed the Background
              tasks came GRACE_PERIOD ago, and the User phase is not inputting
  no input    no input for NO_INPUT_LIMIT, or in Autonomous mode for the credit left, whatever
              the Agent phase
Both count only the time since the start or last thaw of the Sandbox: while it was frozen, neither
the Agent nor the user could do anything in it. When both apply, the earlier one freezes.

Autonomous mode (SessionState.autonomous_credit) permits work without the user for a limited time,
whatever the work is. It changes only the time of the rule no input, not the Agent phase. Each
freeze, by whatever froze the Sandbox, spends the time without input counted as for that rule. The
mode ends at a freeze that leaves less credit than NO_INPUT_LIMIT, so that it never shortens that
rule.

A Restart interrupts the Agent (restart_interrupts) while the Agent phase is thinking and for
GRACE_PERIOD after, as a queued message or the end of a Background task can start the next turn; but
not while the Sandbox is frozen.

Known limits, all from what the Hooks tell:
1. A queued message can start a turn that no Hook announces. If that turn has no tool call or Stop
   within GRACE_PERIOD, the Sandbox is frozen in the middle of it; a key thaws it. Its Stop starts
   GRACE_PERIOD again, for the turn of the next queued message.
2. No Hook reports a ! command. The Agent phase stays idle, so the command, or the Agent's reply
   to it, can be frozen in the middle too.
3. UserPromptSubmit also comes when a background task finishes: a user who is typing is taken for
   waiting until the next key.
4. Only Stop and SubagentStop list the Background tasks. Those started in a turn that ends with
   StopFailure or Interrupt aren't known until the next list, so they can be frozen after
   GRACE_PERIOD. Those that end without a Hook keep the Agent phase thinking until then.
5. A Background task that never ends (e.g. a development server) keeps the Agent phase thinking:
   the Attention is never finished, and only the rule no input freezes the Sandbox.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from enum import StrEnum

# How long the Sandbox runs after the last Hook that told of a turn, or changed the
# Background tasks, before it may be frozen with an idle Agent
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
    # Whether a turn (or a manual compaction) runs; None: no Hook has told yet
    turn_runs: bool | None = None
    # The input of the last Hook that told of a turn, whether or not turn_runs changed, and the
    # time it came; both None until the first
    last_turn_trigger: dict | None = None
    last_turn_trigger_time: float | None = None
    # As Original Claude Code last listed them, and when that list last changed (None: never)
    background_tasks: list = field(default_factory=list)
    background_tasks_time: float | None = None

    @property
    def phase(self) -> AgentPhase:
        if self.turn_runs or self.background_tasks:
            return AgentPhase.THINKING
        return AgentPhase.STARTING if self.turn_runs is None else AgentPhase.IDLE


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


def _turn_runs_after(hook: dict) -> bool | None:
    """Whether a turn runs after *hook*, the input of a Hook of the main Agent; None: it doesn't
    tell."""
    match hook.get("hook_event_name"):
        case "SessionStart" if hook.get("source") != "compact":
            return False
        case "UserPromptSubmit" | "PreToolUse":
            return True
        case "Stop" | "StopFailure" | "Interrupt":
            return False
        case "PreCompact" if hook.get("trigger") == "manual":
            return True
        case "PostCompact" if hook.get("trigger") == "manual":
            return False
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
        """A Hook ran, with the input *data*: takes its facts, then decides the Attention."""
        run = self.original_claude_code
        turn_ran, phase_before = run.turn_runs, run.phase
        self._take_background_tasks(data.get("background_tasks"), now)
        if "agent_id" not in data:
            event = data.get("hook_event_name")
            if event == "SessionStart":
                self._take_session_id(data.get("session_id"))
            turn_runs = _turn_runs_after(data)
            if turn_runs is not None:
                run.turn_runs, run.last_turn_trigger, run.last_turn_trigger_time = \
                    turn_runs, data, now
            if event == "UserPromptSubmit":
                self.user.phase = UserPhase.WAITING
        self.session_state.attention = self._attention_after(data, turn_ran, phase_before)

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
        if run.phase == AgentPhase.IDLE:
            when = self._not_before_running(self._idle_last_told()) + GRACE_PERIOD
            if self.user.phase == UserPhase.INPUTTING:
                when = max(when, self.next_phase_change())
            due.append((when, FreezeRule.AGENT_IDLE))
        return min(due)

    def restart_interrupts(self, now: float) -> bool:
        """Whether a Restart *now* would interrupt the Agent."""
        phase = self.original_claude_code.phase
        if self.sandbox.frozen or phase == AgentPhase.STARTING:
            return False
        return phase == AgentPhase.THINKING or now < self._idle_last_told() + GRACE_PERIOD

    # --- inside ---------------------------------------------------------------

    def _idle_last_told(self) -> float:
        """While the Agent phase is idle: when a Hook last told of a turn or changed the Background
        tasks."""
        run = self.original_claude_code
        return max(run.last_turn_trigger_time, run.background_tasks_time or 0)

    def _take_background_tasks(self, tasks, now: float) -> None:
        """Original Claude Code listed its background tasks as *tasks* (anything that isn't a list
        tells nothing)."""
        run = self.original_claude_code
        if isinstance(tasks, list) and tasks != run.background_tasks:
            run.background_tasks, run.background_tasks_time = tasks, now

    def _attention_after(self, hook: dict, turn_ran: bool | None,
                         phase_before: AgentPhase) -> Attention | None:
        """The Attention after *hook*, whose facts are taken already; *turn_ran* and *phase_before*:
        turn_runs and the Agent phase before it."""
        run, attention = self.original_claude_code, self.session_state.attention
        event, main_agent = hook.get("hook_event_name"), "agent_id" not in hook
        asks = event == "PermissionRequest" or (
            main_agent and event == "PreToolUse" and hook.get("tool_name") == "AskUserQuestion")
        if asks or attention == Attention.QUESTION:
            return Attention.QUESTION
        if main_agent and event == "StopFailure":
            return Attention.FAILED
        if run.turn_runs and not turn_ran:
            return None
        if run.phase != AgentPhase.IDLE:
            # Finished no more when Background tasks run again; a new Sandbox changes nothing
            again = run.phase == AgentPhase.THINKING and attention == Attention.FINISHED
            return None if again else attention
        if main_agent and event == "Stop":
            return Attention.FINISHED
        last_task_ended = phase_before == AgentPhase.THINKING and not turn_ran
        if last_task_ended and attention != Attention.FAILED:
            return Attention.FINISHED
        return attention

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
