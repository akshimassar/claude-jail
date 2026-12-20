"""Tests of the Launcher instance's state: python3 -m pytest launcher/tests (from the
repository). The time is passed in; each test starts its Sandbox at START."""
import json
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from instance_state import (AWAY_AFTER, GRACE_PERIOD, NO_INPUT_LIMIT,  # noqa: E402
                            AgentPhase, Attention, FreezeRule, LauncherInstanceState, SessionState,
                            UserPhase)

START = 1000.0
HOUR = 3600
TASKS = {"background_tasks": [{"id": "1", "type": "subagent", "status": "running"},
                              {"id": "2", "type": "shell", "status": "running"}]}
NO_TASKS = {"background_tasks": []}
SUBAGENT = {"agent_id": "a1"}


@pytest.fixture
def state():
    return LauncherInstanceState(START)


def hook(state, event, now=START, **data):
    state.hook_received({"hook_event_name": event, **data}, now)


def thinking(state, now=START):
    hook(state, "UserPromptSubmit", now)


def idle(state, now=START):
    thinking(state, now)
    hook(state, "Stop", now)


def agent_phase(state):
    """The Agent phase, and when a Hook last told of a turn."""
    run = state.original_claude_code
    return run.phase, run.last_turn_trigger_time


# --- Agent phase ---------------------------------------------------------------

def test_starts(state):
    assert state.original_claude_code.phase == AgentPhase.STARTING
    assert state.original_claude_code.last_turn_trigger_time is None
    assert state.original_claude_code.last_turn_trigger is None
    assert state.user.phase == UserPhase.WAITING
    assert state.user.last_input_time is None
    assert state.sandbox.frozen_by is None
    assert state.session_state == SessionState(attention=None, autonomous_credit=None)


@pytest.mark.parametrize("source", ["startup", "resume", "clear", "fork"])
def test_session_start_is_idle(state, source):
    hook(state, "SessionStart", START + 2, source=source)
    assert agent_phase(state) == (AgentPhase.IDLE, START + 2)
    assert state.session_state.attention is None


@pytest.mark.parametrize("event", ["UserPromptSubmit", "PreToolUse"])
def test_becomes_thinking(state, event):
    idle(state)
    hook(state, event, START + 5)
    assert agent_phase(state) == (AgentPhase.THINKING, START + 5)


@pytest.mark.parametrize("event", ["Stop", "StopFailure", "Interrupt"])
def test_end_of_turn_is_idle(state, event):
    thinking(state)
    hook(state, event, START + 5)
    assert agent_phase(state) == (AgentPhase.IDLE, START + 5)


@pytest.mark.parametrize("before", [thinking, idle])
def test_thinking_after_the_turn_while_there_are_background_tasks(state, before):
    before(state)
    state.attention_seen()
    hook(state, "Stop", START + 5, **TASKS)
    assert agent_phase(state) == (AgentPhase.THINKING, START + 5)
    assert state.session_state.attention is None
    hook(state, "SubagentStop", START + 9, **NO_TASKS, **SUBAGENT)
    assert agent_phase(state) == (AgentPhase.IDLE, START + 5)
    assert state.session_state.attention == Attention.FINISHED


def test_background_tasks_that_end_during_a_turn_do_not_end_it(state):
    hook(state, "Stop", START + 1, **TASKS)
    thinking(state, START + 2)
    hook(state, "SubagentStop", START + 3, **NO_TASKS, **SUBAGENT)
    assert state.original_claude_code.phase == AgentPhase.THINKING
    assert state.session_state.attention is None
    hook(state, "Stop", START + 4, **NO_TASKS)
    assert state.original_claude_code.phase == AgentPhase.IDLE
    assert state.session_state.attention == Attention.FINISHED


def test_manual_compaction(state):
    idle(state)
    hook(state, "PreCompact", START + 1, trigger="manual")
    assert state.original_claude_code.phase == AgentPhase.THINKING
    hook(state, "SessionStart", START + 2, source="compact")
    assert state.original_claude_code.phase == AgentPhase.THINKING
    hook(state, "PostCompact", START + 3, trigger="manual")
    assert agent_phase(state) == (AgentPhase.IDLE, START + 3)


