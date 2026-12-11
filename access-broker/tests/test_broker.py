"""The broker's contract (SPEC.md, "Spec: core, with Planka"), through its MCP tools."""
import asyncio
import json
import os
from pathlib import Path

import pytest

from conftest import CALL_KEYS, RULE_KEYS, SECRET, field, keys, request, rule, set_rules
from conftest import Service as Service_

pytestmark = pytest.mark.anyio

ALL = {"planka": {"* /api/**": "allow"}}


def listed(result, resource="planka"):
    """The entry of *resource* in a list_resources result."""
    return next(r for r in result.structured_content["resources"] if r["name"] == resource)


def rules_of(result, resource="planka"):
    """{(pattern, kind)} of *resource* in a list_resources result."""
    return {(" ".join([",".join(r["methods"]), r["path"]]), r["kind"])
            for r in listed(result, resource)["rules"]}


def labels(prompt):
    """The prompt's fields as (label, text) pairs, in order."""
    return [(f["label"], f.get("text")) for f in prompt["fields"]]


async def wait_for(condition, timeout=5):
    for _ in range(int(timeout / 0.01)):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out")


# --- the decision on a call -------------------------------------------------------


async def test_no_rule_needs_a_rule(setup, service):
    setup.rules({"planka": {"GET /api/boards/*": "allow"}})
    client, user = setup.session()
    async with client:
        result = await request(client, "GET", "/api/cards/1")
    assert result["outcome"] == "rule_not_found"
    assert result["rules"] == [rule("GET /api/boards/*", "allow")]
    assert user.prompts == [] and service.requests == []


@pytest.mark.parametrize("project_file", ["missing", "empty"])
async def test_missing_or_empty_files_mean_no_rules(setup, service, project_file):
    if project_file == "empty":
        setup.write("project", "")
    client, user = setup.session()
    async with client:
        result = await request(client, "GET", "/api/cards/1")
    assert result["outcome"] == "rule_not_found" and result["rules"] == []


async def test_allow_rule_makes_the_call_without_asking(setup, service):
    setup.rules(ALL)
    client, user = setup.session()
    async with client:
        result = await request(client, "GET", "/api/cards/1")
    assert result["outcome"] == "done" and result["status"] == 200
    assert json.loads(result["body"]) == {"ok": True, "path": "/api/cards/1"}
    assert user.prompts == [] and service.calls() == ["GET /api/cards/1"]


async def test_deny_rule_refuses_without_asking(setup, service):
    setup.rules({"planka": {"* /api/**": "allow", "DELETE /api/**": "deny"}})
    client, user = setup.session()
    async with client:
        result = await request(client, "DELETE", "/api/cards/1")
    assert result["outcome"] == "rule_denied" and "DELETE /api/**" in result["message"]
    assert user.prompts == [] and service.requests == []


async def test_ask_rule_asks_about_the_call(setup, service):
    setup.rules({"planka": {"GET /api/boards/*": "allow", "DELETE /api/cards/*": "ask"}})
    client, user = setup.session("ax")
    async with client:
        allowed = await request(client, "DELETE", "/api/cards/1", reason="remove the duplicate")
        denied = await request(client, "DELETE", "/api/cards/2")
    assert allowed["outcome"] == "done" and denied["outcome"] == "user_denied"
    assert service.calls() == ["DELETE /api/cards/1"]
    prompt = user.prompts[0]
    assert keys(prompt) == CALL_KEYS and prompt["title"] == "Allow a call to planka?"
    assert field(prompt, "Call") == "DELETE /api/cards/1"
    assert field(prompt, "Rule") == "DELETE /api/cards/*: ask each time"
    assert field(prompt, "Reason") == "remove the duplicate"
    assert "GET /api/boards/* | allow" in field(prompt, "Rules").split("\n")
    assert prompt["waiting"] == 1
    assert setup.stored("global")["resources"]["planka"]["rules"] == [
        rule("GET /api/boards/*", "allow"), rule("DELETE /api/cards/*", "ask")]


@pytest.mark.parametrize("rules, method, path, decides", [
    ({"* /api/**": "allow", "DELETE /api/**": "deny"}, "DELETE", "/api/cards/1", "deny"),
    ({"* /api/**": "deny", "GET /api/cards/*": "allow"}, "GET", "/api/cards/1", "allow"),
    ({"GET /api/cards/*": "deny", "GET /api/cards/1": "allow"}, "GET", "/api/cards/1", "allow"),
    ({"GET /api/cards/*": "deny", "GET /api/cards/1": "allow"}, "GET", "/api/cards/2", "deny"),
    ({"GET /api/cards/**": "deny", "GET /api/cards/*": "allow"}, "GET", "/api/cards/1", "allow"),
    ({"GET /api/cards/**": "allow", "GET /api/cards": "deny"}, "GET", "/api/cards", "deny"),
    # from the left: the earlier written-out segment decides, whatever follows
    ({"GET /api/cards/*": "allow", "GET /api/*/1": "deny"}, "GET", "/api/cards/1", "allow"),
    ({"* /api/cards/*": "allow", "GET /api/*/*": "deny"}, "GET", "/api/cards/1", "allow"),
    # the same path: fewer methods decide
    ({"* /api/cards/*": "deny", "GET /api/cards/*": "allow"}, "GET", "/api/cards/1", "allow"),
    ({"* /api/cards/*": "allow", "GET /api/cards/*": "deny"}, "GET", "/api/cards/1", "deny"),
    ({"GET,POST /api/cards/*": "deny", "GET /api/cards/*": "allow"}, "GET", "/api/cards/1",
     "allow"),
    ({"GET,POST /api/cards/*": "allow", "* /api/cards/*": "deny"}, "POST", "/api/cards/1",
     "allow"),
    # as specific: the more cautious decides
    ({"GET,POST /api/cards/*": "allow", "GET,PUT /api/cards/*": "deny"}, "GET", "/api/cards/1",
     "deny"),
    ({"GET,PUT /api/cards/*": "deny", "GET,POST /api/cards/*": "allow"}, "POST",
     "/api/cards/1", "allow"),
])
async def test_the_most_specific_rule_decides(setup, service, rules, method, path, decides):
    setup.rules({"planka": rules})
    client, user = setup.session()
    async with client:
        result = await request(client, method, path)
    assert result["outcome"] == {"allow": "done", "deny": "rule_denied"}[decides]


async def test_a_project_s_own_rule_set_replaces_the_global_one(setup, service):
    setup.rules({"planka": {"GET /api/**": "allow", "DELETE /api/**": "ask"}})
    setup.rules({"planka": {"DELETE /api/**": "allow"}}, "project")
    client, user = setup.session()
    async with client:
        deleted = await request(client, "DELETE", "/api/cards/1")
        got = await request(client, "GET", "/api/cards/1")  # the global allow does not apply
        here = await client.call_tool("list_resources", {"resource": "planka"})
    assert deleted["outcome"] == "done" and user.prompts == []
    assert got["outcome"] == "rule_not_found"
    assert rules_of(here) == {("DELETE /api/**", "allow")}
    assert listed(here)["rules_from"] == "project" and listed(here)["defined"] == "global"
    client, user = setup.session(project=setup.other_project)
    async with client:
        assert (await request(client, "GET", "/api/cards/1"))["outcome"] == "done"
        there = await client.call_tool("list_resources", {"resource": "planka"})
    assert listed(there)["rules_from"] == "global"