@pytest.mark.parametrize("before", [thinking, idle])
def test_automatic_compaction_changes_nothing(state, before):
    before(state)
    phase = state.original_claude_code.phase
    for event, data in (("PreCompact", {"trigger": "auto"}),
                        ("SessionStart", {"source": "compact"}),
                        ("PostCompact", {"trigger": "auto"})):
        hook(state, event, START + 1, **data)
        assert state.original_claude_code.phase == phase


def test_hooks_of_other_agents_do_not_change_the_phase(state):
    idle(state)
    hook(state, "PreToolUse", START + 1, tool_name="Bash", **SUBAGENT)
    assert state.original_claude_code.phase == AgentPhase.IDLE
    thinking(state)
    hook(state, "Stop", START + 2, **SUBAGENT)
    assert state.original_claude_code.phase == AgentPhase.THINKING
    assert state.session_state.attention is None


@pytest.mark.parametrize("event", ["PostToolUse", "Notification", "SubagentStop", "Unknown"])
def test_other_hooks_change_nothing(state, event):
    thinking(state)
    hook(state, "PermissionRequest")
    hook(state, event, START + 1)
    assert state.original_claude_code.phase == AgentPhase.THINKING
    assert state.session_state.attention == Attention.QUESTION


def test_one_object_for_the_run(state):
    run = state.original_claude_code
    idle(state, START + 5)
    assert state.original_claude_code is run and run.start_time == START
    state.sandbox_started(START + 9)
    assert state.original_claude_code is not run


def test_trigger_and_its_time_are_of_the_last_hook_that_tells_of_a_turn(state):
    call = {"hook_event_name": "PreToolUse", "tool_name": "Bash"}
    thinking(state, START + 1)
    state.hook_received(call, START + 9)  # the turn ran already
    hook(state, "PostToolUse", START + 12)  # tells of no turn
    assert agent_phase(state) == (AgentPhase.THINKING, START + 9)
    assert state.original_claude_code.last_turn_trigger == call


# --- background tasks -----------------------------------------------------------

def background_tasks(state):
    run = state.original_claude_code
    return run.background_tasks, run.background_tasks_time


def test_background_tasks_as_last_listed(state):
    assert background_tasks(state) == ([], None)
    hook(state, "Stop", START + 1, **TASKS)
    assert background_tasks(state) == (TASKS["background_tasks"], START + 1)
    hook(state, "Stop", START + 2, **TASKS)  # the same ones
    assert background_tasks(state) == (TASKS["background_tasks"], START + 1)
    hook(state, "Stop", START + 3, **NO_TASKS)
    assert background_tasks(state) == ([], START + 3)


def test_background_tasks_listed_by_the_hook_of_another_agent(state):
    idle(state)
    hook(state, "SubagentStop", START + 1, **TASKS, **SUBAGENT)
    assert background_tasks(state) == (TASKS["background_tasks"], START + 1)
    assert agent_phase(state) == (AgentPhase.THINKING, START)


@pytest.mark.parametrize("event, data", [
    ("UserPromptSubmit", {}), ("Interrupt", {}), ("StopFailure", {}),
    ("PreCompact", {"trigger": "manual"}), ("PostCompact", {"trigger": "manual"}),
    ("Stop", {"background_tasks": None}), ("Stop", {"session_crons": [{"id": "c"}]})])
def test_background_tasks_kept_when_not_listed(state, event, data):
    hook(state, "Stop", START + 1, **TASKS)
    hook(state, event, START + 2, **data)
    assert background_tasks(state) == (TASKS["background_tasks"], START + 1)


def test_background_tasks_end_with_the_sandbox(state):
    hook(state, "Stop", **TASKS)
    state.sandbox_started(START + 5)
    assert background_tasks(state) == ([], None)


# --- User phase ----------------------------------------------------------------