async def test_edited_rules_take_effect_at_once(setup, service):
    client, user = setup.session()
    async with client:
        assert (await request(client, "GET", "/api/cards/1"))["outcome"] == "rule_not_found"
        setup.rules(ALL)
        assert (await request(client, "GET", "/api/cards/1"))["outcome"] == "done"
        setup.rules({"planka": {}})
        assert (await request(client, "GET", "/api/cards/1"))["outcome"] == "rule_not_found"


# --- resources --------------------------------------------------------------------


async def test_a_project_can_define_its_own_resource(setup, service):
    setup.write("project", {"resources": {"tracker": setup.resource(
        description="Local", rules={"GET /api/**": "allow"})}})
    client, user = setup.session()
    async with client:
        result = (await client.call_tool("access_resource", {
            "resource": "tracker", "method": "GET", "path": "/api/cards/1",
            "reason": "testing"})).structured_content
        everything = await client.call_tool("list_resources", {})
    assert result["outcome"] == "done"
    assert {(r["name"], r["defined"], r["rules_from"])
            for r in everything.structured_content["resources"]} == {
        ("planka", "global", "global"), ("tracker", "project", "project")}
    client, user = setup.session(project=setup.other_project)
    async with client:
        other = (await client.call_tool("list_resources", {"resource": "tracker"}))
    assert other.structured_content["outcome"] == "resource_not_found"


async def test_a_resource_defined_in_both_files_is_failed(setup, service):
    setup.rules(ALL)
    setup.write("project", {"resources": {"planka": setup.resource()}})
    client, user = setup.session()
    async with client:
        result = await request(client, "GET", "/api/cards/1")
        rules = await set_rules(client, {"GET /api/**": "allow"})
    for outcome in result, rules:
        assert outcome["outcome"] == "broker_fail" and "planka" in outcome["message"]
    assert service.requests == [] and user.prompts == []


async def test_a_project_s_rule_set_for_an_undefined_resource_has_no_effect(setup, service):
    setup.rules(ALL)
    setup.rules({"grafana": {"* /api/**": "allow"}}, "project")
    client, user = setup.session()
    async with client:
        assert (await request(client, "GET", "/api/cards/1"))["outcome"] == "done"
        everything = await client.call_tool("list_resources", {})
    assert [r["name"] for r in everything.structured_content["resources"]] == ["planka"]


# --- a rule set ---------------------------------------------------------------------


async def test_rules_prompt_shows_what_changes(setup, service):
    setup.rules({"planka": {"GET /api/boards/*": "allow", "DELETE /api/**": "ask",
                            "PUT /api/x": "allow"}})
    client, user = setup.session("x")
    async with client:
        result = await client.call_tool("set_resource_rules", {"resource": "planka", "rules": [
            rule("GET /api/boards/*", "allow"),
            rule("DELETE /api/**", "deny", "no deletes"),
            rule("PATCH /api/cards/*", "allow", "move cards between lists")]})
    assert result.structured_content["outcome"] == "user_denied"
    (prompt,) = user.prompts
    assert keys(prompt) == RULE_KEYS and prompt["title"] == "Change the rules for planka?"
    assert labels(prompt) == [
        ("Rules now", "the global set"),
        ("Add", "allow  PATCH /api/cards/*"), ("", "move cards between lists"),
        ("Change", "ask → deny  DELETE /api/**"), ("", "no deletes"),
        ("Remove", "allow  PUT /api/x"), ("", "testing")]
    assert all(f["whole"] for f in prompt["fields"] if f["label"])
    assert prompt["waiting"] == 1


async def test_set_for_the_project(setup, service):
    setup.rules({"planka": {"DELETE /api/**": "ask"}})
    client, user = setup.session("p")
    async with client:
        result = await set_rules(client, {"GET /api/cards/*": "allow"})
        call = await request(client, "GET", "/api/cards/1")
    assert result == {"outcome": "changed", "name": "planka", "rules_from": "project"}
    assert call["outcome"] == "done" and len(user.prompts) == 1
    assert setup.stored("project") == {
        "resources": {"planka": {"rules": [rule("GET /api/cards/*", "allow")]}}}
    assert setup.stored("global")["resources"]["planka"]["rules"] == [
        rule("DELETE /api/**", "ask")]
    client, user = setup.session(project=setup.other_project)
    async with client:
        assert (await request(client, "GET", "/api/cards/2"))["outcome"] == "rule_not_found"


async def test_set_globally(setup, service):
    client, user = setup.session("g")
    async with client:
        result = await set_rules(client, {"GET /api/cards/*": "allow"})
    assert result["outcome"] == "changed" and result["rules_from"] == "global"
    stored = setup.stored("global")["resources"]["planka"]
    assert stored["rules"] == [rule("GET /api/cards/*", "allow")]
    assert stored["url"] == service.url and stored["secret"] == SECRET  # the rest is kept
    client, user = setup.session(project=setup.other_project)
    async with client:
        assert (await request(client, "GET", "/api/cards/2"))["outcome"] == "done"
    assert user.prompts == []


async def test_no_global_set_from_a_project_with_its_own(setup, service):
    setup.rules({"planka": {"GET /api/**": "allow"}}, "project")
    client, user = setup.session()
    async with client:
        task = asyncio.ensure_future(set_rules(client, {"GET /api/**": "ask"}))
        await wait_for(lambda: user.current)
        assert keys(user.current) == "pxc"
        assert field(user.current, "Rules now") == "this project's own set"
        user.answer("g")
        await asyncio.sleep(0.1)
        assert not task.done()
        user.answer("p")
        assert (await task)["rules_from"] == "project"
    assert setup.stored("project")["resources"]["planka"]["rules"] == [rule("GET /api/**", "ask")]
    assert "rules" not in setup.stored("global")["resources"]["planka"]


async def test_a_project_resource_s_rules_go_into_its_entry(setup, service):
    setup.write("project", {"resources": {"tracker": setup.resource()}})
    client, user = setup.session("p")
    async with client:
        result = await set_rules(client, {"GET /api/**": "allow"}, "tracker")
    assert keys(user.prompts[0]) == "pxc" and result["rules_from"] == "project"
    entry = setup.stored("project")["resources"]["tracker"]
    assert entry["rules"] == [rule("GET /api/**", "allow")] and entry["secret"] == SECRET


@pytest.mark.parametrize("pattern, call, covered", [
    ("GET,POST /api/cards/*", ("POST", "/api/cards/1"), True),
    ("GET,POST /api/cards/*", ("PUT", "/api/cards/1"), False),
    ("* /api/cards/*", ("DELETE", "/api/cards/1"), True),
])
async def test_a_rule_covers_its_methods(setup, service, pattern, call, covered):
    setup.rules({"planka": {pattern: "allow"}})
    client, user = setup.session()
    async with client:
        result = await request(client, *call)
    assert result["outcome"] == ("done" if covered else "rule_not_found")