def test_input_then_away(state):
    state.user_input_received(START + 5)
    assert (state.user.phase, state.user.last_input_time) == (UserPhase.INPUTTING, START + 5)
    assert state.next_phase_change() == START + 5 + AWAY_AFTER
    state.time_passed(START + 5 + AWAY_AFTER - 1)
    assert state.user.phase == UserPhase.INPUTTING
    state.time_passed(START + 5 + AWAY_AFTER)
    assert state.user.phase == UserPhase.AWAY
    assert state.next_phase_change() is None


def test_input_again_puts_away_off(state):
    state.user_input_received(START)
    state.user_input_received(START + 50)
    state.time_passed(START + AWAY_AFTER)
    assert state.user.phase == UserPhase.INPUTTING


def test_waiting_then_away_by_the_last_input(state):
    state.user_input_received(START)
    hook(state, "UserPromptSubmit", START + 30)
    assert state.user.phase == UserPhase.WAITING
    state.time_passed(START + AWAY_AFTER)
    assert state.user.phase == UserPhase.AWAY


def test_prompt_of_another_agent_does_not_change_the_user_phase(state):
    state.user_input_received(START)
    hook(state, "UserPromptSubmit", **SUBAGENT)
    assert state.user.phase == UserPhase.INPUTTING


def test_away_without_any_input(state):
    assert state.next_phase_change() == START + AWAY_AFTER
    state.time_passed(START + AWAY_AFTER)
    assert state.user.phase == UserPhase.AWAY
    assert state.user.last_input_time is None


def test_away_without_any_input_counts_from_the_start_of_the_sandbox(state):
    state.sandbox_started(START + 40)
    assert state.next_phase_change() == START + 40 + AWAY_AFTER
    hook(state, "UserPromptSubmit", START + 300)
    state.time_passed(START + 300)
    assert state.user.phase == UserPhase.AWAY


def test_input_does_not_touch_the_agent_phase_or_the_attention(state):
    idle(state)
    state.user_input_received(START + 1)
    assert state.original_claude_code.phase == AgentPhase.IDLE
    assert state.session_state.attention == Attention.FINISHED


# --- Attention -----------------------------------------------------------------

@pytest.mark.parametrize("event, attention", [
    ("Stop", Attention.FINISHED), ("StopFailure", Attention.FAILED), ("Interrupt", None)])
def test_attention_at_the_end_of_the_turn(state, event, attention):
    thinking(state)
    hook(state, event)
    assert state.session_state.attention == attention


@pytest.mark.parametrize("event, data", [
    ("PermissionRequest", {"tool_name": "Bash"}),
    ("PermissionRequest", {"tool_name": "Bash", **SUBAGENT}),
    ("PreToolUse", {"tool_name": "AskUserQuestion"})])
def test_question(state, event, data):
    thinking(state)
    hook(state, event, **data)
    assert state.session_state.attention == Attention.QUESTION
    assert state.original_claude_code.phase == AgentPhase.THINKING


def test_question_tool_of_another_agent_is_none(state):
    thinking(state)
    hook(state, "PreToolUse", tool_name="AskUserQuestion", **SUBAGENT)
    assert state.session_state.attention is None


def test_question_asked_by_the_call_that_starts_the_turn(state):
    idle(state)
    hook(state, "PreToolUse", tool_name="AskUserQuestion")
    assert state.original_claude_code.phase == AgentPhase.THINKING
    assert state.session_state.attention == Attention.QUESTION


def test_question_stays_while_thinking_goes_on(state):
    thinking(state)
    hook(state, "PermissionRequest")
    hook(state, "PreToolUse", tool_name="Read")
    hook(state, "UserPromptSubmit")
    assert state.session_state.attention == Attention.QUESTION


def test_interrupt_keeps_the_attention(state):
    thinking(state)
    hook(state, "PermissionRequest")
    hook(state, "Interrupt", reason="permission_denied")
    assert state.session_state.attention == Attention.QUESTION


def test_thinking_again_clears_the_attention(state):
    idle(state)
    hook(state, "PreToolUse", START + 3)
    assert state.session_state.attention is None