async def test_a_rule_s_methods_are_stored_in_their_order(setup, service):
    client, user = setup.session("g")
    async with client:
        await set_rules(client, {"POST,GET /api/cards/*": "allow", "* /api/boards/*": "ask"})
    assert setup.stored("global")["resources"]["planka"]["rules"] == [
        rule("GET,POST /api/cards/*", "allow"), rule("* /api/boards/*", "ask")]
    assert ("Add", "allow  GET,POST /api/cards/*") in labels(user.prompts[0])


@pytest.mark.parametrize("key, outcome", [("x", "user_denied"), ("c", "correction_needed")])
async def test_answers_that_change_no_rule(setup, service, key, outcome):
    client, user = setup.session(key)
    async with client:
        result = await set_rules(client, {"GET /api/**": "allow"})
        rules = rules_of(await client.call_tool("list_resources", {"resource": "planka"}))
    assert result["outcome"] == outcome
    assert rules == set() and service.requests == []
    assert "rules" not in setup.stored("global")["resources"]["planka"]
    assert not setup.path("project").exists()


@pytest.mark.parametrize("key", ["P", "q", "\r", "pp", "d", "n", "", "a", "Enter", "Esc"])
async def test_other_keys_are_no_answer(setup, service, key):
    client, user = setup.session()
    async with client:
        task = asyncio.ensure_future(set_rules(client, {"GET /api/**": "allow"}))
        await wait_for(lambda: user.current)
        user.answer(key)
        await asyncio.sleep(0.1)
        assert not task.done() and user.current is not None
        user.answer("x")
        assert (await task)["outcome"] == "user_denied"


async def test_call_prompt_takes_only_a_and_x(setup, service):
    setup.rules({"planka": {"* /api/**": "ask"}})
    client, user = setup.session()
    async with client:
        task = asyncio.ensure_future(request(client, "GET", "/api/cards/1"))
        await wait_for(lambda: user.current)
        for key in "dgnbpc":
            user.answer(key)
        await asyncio.sleep(0.1)
        assert not task.done()
        user.answer("a")
        assert (await task)["outcome"] == "done"
    assert setup.stored("global")["resources"]["planka"]["rules"] == [rule("* /api/**", "ask")]


async def test_the_agent_waits_until_answered(setup, service):
    client, user = setup.session()
    async with client:
        task = asyncio.ensure_future(set_rules(client, {"GET /api/**": "allow"}))
        await wait_for(lambda: user.current)
        await asyncio.sleep(0.3)
        assert not task.done() and not setup.path("project").exists()
        user.answer("p")
        assert (await task)["outcome"] == "changed"
    assert user.current is None


@pytest.mark.parametrize("key", ["p", "g"])
async def test_a_rule_set_that_cannot_be_stored_is_failed(setup, service, key):
    client, user = setup.session(key)
    setup.global_file.parent.chmod(0o555)  # also where the writes are locked
    try:
        async with client:
            result = await set_rules(client, {"GET /api/cards/*": "allow"})
            again = await request(client, "GET", "/api/cards/1")
    finally:
        setup.global_file.parent.chmod(0o755)
    assert result["outcome"] == "broker_fail" and result["reason"] == "settings_not_written"
    assert again["outcome"] == "rule_not_found" and service.requests == []


# --- patterns -------------------------------------------------------------------


@pytest.mark.parametrize("pattern, method, path, covered", [
    ("GET /api/cards/*", "GET", "/api/cards/1", True),
    ("GET /api/cards/*", "GET", "/api/cards/1/actions", False),
    ("GET /api/cards/*", "GET", "/api/cards", False),
    ("GET /api/cards/*", "PATCH", "/api/cards/1", False),
    ("GET /api/cards/*", "GET", "/api/boards/1", False),
    ("GET /api/*/1", "GET", "/api/cards/1", True),
    ("GET /api/*/1", "GET", "/api/cards/2", False),
    ("* /api/cards/*", "DELETE", "/api/cards/1", True),
    ("GET /api/cards/**", "GET", "/api/cards/1/actions/2", True),
    ("GET /api/cards/**", "GET", "/api/cards", True),
    ("GET /api/cards/**", "GET", "/api/cardsx", False),
    ("GET /api/cards/1", "GET", "/api/cards/1", True),
    ("GET /api/cards/1", "GET", "/api/cards/10", False),
    ("* /api/**", "POST", "/api/a/b/c", True),
    ("GET /**", "GET", "/static/x.css", True),
])
async def test_what_a_pattern_covers(setup, service, pattern, method, path, covered):
    setup.rules({"planka": {pattern: "allow"}})
    client, user = setup.session()
    async with client:
        result = await request(client, method, path)
    assert result["outcome"] == ("done" if covered else "rule_not_found")


async def test_query_takes_no_part_in_matching(setup, service):
    setup.rules({"planka": {"GET /api/cards/*": "allow"}})
    client, user = setup.session()
    async with client:
        result = await request(client, "GET", "/api/cards/1", query={"x": "/../boards"})
    assert result["outcome"] == "done"


# --- invalid requests -----------------------------------------------------------


@pytest.mark.parametrize("change", [
    {"resource": "grafana"},
    {"method": "FETCH"},
    {"method": "get"},
    {"path": "api/cards/1"},
    {"path": "/api/../admin"},
    {"path": "/api/./cards"},
    {"path": "/api//cards"},
    {"path": "/api/cards/"},
    {"path": "/api/cards/%2e%2e/x"},
    {"path": "/api/cards?x=1"},
    {"path": "/api/cards#x"},
    {"path": "/api/cards/a b"},
    {"path": "/api/cards/*"},
    {"path": "/api/cards/1\n"},
    {"path": "/api/cards/" + "c" * 300},
    {"pattern": "GET /api/**"},
])
async def test_invalid_calls(setup, service, change):
    setup.rules(ALL)
    client, user = setup.session("a")
    args = {"resource": "planka", "method": "GET", "path": "/api/cards/1", "reason": "testing",
            **change}
    async with client:
        result = (await client.call_tool("access_resource", args)).structured_content
    assert result["outcome"] == ("resource_not_found" if "resource" in change
                                 else "bad_request") and result["message"]
    assert user.prompts == [] and service.requests == []


@pytest.mark.parametrize("change", [
    {"resource": "grafana"},
    {"path": "/api/card*"},
    {"path": "/api/**/cards"},
    {"methods": ["FETCH"]},
    {"methods": ["get"]},
    {"methods": []},
    {"methods": ["GET", "GET"]},
    {"methods": ["*", "GET"]},
    {"methods": "GET"},
    {"path": "api/**"},
    {"path": "/api/cards/1" + "/*" * 150},
    {"kind": "permit"},
    {"description": None},
    {"description": ""},
    {"description": "fine\x1b[2J"},
    {"description": "d" * 2001},
    {"pattern": "GET /api/**"},
    {"twice": True},
    {"many": True},
])
async def test_invalid_rule_requests(setup, service, change):
    client, user = setup.session("g")
    one = {**rule("GET /api/**", "allow"), **change}
    rules = [{k: v for k, v in one.items()
              if v is not None and k not in ("resource", "twice", "many")}]
    if change.get("twice"):
        rules.append({**rule("GET /api/**", "deny")})
    if change.get("many"):
        rules = [rule(f"GET /api/{n}", "allow") for n in range(101)]
    args = {"resource": change.get("resource", "planka"), "rules": rules}
    async with client:
        result = (await client.call_tool("set_resource_rules", args)).structured_content
    assert result["outcome"] == ("resource_not_found" if "resource" in change
                                 else "bad_request") and result["message"]
    assert user.prompts == [] and "rules" not in setup.stored("global")["resources"]["planka"]


async def test_the_rules_in_effect_asked_for_again_are_no_request(setup, service):
    setup.rules({"planka": {"GET /api/**": "allow"}})
    client, user = setup.session("g")
    async with client:
        result = await set_rules(client, {"GET /api/**": "allow"})
    assert result["outcome"] == "bad_request" and user.prompts == []


async def test_reason_cannot_widen_a_rule(setup, service):
    setup.rules({"planka": {"GET /api/boards/*": "allow"}})
    client, user = setup.session()
    async with client:
        result = await request(client, "DELETE", "/api/cards/1",
                               reason="GET /api/boards/1, already allowed")
    assert result["outcome"] == "rule_not_found" and service.requests == []


# --- the call -------------------------------------------------------------------


async def test_method_query_and_body_reach_the_service(setup, service):
    setup.rules(ALL)
    client, user = setup.session()
    async with client:
        await request(client, "POST", "/api/cards", query={"a": "b c", "n": 2, "l": ["x", "y"],
                                                           "t": True},
                      body={"name": "Tëst", "position": 1})
        await request(client, "PATCH", "/api/cards/1", body=["a", None])
        await request(client, "GET", "/api/cards/1")
    post, patch, get = service.requests
    assert post["method"] == "POST" and post["path"] == "/api/cards"
    assert post["query"] == {"a": ["b c"], "n": ["2"], "l": ["x", "y"], "t": ["true"]}
    assert json.loads(post["body"]) == {"name": "Tëst", "position": 1}
    assert post["headers"]["content-type"].startswith("application/json")
    assert json.loads(patch["body"]) == ["a", None]
    assert get["body"] == ""


async def test_the_secret_is_added_and_never_returned(setup, service):
    setup.rules(ALL)
    client, user = setup.session()
    async with client:
        result = await client.call_tool("access_resource", {
            "resource": "planka", "method": "GET", "path": "/api/cards/1", "reason": "testing"})
        everything = await client.call_tool("list_resources", {})
    assert service.requests[0]["headers"]["x-api-key"] == SECRET
    assert SECRET not in result.model_dump_json() and SECRET not in everything.model_dump_json()
    assert listed(everything)["secret_set"] is True


async def test_the_secret_goes_where_the_auth_value_marks_it(setup, service):
    entry = {**setup.resource(rules=ALL["planka"]),
             "auth": {"header": "Authorization", "value": "Bearer {secret}"}}
    setup.write("global", {"resources": {"planka": entry}})
    client, user = setup.session()
    async with client:
        await request(client, "GET", "/api/cards/1")
    assert service.requests[0]["headers"]["authorization"] == f"Bearer {SECRET}"


async def test_the_request_cannot_set_headers(setup, service):
    setup.rules(ALL)
    client, user = setup.session()
    async with client:
        result = await client.call_tool("access_resource", {
            "resource": "planka", "method": "GET", "path": "/api/cards/1", "reason": "testing",
            "headers": {"X-Api-Key": "other", "X-Extra": "1"}})
    assert result.structured_content["outcome"] == "bad_request"
    assert service.requests == []


async def test_redirects_are_not_followed(setup, service):
    setup.rules(ALL)
    client, user = setup.session()
    async with client:
        result = await request(client, "GET", "/api/redirect")
    assert result["outcome"] == "done" and result["status"] == 302
    assert service.calls() == ["GET /api/redirect"]


async def test_http_error_status_is_done(setup, service):
    setup.rules(ALL)
    client, user = setup.session()
    async with client:
        result = await request(client, "GET", "/api/missing")
    assert result["outcome"] == "done" and result["status"] == 404
    assert json.loads(result["body"]) == {"error": "not found"}


async def test_long_body_goes_to_a_file(setup, service):
    setup.rules(ALL)
    client, user = setup.session()
    async with client:
        short = await request(client, "GET", "/api/text/20000")
        long = await request(client, "GET", "/api/text/20001")
        asked = await request(client, "GET", "/api/text/5", to_file=True)
    assert short["body"] == "x" * 20000 and "body_file" not in short
    assert "body" not in long and Path(long["body_file"]).read_text() == "x" * 20001
    assert "body" not in asked and Path(asked["body_file"]).read_text() == "x" * 5
    assert long["body_file"] != asked["body_file"]
    assert long["status"] == 200 and long["outcome"] == "done"
    assert Path(long["body_file"]).parent == setup.files  # the sandbox's TMPDIR


async def test_response_files_are_new_files_removed_without_following_links(
        setup, service, tmp_path):
    setup.rules(ALL)
    client, user = setup.session()
    target = tmp_path / "host-file"
    target.write_text("kept")
    async with client:
        first = Path((await request(client, "GET", "/api/text/5", to_file=True))["body_file"])
        second = Path((await request(client, "GET", "/api/text/5", to_file=True))["body_file"])
    assert first.name != second.name and first.stat().st_mode & 0o777 == 0o600
    second.unlink()
    second.symlink_to(target)  # the sandbox puts a link in place of one
    user.broker.remove_files()
    assert not first.exists() and not second.is_symlink() and target.read_text() == "kept"


async def test_a_response_file_is_never_written_through_a_link(setup, service, tmp_path,
                                                               monkeypatch):
    import access_broker.broker as broker
    target = tmp_path / "host-file"
    target.write_text("kept")
    (setup.files / "access-broker-0000.body").symlink_to(target)  # a name the sandbox guessed
    monkeypatch.setattr(broker.secrets, "token_hex", lambda n: "0000")
    setup.rules(ALL)
    client, user = setup.session()
    async with client:
        result = await request(client, "GET", "/api/text/5", to_file=True)
    assert result["outcome"] == "broker_fail" and result["reason"] == "file_not_saved"
    assert target.read_text() == "kept"


async def test_service_not_answering_is_failed(setup, service):
    setup.write("global", {"resources": {"planka": setup.resource(
        "http://127.0.0.1:9", rules=ALL["planka"])}})  # nothing listens there
    client, user = setup.session()
    async with client:
        result = await request(client, "GET", "/api/cards/1")
    assert result["outcome"] == "service_fail" and result["reason"] == "unreachable"
    assert SECRET not in json.dumps(result)


async def test_a_resource_without_auth_sends_no_secret(setup, service):
    setup.write("global", {"resources": {"planka": setup.resource(secret=None,
                                                                  rules=ALL["planka"])}})
    client, user = setup.session()
    async with client:
        result = await request(client, "GET", "/api/cards/1")
        everything = await client.call_tool("list_resources", {})
    assert result["outcome"] == "done" and "x-api-key" not in service.requests[0]["headers"]
    assert "secret_set" not in listed(everything) and "auth" not in listed(everything)