def test_failure_shows_at_once_and_stays_until_the_next_turn(state):
    hook(state, "Stop", **TASKS)
    thinking(state)
    hook(state, "StopFailure")
    assert state.original_claude_code.phase == AgentPhase.THINKING
    assert state.session_state.attention == Attention.FAILED
    hook(state, "SubagentStop", **NO_TASKS, **SUBAGENT)
    assert state.session_state.attention == Attention.FAILED


def test_turn_started_while_background_tasks_run_clears_the_attention(state):
    hook(state, "Stop", **TASKS)
    thinking(state)
    hook(state, "StopFailure")
    thinking(state)
    assert state.session_state.attention is None


@pytest.mark.parametrize("credit", [None, HOUR])
def test_finished_does_not_depend_on_the_mode(state, credit):
    state.autonomous_mode_set(credit)
    hook(state, "Stop", **TASKS)
    assert state.session_state.attention is None
    hook(state, "SubagentStop", **NO_TASKS, **SUBAGENT)
    assert state.session_state.attention == Attention.FINISHED


def test_finished_no_more_when_background_tasks_run_again(state):
    hook(state, "Stop", **NO_TASKS)
    hook(state, "SubagentStop", **TASKS, **SUBAGENT)
    assert state.original_claude_code.phase == AgentPhase.THINKING
    assert state.session_state.attention is None


def test_finished_when_the_background_tasks_end_after_an_interrupt(state):
    hook(state, "Stop", **TASKS)
    thinking(state)
    hook(state, "Interrupt")
    assert state.session_state.attention is None
    hook(state, "SubagentStop", **NO_TASKS, **SUBAGENT)
    assert state.session_state.attention == Attention.FINISHED


def test_only_the_user_ends_a_question(state):
    hook(state, "Stop", **TASKS)
    hook(state, "PermissionRequest", **SUBAGENT)
    for event, data in (("UserPromptSubmit", {}), ("Stop", TASKS), ("UserPromptSubmit", {}),
                        ("StopFailure", {}), ("SubagentStop", {**NO_TASKS, **SUBAGENT}),
                        ("Stop", NO_TASKS)):
        hook(state, event, **data)
        assert state.session_state.attention == Attention.QUESTION
    state.attention_seen()
    assert state.session_state.attention is None


def test_attention_seen(state):
    idle(state)
    state.attention_seen()
    assert state.session_state.attention is None


# --- freeze rules --------------------------------------------------------------

def test_idle_agent_is_frozen_after_the_grace_period(state):
    idle(state, START + 100)
    assert state.next_freeze() == (START + 100 + GRACE_PERIOD, FreezeRule.AGENT_IDLE)


def test_not_while_the_user_inputs(state):
    idle(state)
    state.user_input_received(START + 5)
    assert state.next_freeze() == (START + 5 + AWAY_AFTER, FreezeRule.AGENT_IDLE)
    state.time_passed(START + 5 + AWAY_AFTER)
    when, rule = state.next_freeze()
    assert when <= START + 5 + AWAY_AFTER and rule == FreezeRule.AGENT_IDLE


def test_grace_period_when_the_turn_ends_as_the_user_goes_away(state):
    state.user_input_received(START)
    thinking(state)
    state.user_input_received(START + 1)
    hook(state, "Stop", START + 55)
    assert state.next_freeze() == (START + 55 + GRACE_PERIOD, FreezeRule.AGENT_IDLE)


def test_earlier_rule_freezes(state):
    thinking(state)
    hook(state, "Stop", START + NO_INPUT_LIMIT - 5)
    assert state.next_freeze() == (START + NO_INPUT_LIMIT, FreezeRule.NO_INPUT)


def test_grace_period_counts_again_from_a_thaw(state):
    idle(state)
    state.sandbox_frozen(FreezeRule.AGENT_IDLE, START + GRACE_PERIOD)
    state.sandbox_thawed(START + HOUR)
    assert state.next_freeze() == (START + HOUR + GRACE_PERIOD, FreezeRule.AGENT_IDLE)