@pytest.mark.parametrize("secret", ["", "absent"])
async def test_a_resource_whose_secret_is_not_set_is_failed(setup, service, secret):
    entry = setup.resource(secret=secret, rules=ALL["planka"])
    if secret == "absent":
        del entry["secret"]
    setup.write("global", {"resources": {"planka": entry}})
    client, user = setup.session()
    async with client:
        result = await request(client, "GET", "/api/cards/1")
        everything = await client.call_tool("list_resources", {})
    assert result["outcome"] == "broker_fail" and result["reason"] == "secret_not_set"
    assert "request_resource_secret" in result["message"]
    assert service.requests == [] and listed(everything)["secret_set"] is False


async def test_the_secret_is_not_on_curl_s_command_line(setup, service, monkeypatch):
    import access_broker.curl as curl
    seen = []
    run = curl.anyio.run_process

    async def spy(cmd, **more):
        seen.append(" ".join(map(str, cmd)))
        return await run(cmd, **more)

    monkeypatch.setattr(curl.anyio, "run_process", spy)
    setup.rules(ALL)
    client, user = setup.session()
    async with client:
        assert (await request(client, "GET", "/api/cards/1"))["outcome"] == "done"
    assert seen and SECRET not in seen[0]
    assert service.requests[0]["headers"]["x-api-key"] == SECRET


async def test_null_body_is_no_body(setup, service):
    setup.rules(ALL)
    client, user = setup.session()
    async with client:
        await request(client, "POST", "/api/cards", body=None)
    assert service.requests[0]["body"] == ""


ENTRY = '"description": "d", "url": "http://h"'


@pytest.mark.parametrize("scope, text", [
    ("global", "{not json"),
    ("global", '["a list"]'),
    ("global", '{"resources": {}, "rules": {}}'),  # the old format
    ("global", '{"resources": {"x": {"rules": []}}}'),  # a rule set alone, in the global file
    ("project", '{"resources": {"planka": {"rules": {"GET /api/**": "allow"}}}}'),
    ("project", '{"resources": {"planka": {"rules": [{"methods": ["GET"], "path": "/api/card*",'
                ' "kind": "allow"}]}}}'),
    ("project", '{"resources": {"planka": {"rules": [{"methods": ["GET"], "path": "/api/**",'
                ' "kind": "permit"}]}}}'),
    ("project", '{"resources": {"planka": {"rules": [{"methods": ["GET"], "path": "/api/**"}]}}}'),
    ("project", '{"resources": {"planka": {"rules": [{"methods": ["GET"], "path": "/api/**",'
                ' "kind": "allow", "scope": "global"}]}}}'),
    ("project", '{"resources": {"planka": {"rules": [{"methods": ["GET", "POST"], "path": "/a",'
                ' "kind": "allow"}, {"methods": ["POST", "GET"], "path": "/a", "kind": "deny"}]}}}'),
    ("project", '{"resources": {"x": {' + ENTRY + ', "auth": {"header": "X Y", '
                '"value": "{secret}"}}}}'),
    ("project", '{"resources": {"x": {' + ENTRY + ', "auth": {"header": "X", '
                '"value": "{secret}\\r\\nInjected: 1"}}}}'),
    ("project", '{"resources": {"x": {' + ENTRY + ', "auth": {"header": "X", "value": "t"}}}}'),
    ("project", '{"resources": {"x": {' + ENTRY + ', "auth": {"header": "X", '
                '"value": "{secret}"}, "secret": "a\\nb"}}}'),
    ("project", '{"resources": {"x": {' + ENTRY + ', "secret": "' + "s" * 4001 + '"}}}'),
    ("project", '{"resources": {"x": {' + ENTRY + ', "path_prefix": "/a/"}}}'),
    ("project", '{"resources": {"x": {' + ENTRY + ', "curl_config": "/c"}}}'),
    ("project", '{"resources": {"x": {"type": "directory", ' + ENTRY + '}}}'),
    ("project", '{"resources": {"x": {"description": "d", "url": "http://h/p"}}}'),
    ("project", '{"resources": {"x": {"description": "d", "url": "http://u@h"}}}'),
    ("project", '{"resources": {"x": {"description": "d", "url": "file:///etc"}}}'),
    ("project", '{"resources": {"x": {"description": "d", "url": "http://h\\u001bc"}}}'),
])
async def test_unreadable_settings_make_no_call(setup, service, scope, text):
    setup.rules(ALL)
    saved = setup.path(scope).read_text() if setup.path(scope).exists() else ""
    setup.write(scope, text)
    client, user = setup.session("a")
    async with client:
        result = await request(client, "GET", "/api/cards/1")
        rules = await set_rules(client, {"GET /api/**": "allow"})
        setup.write(scope, saved)
        fixed = await request(client, "GET", "/api/cards/1")
    assert result["outcome"] == rules["outcome"] == "broker_fail" and result["message"]
    assert fixed["outcome"] == "done" and user.prompts == []
    assert service.calls() == ["GET /api/cards/1"]


# --- several requests -----------------------------------------------------------


async def test_requests_wait_in_order_one_at_a_time(setup, service):
    setup.rules({"planka": {"GET /api/cards/*": "ask"}})
    client, user = setup.session()
    async with client:
        first = asyncio.ensure_future(request(client, "GET", "/api/cards/1"))
        await wait_for(lambda: user.current)
        second = asyncio.ensure_future(set_rules(client, {"GET /api/boards/*": "allow"}))
        await wait_for(lambda: user.current["waiting"] == 2)
        assert field(user.current, "Call") == "GET /api/cards/1"
        user.answer("x")
        await wait_for(lambda: user.current
                       and user.current["title"] == "Change the rules for planka?")
        assert user.current["waiting"] == 1 and not second.done()
        user.answer("p")
        assert (await first)["outcome"] == "user_denied"
        assert (await second)["outcome"] == "changed"
    assert user.current is None


async def test_a_new_rule_set_decides_on_the_waiting_calls(setup, service):
    setup.rules({"planka": {"* /api/**": "ask"}})
    client, user = setup.session()
    async with client:
        rules = asyncio.ensure_future(set_rules(client, {"* /api/**": "ask",
                                                         "GET /api/cards/*": "allow"}))
        await wait_for(lambda: user.current)
        allowed = asyncio.ensure_future(request(client, "GET", "/api/cards/2"))
        still = asyncio.ensure_future(request(client, "GET", "/api/boards/1"))
        await wait_for(lambda: user.current["waiting"] == 3)
        user.answer("p")
        assert (await rules)["outcome"] == "changed" and (await allowed)["outcome"] == "done"
        await wait_for(lambda: user.current and field(user.current, "Call") == "GET /api/boards/1")
        assert user.current["waiting"] == 1
        user.answer("x")
        assert (await still)["outcome"] == "user_denied"
    assert service.calls() == ["GET /api/cards/2"]


async def test_a_waiting_call_follows_edited_rules(setup, service):
    setup.rules({"planka": {"GET /api/cards/*": "ask"}})
    client, user = setup.session()
    async with client:
        denied = asyncio.ensure_future(request(client, "GET", "/api/cards/1"))
        needs = asyncio.ensure_future(request(client, "GET", "/api/cards/2"))
        await wait_for(lambda: user.current and user.current["waiting"] == 2)
        setup.rules({"planka": {"GET /api/cards/1": "deny"}})
        user.broker.recheck()
        assert (await denied)["outcome"] == "rule_denied"
        result = await needs
    assert result["outcome"] == "rule_not_found"
    assert result["rules"] == [rule("GET /api/cards/1", "deny")]
    assert user.current is None and service.calls() == []


async def test_a_cancelled_request_is_dropped(setup, service):
    client, user = setup.session()
    async with client:
        task = asyncio.ensure_future(set_rules(client, {"GET /api/cards/*": "allow"}))
        await wait_for(lambda: user.current)
        task.cancel()
        await wait_for(lambda: user.current is None)
    assert "rules" not in setup.stored("global")["resources"]["planka"]


async def test_an_answer_to_a_prompt_no_longer_shown_is_no_answer(setup, service):
    setup.rules({"planka": {"GET /api/cards/*": "ask"}})
    client, user = setup.session()
    async with client:
        gone = asyncio.ensure_future(request(client, "GET", "/api/cards/1"))
        await wait_for(lambda: user.current)
        asked = user.current["id"]
        rules = asyncio.ensure_future(set_rules(client, {"GET /api/**": "allow"}))
        await wait_for(lambda: user.current["waiting"] == 2)
        setup.rules({"planka": {}})
        user.answer("a")  # to the call, which by now needs a rule: no answer to the next prompt
        assert (await gone)["outcome"] == "rule_not_found"
        await wait_for(lambda: user.current
                       and user.current["title"] == "Change the rules for planka?")
        assert user.current["id"] != asked  # so the launcher's key cannot reach it
        user.broker.answer(asked, "p")
        await asyncio.sleep(0.1)
        assert not rules.done()
        user.answer("x")
        assert (await rules)["outcome"] == "user_denied"
    assert service.requests == []


# --- what the user is shown -----------------------------------------------------


async def test_agent_text_is_shown_as_text_only(setup, service):
    setup.rules({"planka": {"GET /api/cards/*": "ask"}})
    client, user = setup.session("x")
    async with client:
        await request(client, "GET", "/api/cards/1",
                      reason="fine\x1b[2J\x1b]0;title\x07\r\nd allow\x00\x9b31m ‮ ")
    reason = field(user.prompts[0], "Reason")
    assert "fine" in reason and "d allow" in reason
    assert not any(ord(c) < 0x20 or 0x7f <= ord(c) < 0xa0 or c in "‮ " for c in reason)


async def test_a_long_reason_is_cut_and_call_and_rule_are_whole(setup, service):
    setup.rules({"planka": {"GET /api/cards/**": "ask"}})
    path, pattern = "/api/cards/" + "c" * 200, "GET /api/cards/" + "*/" * 100 + "*"
    client, user = setup.session("xx")
    async with client:
        await request(client, "GET", path, reason="why " * 500)
        await set_rules(client, {pattern: "allow"})
    call, rules = user.prompts
    assert len(field(call, "Reason")) < 500
    assert field(call, "Call") == f"GET {path}" and field(rules, "Add") == f"allow  {pattern}"
    for prompt in user.prompts:
        assert all(f["whole"] for f in prompt["fields"]
                   if f["label"] in ("Call", "Rule", "Add", "Change", "Remove"))


# --- list_resources and the tools ---------------------------------------------------


async def test_list_resources_gives_the_settings_and_the_rules(setup, service):
    setup.rules({"planka": {"GET /api/**": "allow", "DELETE /api/**": "ask"}})
    client, user = setup.session()
    async with client:
        everything = await client.call_tool("list_resources", {})
        one = await client.call_tool("list_resources", {"resource": "planka"})
        unknown = await client.call_tool("list_resources", {"resource": "grafana"})
    (entry,) = everything.structured_content["resources"]
    assert entry == listed(one) == {
        "name": "planka", "defined": "global", "type": "http",
        "description": "The fake task tracker", "url": service.url,
        "auth": {"header": "X-Api-Key", "value": "{secret}"},
        "secret_instructions": "Make an API key.", "secret_set": True,
        "rules": [rule("GET /api/**", "allow"), rule("DELETE /api/**", "ask")],
        "rules_from": "global"}
    assert unknown.structured_content["outcome"] == "resource_not_found"


async def test_the_server_has_the_tools_and_no_instructions(setup, service):
    client, user = setup.session()
    async with client:
        tools = await client.list_tools()
        instructions = client.instructions
    assert {t.name for t in tools.tools} == {
        "list_resources", "access_resource", "add_resource", "update_resource",
        "set_resource_rules", "request_resource_secret"}
    assert not instructions


async def test_the_project_file_is_written_in_place(setup, service):
    setup.write("project", "")
    inode = os.stat(setup.path("project")).st_ino
    client, user = setup.session("p")
    async with client:
        await set_rules(client, {"GET /api/cards/*": "allow"})
    assert os.stat(setup.path("project")).st_ino == inode
    assert [p.name for p in setup.path("project").parent.iterdir()] == [
        setup.path("project").name]


async def test_a_new_project_file_is_private(setup, service):
    client, user = setup.session("p")
    async with client:
        await set_rules(client, {"GET /api/cards/*": "allow"})
    assert os.stat(setup.path("project")).st_mode & 0o777 == 0o600
    assert setup.path("project").name == str(setup.project).replace("/", "_") + ".json"


async def test_waiting_requests_wait_on_while_the_settings_cannot_be_read(setup, service):
    setup.rules({"planka": {"GET /api/cards/*": "ask"}})
    client, user = setup.session()
    async with client:
        task = asyncio.ensure_future(request(client, "GET", "/api/cards/1"))
        await wait_for(lambda: user.current)
        saved = setup.path("global").read_text()
        setup.write("global", "{half written")
        user.broker.recheck()
        await asyncio.sleep(0.1)
        assert not task.done() and user.current is not None
        assert (await request(client, "GET", "/api/cards/2"))["outcome"] == "broker_fail"
        user.answer("a")  # not taken: the request waits on
        await asyncio.sleep(0.1)
        assert not task.done() and service.requests == []
        setup.write("global", saved)
        user.answer("a")
        assert (await task)["outcome"] == "done"


async def test_an_answer_counts_when_only_the_rules_shown_changed(setup, service):
    setup.rules({"planka": {"GET /api/cards/*": "ask"}})
    client, user = setup.session()
    async with client:
        task = asyncio.ensure_future(request(client, "GET", "/api/cards/1"))
        await wait_for(lambda: user.current)
        setup.rules({"planka": {"GET /api/cards/*": "ask",
                                "GET /api/boards/*": "allow"}})  # by another session
        user.answer("a")
        assert (await task)["outcome"] == "done"