@pytest.mark.parametrize("prepare", [lambda state: None, thinking])
def test_no_input_limit_whatever_the_agent_does(state, prepare):
    prepare(state)
    state.user_input_received(START + 20)
    state.time_passed(START + HOUR)
    assert state.next_freeze() == (START + 20 + NO_INPUT_LIMIT, FreezeRule.NO_INPUT)


def test_no_input_limit_without_any_input(state):
    assert state.next_freeze() == (START + NO_INPUT_LIMIT, FreezeRule.NO_INPUT)


def test_next_freeze_changes_nothing(state):
    idle(state)
    def facts():
        return [asdict(part) for part in (state.original_claude_code, state.user, state.sandbox,
                                          state.session_state)]
    before = facts()
    state.next_freeze(), state.next_phase_change()
    assert facts() == before


def test_grace_period_counts_from_the_last_hook_that_tells_of_a_turn(state):
    idle(state)
    hook(state, "Stop", START + 8)  # of a turn no Hook announced
    assert state.next_freeze() == (START + 8 + GRACE_PERIOD, FreezeRule.AGENT_IDLE)
    hook(state, "PostToolUse", START + 9)  # tells of no turn
    assert state.next_freeze() == (START + 8 + GRACE_PERIOD, FreezeRule.AGENT_IDLE)


def test_frozen_and_thawed(state):
    thinking(state)
    state.sandbox_frozen(FreezeRule.NO_INPUT, START + HOUR)
    assert (state.sandbox.frozen_by, state.sandbox.state_since) == ("no input", START + HOUR)
    assert state.next_freeze() is None
    state.sandbox_thawed(START + 2 * HOUR)
    assert (state.sandbox.frozen_by, state.sandbox.state_since) == (None, START + 2 * HOUR)
    assert state.next_freeze() == (START + 2 * HOUR + NO_INPUT_LIMIT, FreezeRule.NO_INPUT)


def test_background_tasks_go_on_for_the_no_input_limit(state):
    hook(state, "Stop", START + 5, **TASKS)
    assert state.next_freeze() == (START + NO_INPUT_LIMIT, FreezeRule.NO_INPUT)


# --- Restart -------------------------------------------------------------------

def test_restart_interrupts_a_turn_and_the_grace_period_after_it(state):
    assert not state.restart_interrupts(START)  # starting
    thinking(state)
    assert state.restart_interrupts(START + HOUR)
    hook(state, "Stop", START + HOUR)
    assert state.restart_interrupts(START + HOUR + GRACE_PERIOD - 1)
    assert not state.restart_interrupts(START + HOUR + GRACE_PERIOD)


def test_restart_interrupts_background_tasks_and_the_grace_period_after_them(state):
    hook(state, "Stop", **TASKS)
    assert state.restart_interrupts(START + 600)
    hook(state, "SubagentStop", START + 600, **NO_TASKS, **SUBAGENT)
    assert state.restart_interrupts(START + 600 + GRACE_PERIOD - 1)
    assert not state.restart_interrupts(START + 600 + GRACE_PERIOD)


@pytest.mark.parametrize("prepare", [thinking, idle])
def test_restart_interrupts_nothing_while_frozen(state, prepare):
    prepare(state)
    state.sandbox_frozen("the user", START + 1)
    assert not state.restart_interrupts(START + 2)


# --- Autonomous mode -----------------------------------------------------------

def test_credit_replaces_the_no_input_limit_only(state):
    thinking(state)
    state.autonomous_mode_set(HOUR)
    assert state.next_freeze() == (START + HOUR, FreezeRule.NO_INPUT)
    hook(state, "Stop", START + 60)
    assert state.next_freeze() == (START + 60 + GRACE_PERIOD, FreezeRule.AGENT_IDLE)


def test_background_tasks_go_on_for_the_credit(state):
    state.autonomous_mode_set(HOUR)
    hook(state, "Stop", START + 5, **TASKS)
    assert state.next_freeze() == (START + HOUR, FreezeRule.NO_INPUT)
    hook(state, "PreCompact", START + 20, trigger="manual")
    hook(state, "PostCompact", START + 30, trigger="manual")
    assert state.next_freeze() == (START + HOUR, FreezeRule.NO_INPUT)