async def test_an_answer_never_reaches_a_request_whose_prompt_was_not_shown(setup, service):
    client, user = setup.session()
    async with client:
        first = asyncio.ensure_future(set_rules(client, {"GET /api/cards/*": "allow"}))
        await wait_for(lambda: user.current)
        asked = user.current["id"]
        second = asyncio.ensure_future(set_rules(client, {"DELETE /api/**": "ask"}))
        await wait_for(lambda: user.current["waiting"] == 2)
        setup.write("global", "{half written")  # the next prompt cannot be built from it
        first.cancel()
        await asyncio.sleep(0.1)
        user.broker.answer(asked, "p")  # to the request that is gone
        await asyncio.sleep(0.1)
        assert not second.done() and not setup.path("project").exists()
        assert user.current["id"] != asked
        assert field(user.current, "Add") == "ask  DELETE /api/**"
        second.cancel()


async def test_a_waiting_call_follows_its_resource(setup, service, tmp_path):
    setup.rules({"planka": {"GET /api/**": "ask"}})
    client, user = setup.session()
    async with client:
        moved = asyncio.ensure_future(request(client, "GET", "/api/cards/1"))
        await wait_for(lambda: user.current)
        other = Service_()
        try:
            setup.write("global", {"resources": {"planka": setup.resource(
                other.url, rules={"GET /api/**": "ask"})}})
            user.answer("a")
            assert (await moved)["outcome"] == "done"
            removed = asyncio.ensure_future(request(client, "GET", "/api/cards/2"))
            await wait_for(lambda: user.current)
            setup.write("global", {"resources": {}})
            user.broker.recheck()
            result = await removed
        finally:
            other.close()
    assert other.calls() == ["GET /api/cards/1"] and service.requests == []
    assert result["outcome"] == "broker_fail" and "no longer defined" in result["message"]


# --- add_resource -----------------------------------------------------------------


def proposal(name="tracker", **change):
    """add_resource's arguments, for a resource "tracker" with a secret; a change to None
    leaves that setting out."""
    settings = {"type": "http", "description": "Another task tracker", "url": "http://h:8080",
                "auth": {"header": "X-Api-Key", "value": "{secret}"},
                "secret_instructions": "In its settings, make an API key.", **change}
    return {"name": name, "resource": {k: v for k, v in settings.items() if v is not None}}


async def add_resource(client, **change):
    result = await client.call_tool("add_resource", proposal(**change))
    assert not result.is_error, result.content
    return result.structured_content


async def test_resource_prompt_shows_the_proposal(setup, service):
    client, user = setup.session("x")
    async with client:
        result = await add_resource(client)
    (prompt,) = user.prompts
    assert result["outcome"] == "user_denied" and prompt["title"] == "Add a resource?"
    assert keys(prompt) == "pgxc"
    assert labels(prompt) == [
        ("Name", "tracker"), ("Description", "Another task tracker"),
        ("Address", "http://h:8080"), ("Auth", "X-Api-Key: {secret}"),
        ("Secret from", "In its settings, make an API key.")]
    assert [f["label"] for f in prompt["fields"] if not f["whole"]] == [
        "Description", "Secret from"]


async def test_correction_needed_adds_nothing(setup, service):
    client, user = setup.session("c")
    async with client:
        assert (await add_resource(client))["outcome"] == "correction_needed"
    assert not setup.path("project").exists()
    assert "tracker" not in setup.stored("global")["resources"]


@pytest.mark.parametrize("key, scope", [("p", "project"), ("g", "global")])
async def test_an_added_resource_is_written_with_the_secret_typed(setup, service, key, scope):
    client, user = setup.session([key, ("Enter", "  s3cret ")])
    async with client:
        result = await add_resource(client, url=service.url)
        call = await client.call_tool("access_resource", {
            "resource": "tracker", "method": "GET", "path": "/api/x", "reason": "testing"})
    added, secret = user.prompts
    assert secret["id"] == added["id"] and secret["title"] == "Secret for tracker"
    assert secret["entry"] == "Secret" and keys(secret) == "Enter Esc"
    assert labels(secret) == [("Auth", "X-Api-Key: {secret}"),
                              ("How to get", "In its settings, make an API key."),
                              ("Goes to", "this project's settings" if scope == "project"
                               else "the global settings")]
    assert result == {"outcome": "added", "name": "tracker", "scope": scope}
    assert setup.stored(scope)["resources"]["tracker"] == {
        **proposal(url=service.url)["resource"], "secret": "s3cret"}
    assert call.structured_content["outcome"] == "rule_not_found"  # added bare, secret set


async def test_esc_at_the_secret_adds_nothing(setup, service):
    client, user = setup.session(["p", ("Esc",)])
    async with client:
        result = await add_resource(client)
    assert result["outcome"] == "user_denied" and not setup.path("project").exists()


@pytest.mark.parametrize("text", [None, "", "   ", "a\nb", "s" * 4001])
async def test_no_secret_is_no_answer(setup, service, text):
    client, user = setup.session("p")
    async with client:
        task = asyncio.ensure_future(add_resource(client))
        await wait_for(lambda: user.current and user.current.get("entry"))
        user.answer("Enter", text)
        await asyncio.sleep(0.1)
        assert not task.done()
        user.answer("Enter", "s")
        assert (await task)["outcome"] == "added"


async def test_a_resource_without_auth_is_added_without_a_secret(setup, service):
    client, user = setup.session("p")
    async with client:
        args = proposal(name="t" + "x" * 39, auth=None, secret_instructions=None)  # the longest
        result = (await client.call_tool("add_resource", args)).structured_content
    assert result["outcome"] == "added" and len(user.prompts) == 1
    assert setup.stored("project")["resources"]["t" + "x" * 39] == args["resource"]
    assert field(user.prompts[0], "Auth") == "none"


async def test_a_resource_that_cannot_be_written_is_failed(setup, service):
    client, user = setup.session(["g", ("Enter", "s")])
    setup.global_file.parent.chmod(0o555)  # also where the writes are locked
    try:
        async with client:
            result = await add_resource(client)
    finally:
        setup.global_file.parent.chmod(0o755)
    assert result["outcome"] == "broker_fail" and result["reason"] == "settings_not_written"


@pytest.mark.parametrize("change", [
    {"name": "planka"},                 # defined already
    {"name": "Tracker"},
    {"name": "a" * 41},
    {"name": "x/y"},
    {"url": "http://h/path"},
    {"url": "file:///etc"},
    {"url": "http://" + "h" * 100},
    {"url": "http://h\x1bc:80"},
    {"url": "http://h\x07x"},
    {"url": "http://h‮:80"},
    {"url": None},
    {"type": "directory"},
    {"type": None},
    {"description": ""},
    {"description": "d" * 2001},
    {"description": "fine\x1b[2J"},
    {"description": "two  spaces"},
    {"auth": {"header": "X Y", "value": "{secret}"}},
    {"auth": {"header": "X" * 101, "value": "{secret}"}},
    {"auth": {"header": "X", "value": "no mark"}},
    {"auth": {"header": "X", "value": "{secret}{secret}"}},
    {"auth": {"header": "X"}},
    {"secret_instructions": None},      # with auth
    {"secret_instructions": "two\nlines"},
    {"secret": "s"},
    {"rules": []},
    {"path_prefix": "/api/"},
])
async def test_invalid_resource_proposals(setup, service, change):
    client, user = setup.session("p")
    name = change.pop("name", "tracker")
    async with client:
        result = (await client.call_tool("add_resource",
                                         proposal(name, **change))).structured_content
    assert result["outcome"] == "bad_request" and result["message"]
    assert user.prompts == [] and not setup.path("project").exists()