@pytest.mark.parametrize("credit", [None, HOUR])
def test_grace_period_counts_from_the_end_of_the_background_tasks(state, credit):
    state.autonomous_mode_set(credit)
    hook(state, "Stop", START + 5, **TASKS)
    hook(state, "SubagentStop", START + 600, **NO_TASKS, **SUBAGENT)
    assert state.next_freeze() == (START + 600 + GRACE_PERIOD, FreezeRule.AGENT_IDLE)
    hook(state, "SubagentStop", START + 605, **NO_TASKS, **SUBAGENT)  # changes nothing
    assert state.next_freeze() == (START + 600 + GRACE_PERIOD, FreezeRule.AGENT_IDLE)


def test_mode_turned_on_and_off_with_background_tasks(state):
    hook(state, "Stop", START, **TASKS)
    state.sandbox_frozen("the user", START + GRACE_PERIOD)
    state.user_input_received(START + 100)
    state.sandbox_thawed(START + 100)
    state.autonomous_mode_set(HOUR)
    assert state.next_freeze() == (START + 100 + HOUR, FreezeRule.NO_INPUT)
    state.autonomous_mode_set(None)
    assert state.next_freeze() == (START + 100 + NO_INPUT_LIMIT, FreezeRule.NO_INPUT)


def test_scheduled_prompts_do_not_put_the_freeze_off(state):
    state.autonomous_mode_set(HOUR)
    hook(state, "Stop", **NO_TASKS, session_crons=[{"id": "c"}])
    assert state.next_freeze() == (START + GRACE_PERIOD, FreezeRule.AGENT_IDLE)


@pytest.mark.parametrize("by", [FreezeRule.AGENT_IDLE, FreezeRule.NO_INPUT, "the user"])
def test_freeze_spends_the_time_without_input(state, by):
    state.autonomous_mode_set(HOUR)
    state.user_input_received(START + 100)
    state.sandbox_frozen(by, START + 700)
    assert state.session_state.autonomous_credit == HOUR - 600
    state.sandbox_thawed(START + 5000)
    state.sandbox_frozen(by, START + 5300)  # no input since: from the thaw
    assert state.session_state.autonomous_credit == HOUR - 900


@pytest.mark.parametrize("left, credit", [(NO_INPUT_LIMIT, NO_INPUT_LIMIT),
                                          (NO_INPUT_LIMIT - 1, None), (0, None)])
def test_mode_ends_below_the_no_input_limit(state, left, credit):
    state.autonomous_mode_set(HOUR)
    state.sandbox_frozen(FreezeRule.AGENT_IDLE, START + HOUR - left)
    assert state.session_state.autonomous_credit == credit


def test_mode_off(state):
    state.autonomous_mode_set(HOUR)
    state.autonomous_mode_set(None)
    assert state.session_state.autonomous_credit is None
    assert state.next_freeze() == (START + NO_INPUT_LIMIT, FreezeRule.NO_INPUT)


# --- Restart of Original Claude Code, Session state ------------------------------

def test_new_sandbox_keeps_the_session_state(state):
    idle(state)
    state.autonomous_mode_set(HOUR)
    state.sandbox_frozen(FreezeRule.AGENT_IDLE, START + 10)
    state.user_input_received(START + 50)
    kept = SessionState(Attention.FINISHED, HOUR - 10)
    state.sandbox_started(START + 60)
    assert state.session_state == kept
    assert agent_phase(state) == (AgentPhase.STARTING, None)
    assert state.original_claude_code.start_time == START + 60
    assert state.original_claude_code.last_turn_trigger is None
    assert (state.user.phase, state.user.last_input_time) == (UserPhase.WAITING, START + 50)
    assert state.next_phase_change() == START + 50 + AWAY_AFTER
    assert (state.sandbox.frozen_by, state.sandbox.state_since) == (None, START + 60)
    hook(state, "SessionStart", START + 62, source="resume")
    assert state.session_state == kept


def test_session_replaced_resets_the_session_state_only(state):
    idle(state)
    state.autonomous_mode_set(HOUR)
    state.session_replaced()
    assert state.session_state == SessionState()
    assert state.original_claude_code.phase == AgentPhase.IDLE


# --- Session state and its session_id ---------------------------------------------

A, B = "aaaaaaaa-0000-4000-8000-000000000001", "bbbbbbbb-0000-4000-8000-000000000002"


@pytest.fixture
def state_of_a(state):
    """In the Session A, with an Attention and in Autonomous mode"""
    hook(state, "SessionStart", source="startup", session_id=A)
    idle(state)
    state.autonomous_mode_set(HOUR)
    return state


@pytest.mark.parametrize("source", ["startup", "resume", "clear", "compact", "other"])
def test_kept_while_the_session_id_stays_the_same(state_of_a, source):
    hook(state_of_a, "SessionStart", source=source, session_id=A)
    assert state_of_a.session_state == SessionState(Attention.FINISHED, HOUR, A)


@pytest.mark.parametrize("source", ["startup", "resume", "clear", "compact", "other"])
def test_reset_by_another_session_id(state_of_a, source):
    hook(state_of_a, "SessionStart", source=source, session_id=B)
    assert state_of_a.session_state == SessionState(session_id=B)


def test_late_hook_of_the_session_before_changes_no_session(state_of_a):
    hook(state_of_a, "SessionStart", source="clear", session_id=B)
    hook(state_of_a, "SessionEnd", session_id=A)
    assert state_of_a.session_state == SessionState(session_id=B)


def test_session_start_of_another_agent_changes_no_session(state_of_a):
    hook(state_of_a, "SessionStart", source="startup", session_id=B, **SUBAGENT)
    assert state_of_a.session_state.session_id == A


def test_session_id_not_known_yet_is_taken_over(state):
    state.autonomous_mode_set(HOUR)
    hook(state, "SessionStart", source="startup", session_id=A)
    assert state.session_state == SessionState(None, HOUR, A)


def test_session_replaced_has_no_session_id_yet(state_of_a):
    state_of_a.session_replaced()
    assert state_of_a.session_state.session_id is None


@pytest.mark.parametrize("told", [{}, {"session_id": None}, {"session_id": 1},
                                  {"session_id": "not an id"}, {"session_id": "a" * 100000}])
def test_no_session_id_tells_of_no_session(state_of_a, told):
    hook(state_of_a, "SessionStart", source="startup", **told)
    assert state_of_a.session_state == SessionState(Attention.FINISHED, HOUR, A)


# --- Restart of the Launcher -------------------------------------------------------

@pytest.mark.parametrize("session", [
    SessionState(), SessionState(session_id=A), SessionState(Attention.QUESTION, 900.5, A),
    *(SessionState(attention) for attention in Attention)])
def test_session_state_handed_over_unchanged(session):
    loaded = SessionState.from_json(session.to_json())
    assert loaded == session
    assert loaded.attention is None or isinstance(loaded.attention, Attention)
    state = LauncherInstanceState(START, loaded)
    assert state.session_state == session
    assert agent_phase(state) == (AgentPhase.STARTING, None)


def test_session_state_is_json_as_in_memory():
    assert json.loads(SessionState(Attention.QUESTION, 900.5, A).to_json()) == {
        "attention": "question", "autonomous_credit": 900.5, "session_id": A}


@pytest.mark.parametrize("text", [
    "", "{", "null", "[]", "1", '"x"', '{"unknown": 1}', '{"attention": "unknown"}',
    '{"attention": []}', '{"autonomous_credit": "long"}', '{"autonomous_credit": {}}',
    '{"autonomous_credit": 1%s}' % ("0" * 400), "[" * 100000,
    '{"session_id": 1}', '{"session_id": "not an id"}'])
def test_unreadable_session_state(text):
    with pytest.raises(ValueError):
        SessionState.from_json(text)


def test_session_state_without_a_field_has_its_default():
    assert SessionState.from_json('{"attention": "failed"}') == SessionState(Attention.FAILED)