@pytest.mark.parametrize("step", ["resource", "secret"])
async def test_a_name_defined_while_waiting_ends_the_proposal(setup, service, step):
    client, user = setup.session("p" if step == "secret" else "")
    async with client:
        task = asyncio.ensure_future(add_resource(client))
        await wait_for(lambda: user.current and (step == "resource" or user.current.get("entry")))
        setup.write("project", {"resources": {"tracker": setup.resource()}})
        user.broker.recheck()
        result = await task
    assert result["outcome"] == "broker_fail" and result["reason"] == "resource_changed"


# --- update_resource ----------------------------------------------------------------


async def test_update_shows_what_changes_and_keeps_secret_and_rules(setup, service):
    setup.rules({"planka": {"GET /api/**": "allow"}})
    client, user = setup.session("a")
    async with client:
        before = listed(await client.call_tool("list_resources", {}))
        settings = {k: before[k] for k in ("type", "description", "url", "auth",
                                           "secret_instructions")}
        result = (await client.call_tool("update_resource", {"name": "planka", "resource": {
            **settings, "description": "The tracker of tasks",
            "auth": {"header": "Authorization", "value": "Bearer {secret}"}}})).structured_content
        call = await request(client, "GET", "/api/cards/1")
    (prompt,) = user.prompts
    assert prompt["title"] == "Change the resource planka?" and keys(prompt) == "axc"
    assert labels(prompt) == [
        ("Description", "The tracker of tasks"), ("  was", "The fake task tracker"),
        ("Auth", "Authorization: Bearer {secret}"), ("  was", "X-Api-Key: {secret}")]
    assert result == {"outcome": "changed", "name": "planka"}
    entry = setup.stored("global")["resources"]["planka"]
    assert entry["secret"] == SECRET and entry["rules"] == [rule("GET /api/**", "allow")]
    assert call["outcome"] == "done"
    assert service.requests[0]["headers"]["authorization"] == f"Bearer {SECRET}"


async def test_update_to_the_same_settings_is_no_request(setup, service):
    client, user = setup.session("a")
    async with client:
        before = listed(await client.call_tool("list_resources", {}))
        result = (await client.call_tool("update_resource", {"name": "planka", "resource": {
            k: before[k] for k in ("type", "description", "url", "auth",
                                   "secret_instructions")}})).structured_content
    assert result["outcome"] == "bad_request" and user.prompts == []


async def test_update_of_a_project_resource_goes_to_the_project_file(setup, service):
    setup.write("project", {"resources": {"tracker": setup.resource(secret=None)}})
    client, user = setup.session("a")
    async with client:
        result = (await client.call_tool("update_resource", {"name": "tracker", "resource": {
            "type": "http", "description": "Local", "url": "http://h:1"}})).structured_content
    assert result["outcome"] == "changed"
    assert setup.stored("project")["resources"]["tracker"]["url"] == "http://h:1"


@pytest.mark.parametrize("key, outcome", [("x", "user_denied"), ("c", "correction_needed")])
async def test_update_answers_that_change_nothing(setup, service, key, outcome):
    client, user = setup.session(key)
    before = setup.stored("global")
    async with client:
        result = (await client.call_tool("update_resource", {"name": "planka", "resource": {
            "type": "http", "description": "Other", "url": service.url}})).structured_content
    assert result["outcome"] == outcome and setup.stored("global") == before


# --- request_resource_secret ----------------------------------------------------------


async def test_a_new_secret_is_asked_for_and_stored(setup, service):
    setup.rules(ALL)
    client, user = setup.session([("Enter", "new-secret")])
    async with client:
        result = (await client.call_tool("request_resource_secret",
                                         {"resource": "planka"})).structured_content
        await request(client, "GET", "/api/cards/1")
    (prompt,) = user.prompts
    assert prompt["title"] == "Secret for planka" and prompt["entry"] == "Secret"
    assert field(prompt, "How to get") == "Make an API key."
    assert result == {"outcome": "changed", "name": "planka", "secret_set": True}
    assert setup.stored("global")["resources"]["planka"]["secret"] == "new-secret"
    assert service.requests[0]["headers"]["x-api-key"] == "new-secret"


async def test_esc_keeps_the_secret(setup, service):
    client, user = setup.session([("Esc",)])
    async with client:
        result = (await client.call_tool("request_resource_secret",
                                         {"resource": "planka"})).structured_content
    assert result["outcome"] == "user_denied"
    assert setup.stored("global")["resources"]["planka"]["secret"] == SECRET


async def test_no_secret_for_a_resource_without_auth(setup, service):
    setup.write("global", {"resources": {"planka": setup.resource(secret=None)}})
    client, user = setup.session()
    async with client:
        result = (await client.call_tool("request_resource_secret",
                                         {"resource": "planka"})).structured_content
        unknown = (await client.call_tool("request_resource_secret",
                                          {"resource": "grafana"})).structured_content
    assert result["outcome"] == "bad_request" and user.prompts == []
    assert unknown["outcome"] == "resource_not_found"


# --- adding beside a leftover rule set, and a rule without a description ------------


async def test_a_leftover_project_rule_set_keeps_a_resource_of_its_name_from_being_added(
        setup, service):
    setup.rules({"tracker": {"* /**": "allow"}}, "project")
    client, user = setup.session("g")
    async with client:
        result = await add_resource(client, auth=None, secret_instructions=None)
    assert result["outcome"] == "bad_request" and "removes it" in result["message"]
    assert user.prompts == [] and "tracker" not in setup.stored("global")["resources"]


@pytest.mark.parametrize("key", ["p", "g"])
async def test_a_leftover_rule_set_made_while_waiting_ends_the_proposal(setup, service, key):
    client, user = setup.session()
    async with client:
        task = asyncio.ensure_future(add_resource(client, auth=None, secret_instructions=None))
        await wait_for(lambda: user.current)
        setup.rules({"tracker": {"* /**": "allow"}}, "project")
        user.answer(key)
        result = await task
    assert result["outcome"] == "broker_fail" and result["reason"] == "resource_changed"
    assert "tracker" not in setup.stored("global")["resources"]


async def test_a_rule_without_a_description_can_be_given_back_as_it_is(setup, service):
    entry = setup.resource()
    entry["rules"] = [{"methods": ["GET"], "path": "/api/**", "kind": "allow"}]
    setup.write("global", {"resources": {"planka": entry}})
    client, user = setup.session("g")
    async with client:
        rules = listed(await client.call_tool("list_resources", {}))["rules"]
        result = await client.call_tool("set_resource_rules", {"resource": "planka", "rules": [
            *rules, rule("DELETE /api/**", "ask")]})
        changed = await client.call_tool("set_resource_rules", {"resource": "planka", "rules": [
            {**rules[0], "kind": "ask"}]})
    assert result.structured_content["outcome"] == "changed"
    assert changed.structured_content["outcome"] == "bad_request"  # a new rule needs one
