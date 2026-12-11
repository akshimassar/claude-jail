"""The broker's contract (SPEC.md, "Spec: core, with Planka"), through its MCP tools."""
import asyncio
import json
import os
from pathlib import Path

import pytest

from conftest import CALL_KEYS, RULE_KEYS, SECRET, ask_rule, field, keys, request
from conftest import Service as Service_

pytestmark = pytest.mark.anyio

ALL = {"planka": {"* /api/**": "allow"}}


def rules_of(result, resource="planka"):
    """{(pattern, kind, scope)} from an access_rules result."""
    entry = next(r for r in result.structured_content["resources"] if r["name"] == resource)
    return {(r["pattern"], r["kind"], r["scope"]) for r in entry["rules"]}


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
    assert result["rules"] == [{"pattern": "GET /api/boards/*", "kind": "allow", "scope": "global"}]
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
    assert "GET /api/boards/* | allow, global" in field(prompt, "Rules").split("\n")
    assert prompt["waiting"] == 1
    assert setup.stored("global")["rules"] == {
        "planka": {"GET /api/boards/*": "allow", "DELETE /api/cards/*": "ask"}}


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


async def test_a_project_rule_replaces_the_global_one_with_its_pattern(setup, service):
    setup.rules({"planka": {"GET /api/**": "allow", "DELETE /api/**": "ask"}})
    setup.rules({"planka": {"DELETE /api/**": "allow", "PATCH /api/**": "allow"}}, "project")
    client, user = setup.session()
    async with client:
        deleted = await request(client, "DELETE", "/api/cards/1")
        rules = rules_of(await client.call_tool("list_resources", {"resource": "planka"}))
    assert deleted["outcome"] == "done" and user.prompts == []
    assert rules == {("GET /api/**", "allow", "global"), ("DELETE /api/**", "allow", "project"),
                     ("PATCH /api/**", "allow", "project")}
    client, user = setup.session(project=setup.other_project)
    async with client:
        assert (await request(client, "PATCH", "/api/cards/1"))["outcome"] == "rule_not_found"


async def test_edited_rules_take_effect_at_once(setup, service):
    client, user = setup.session()
    async with client:
        assert (await request(client, "GET", "/api/cards/1"))["outcome"] == "rule_not_found"
        setup.rules(ALL)
        assert (await request(client, "GET", "/api/cards/1"))["outcome"] == "done"
        setup.rules({})
        assert (await request(client, "GET", "/api/cards/1"))["outcome"] == "rule_not_found"


# --- resources --------------------------------------------------------------------


async def test_a_project_can_define_its_own_resource(setup, service):
    setup.write("project", {"resources": {"tracker": setup.resource(description="Local")},
                              "rules": {"tracker": {"GET /api/**": "allow"}}})
    client, user = setup.session()
    async with client:
        result = (await client.call_tool("access_resource", {
            "resource": "tracker", "method": "GET", "path": "/api/cards/1",
            "reason": "testing"})).structured_content
        listed = (await client.call_tool("list_resources", {})).structured_content
    assert result["outcome"] == "done"
    assert {(r["name"], r["defined"]) for r in listed["resources"]} == {
        ("planka", "global"), ("tracker", "project")}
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
        rule = await ask_rule(client, "GET /api/**")
    for outcome in result, rule:
        assert outcome["outcome"] == "broker_fail" and "planka" in outcome["message"]
    assert service.requests == [] and user.prompts == []


async def test_rules_of_an_undefined_resource_have_no_effect(setup, service):
    setup.rules({"grafana": {"* /api/**": "allow"}, **ALL})
    client, user = setup.session()
    async with client:
        assert (await request(client, "GET", "/api/cards/1"))["outcome"] == "done"


# --- a new rule -------------------------------------------------------------------


async def test_rule_prompt_shows_the_request(setup, service):
    setup.rules({"planka": {"GET /api/boards/*": "allow"}})
    client, user = setup.session("x")
    async with client:
        await ask_rule(client, "PATCH /api/cards/*", reason="move cards between lists")
    (prompt,) = user.prompts
    assert keys(prompt) == RULE_KEYS and prompt["title"] == "Add a rule for planka?"
    assert (field(prompt, "Methods"), field(prompt, "Path")) == ("PATCH", "/api/cards/*")
    assert field(prompt, "Reason") == "move cards between lists"
    assert "GET /api/boards/* | allow, global" in field(prompt, "Rules").split("\n")
    assert prompt["waiting"] == 1


async def test_allow_for_the_directory(setup, service):
    client, user = setup.session("p")
    async with client:
        result = await ask_rule(client, "GET /api/cards/*")
        call = await request(client, "GET", "/api/cards/1")
    assert result == {"outcome": "added", "rule": {"pattern": "GET /api/cards/*",
                                                   "kind": "allow", "scope": "project"}}
    assert call["outcome"] == "done" and len(user.prompts) == 1
    assert setup.stored("project") == {"rules": {"planka": {"GET /api/cards/*": "allow"}}}
    client, user = setup.session(project=setup.other_project)
    async with client:
        assert (await request(client, "GET", "/api/cards/2"))["outcome"] == "rule_not_found"


async def test_allow_globally(setup, service):
    client, user = setup.session("g")
    async with client:
        result = await ask_rule(client, "GET /api/cards/*")
    assert result["outcome"] == "added" and result["rule"]["scope"] == "global"
    stored = setup.stored("global")
    assert stored["rules"] == {"planka": {"GET /api/cards/*": "allow"}}
    assert stored["resources"]["planka"]["url"] == service.url  # the rest of the file is kept
    client, user = setup.session(project=setup.other_project)
    async with client:
        assert (await request(client, "GET", "/api/cards/2"))["outcome"] == "done"
    assert user.prompts == []


async def test_ask_each_time(setup, service):
    client, user = setup.session("aa")
    async with client:
        result = await ask_rule(client, "DELETE /api/cards/*")
        call = await request(client, "DELETE", "/api/cards/2")
    assert result["rule"] == {"pattern": "DELETE /api/cards/*", "kind": "ask", "scope": "global"}
    assert call["outcome"] == "done"
    assert [keys(p) for p in user.prompts] == [RULE_KEYS, CALL_KEYS]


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


async def test_a_rule_of_several_methods_is_asked_and_stored_as_one(setup, service):
    setup.rules({"planka": {"GET,POST /api/cards/*": "ask"}})
    client, user = setup.session("gg")
    async with client:
        result = await ask_rule(client, "POST,GET /api/cards/*")
        anything = await ask_rule(client, "* /api/boards/*")
    first, second = user.prompts
    assert field(first, "Methods") == "GET, POST" and field(second, "Methods") == "any"
    assert result["rule"] == {"pattern": "GET,POST /api/cards/*", "kind": "allow",
                              "scope": "global"}
    assert setup.stored("global")["rules"] == {
        "planka": {"GET,POST /api/cards/*": "allow", "* /api/boards/*": "allow"}}


async def test_a_new_rule_replaces_the_one_with_its_pattern(setup, service):
    setup.rules({"planka": {"DELETE /api/cards/*": "ask", "GET /api/**": "allow"}})
    client, user = setup.session("g")
    async with client:
        await ask_rule(client, "DELETE /api/cards/*")
    assert setup.stored("global")["rules"] == {
        "planka": {"DELETE /api/cards/*": "allow", "GET /api/**": "allow"}}


async def test_a_new_rule_replaces_its_pattern_however_written(setup, service):
    setup.rules({"planka": {"POST,GET /api/cards/*": "deny", "GET /api/**": "allow"}})
    client, user = setup.session("g")
    async with client:
        await ask_rule(client, "GET,POST /api/cards/*")
    assert setup.stored("global")["rules"] == {
        "planka": {"GET,POST /api/cards/*": "allow", "GET /api/**": "allow"}}


@pytest.mark.parametrize("key, outcome", [("x", "user_denied"), ("c", "correction_needed")])
async def test_answers_that_add_no_rule(setup, service, key, outcome):
    client, user = setup.session(key)
    async with client:
        result = await ask_rule(client, "GET /api/**")
        rules = rules_of(await client.call_tool("list_resources", {"resource": "planka"}))
    assert result["outcome"] == outcome
    assert rules == set() and service.requests == []
    assert "rules" not in setup.stored("global") and not setup.path("project").exists()


@pytest.mark.parametrize("key", ["P", "q", "\r", "pp", "d", "n", ""])
async def test_other_keys_are_no_answer(setup, service, key):
    client, user = setup.session()
    async with client:
        task = asyncio.ensure_future(ask_rule(client, "GET /api/**"))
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
        for key in "dgnb":
            user.answer(key)
        await asyncio.sleep(0.1)
        assert not task.done()
        user.answer("a")
        assert (await task)["outcome"] == "done"
    assert setup.stored("global")["rules"] == {"planka": {"* /api/**": "ask"}}


async def test_the_agent_waits_until_answered(setup, service):
    client, user = setup.session()
    async with client:
        task = asyncio.ensure_future(ask_rule(client, "GET /api/**"))
        await wait_for(lambda: user.current)
        await asyncio.sleep(0.3)
        assert not task.done() and "rules" not in setup.stored("global")
        user.answer("p")
        assert (await task)["outcome"] == "added"
    assert user.current is None


@pytest.mark.parametrize("key", ["p", "g", "a"])
async def test_a_rule_that_cannot_be_stored_is_failed(setup, service, key):
    client, user = setup.session(key)
    setup.global_file.parent.chmod(0o555)  # also where the writes are locked
    try:
        async with client:
            result = await ask_rule(client, "GET /api/cards/*")
            again = await request(client, "GET", "/api/cards/1")
    finally:
        setup.global_file.parent.chmod(0o755)
    assert result["outcome"] == "broker_fail" and result["message"]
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
    {"path": "/other/cards/1"},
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
    assert result["outcome"] == ("resource_not_found" if "resource" in change else "bad_request") and result["message"]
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
    {"path": "/**"},
    {"path": "/other/**"},
    {"path": "/api"},
    {"path": "/api/cards/1" + "/*" * 150},
    {"reason": None},
    {"pattern": "GET /api/**"},
])
async def test_invalid_rule_requests(setup, service, change):
    client, user = setup.session("g")
    args = {"resource": "planka", "methods": ["GET"], "path": "/api/**", "reason": "testing",
            **change}
    args = {name: value for name, value in args.items() if value is not None}
    async with client:
        result = (await client.call_tool("add_resource_rule", args)).structured_content
    assert result["outcome"] == ("resource_not_found" if "resource" in change else "bad_request") and result["message"]
    assert user.prompts == [] and "rules" not in setup.stored("global")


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


async def test_credentials_are_added_and_never_returned(setup, service):
    setup.rules(ALL)
    client, user = setup.session()
    async with client:
        result = await client.call_tool("access_resource", {
            "resource": "planka", "method": "GET", "path": "/api/cards/1", "reason": "testing"})
        rules = await client.call_tool("list_resources", {})
    assert service.requests[0]["headers"]["x-api-key"] == SECRET
    assert SECRET not in result.model_dump_json() and SECRET not in rules.model_dump_json()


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
    setup.write("global", {"resources": {"planka": setup.resource("http://127.0.0.1:9")},
                           "rules": ALL})  # nothing listens there
    client, user = setup.session()
    async with client:
        result = await request(client, "GET", "/api/cards/1")
    assert result["outcome"] == "service_fail" and result["reason"] == "unreachable"
    assert SECRET not in json.dumps(result)


async def test_a_resource_without_auth_sends_no_token(setup, service):
    setup.write("global", {"resources": {"planka": setup.resource(token=None)}, "rules": ALL})
    client, user = setup.session()
    async with client:
        result = await request(client, "GET", "/api/cards/1")
    assert result["outcome"] == "done" and "x-api-key" not in service.requests[0]["headers"]


async def test_a_resource_whose_token_is_not_set_is_failed(setup, service):
    setup.write("global", {"resources": {"planka": setup.resource(token="")}, "rules": ALL})
    client, user = setup.session()
    async with client:
        result = await request(client, "GET", "/api/cards/1")
    assert result["outcome"] == "broker_fail" and result["reason"] == "token_not_set"
    assert service.requests == []


async def test_the_token_is_not_on_curl_s_command_line(setup, service, monkeypatch):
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


@pytest.mark.parametrize("scope, text", [
    ("global", "{not json"),
    ("global", '["a list"]'),
    ("global", '{"resources": {}, "rules": {}, "other": {}}'),
    ("project", '{"rules": {"planka": ["GET /api/**"]}}'),
    ("project", '{"rules": {"planka": {"GET /api/card*": "allow"}}}'),
    ("project", '{"rules": {"planka": {"GET /api/**": "permit"}}}'),
    ("project", '{"rules": {"planka": {"GET,POST /api/**": "allow",'
                ' "POST,GET /api/**": "deny"}}}'),
    ("project", '{"rules": {"grafana": {"DELETE": "ask"}}}'),
    ("project", '{"resources": {"x": {"description": "d", "url": "http://h", "path_prefix": "/a/",'
                  ' "auth": {"header": "X Y", "value": "t"}}}}'),
    ("project", '{"resources": {"x": {"description": "d", "url": "http://h", "path_prefix": "/a/",'
                  ' "auth": {"header": "X", "value": "t\\r\\nInjected: 1"}}}}'),
    ("project", '{"resources": {"x": {"description": "d", "url": "http://h", "path_prefix": "/a/",'
                  ' "curl_config": "/c"}}}'),
    ("project", '{"resources": {"x": {"type": "directory", "description": "d", "url": "http://h",'
                  ' "path_prefix": "/a/"}}}'),
    ("project", '{"resources": {"x": {"description": "d", "url": "http://h/p",'
                  ' "path_prefix": "/a/"}}}'),
    ("project", '{"resources": {"x": {"description": "d", "url": "http://u@h",'
                  ' "path_prefix": "/a/"}}}'),
    ("project", '{"resources": {"x": {"description": "d", "url": "file:///etc",'
                  ' "path_prefix": "/a/"}}}'),
    ("project", '{"resources": {"x": {"description": "d", "url": "http://h",'
                  ' "path_prefix": "/a/../"}}}'),
    ("project", '{"resources": {"x": {"description": "d", "url": "http://h\\u001bc",'
                  ' "path_prefix": "/a/"}}}'),
])
async def test_unreadable_settings_make_no_call(setup, service, scope, text):
    setup.rules(ALL)
    saved = setup.path(scope).read_text() if setup.path(scope).exists() else ""
    setup.write(scope, text)
    client, user = setup.session("a")
    async with client:
        result = await request(client, "GET", "/api/cards/1")
        rule = await ask_rule(client, "GET /api/**")
        setup.write(scope, saved)
        fixed = await request(client, "GET", "/api/cards/1")
    assert result["outcome"] == rule["outcome"] == "broker_fail" and result["message"]
    assert fixed["outcome"] == "done" and user.prompts == []
    assert service.calls() == ["GET /api/cards/1"]


# --- several requests -----------------------------------------------------------


async def test_requests_wait_in_order_one_at_a_time(setup, service):
    setup.rules({"planka": {"GET /api/cards/*": "ask"}})
    client, user = setup.session()
    async with client:
        first = asyncio.ensure_future(request(client, "GET", "/api/cards/1"))
        await wait_for(lambda: user.current)
        second = asyncio.ensure_future(ask_rule(client, "GET /api/boards/*"))
        await wait_for(lambda: user.current["waiting"] == 2)
        assert field(user.current, "Call") == "GET /api/cards/1"
        user.answer("x")
        await wait_for(lambda: user.current and user.current["title"] == "Add a rule for planka?")
        assert user.current["waiting"] == 1 and not second.done()
        user.answer("p")
        assert (await first)["outcome"] == "user_denied" and (await second)["outcome"] == "added"
    assert user.current is None


async def test_a_new_rule_decides_on_the_waiting_calls(setup, service):
    setup.rules({"planka": {"* /api/**": "ask"}})
    client, user = setup.session()
    async with client:
        rule = asyncio.ensure_future(ask_rule(client, "GET /api/cards/*"))
        await wait_for(lambda: user.current)
        allowed = asyncio.ensure_future(request(client, "GET", "/api/cards/2"))
        still = asyncio.ensure_future(request(client, "GET", "/api/boards/1"))
        await wait_for(lambda: user.current["waiting"] == 3)
        user.answer("p")
        assert (await rule)["outcome"] == "added" and (await allowed)["outcome"] == "done"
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
    assert result["rules"] == [{"pattern": "GET /api/cards/1", "kind": "deny", "scope": "global"}]
    assert user.current is None and service.calls() == []


async def test_a_cancelled_request_is_dropped(setup, service):
    client, user = setup.session()
    async with client:
        task = asyncio.ensure_future(ask_rule(client, "GET /api/cards/*"))
        await wait_for(lambda: user.current)
        task.cancel()
        await wait_for(lambda: user.current is None)
    assert "rules" not in setup.stored("global")


async def test_an_answer_to_a_prompt_no_longer_shown_is_no_answer(setup, service):
    setup.rules({"planka": {"GET /api/cards/*": "ask"}})
    client, user = setup.session()
    async with client:
        gone = asyncio.ensure_future(request(client, "GET", "/api/cards/1"))
        await wait_for(lambda: user.current)
        asked = user.current["id"]
        rule = asyncio.ensure_future(ask_rule(client, "GET /api/**"))
        await wait_for(lambda: user.current["waiting"] == 2)
        setup.rules({})
        user.answer("a")  # to the call, which by now needs a rule: no answer to the next prompt
        assert (await gone)["outcome"] == "rule_not_found"
        await wait_for(lambda: user.current and user.current["title"] == "Add a rule for planka?")
        assert user.current["id"] != asked  # so the launcher's key cannot reach it
        user.broker.answer(asked, "a")
        await asyncio.sleep(0.1)
        assert not rule.done()
        user.answer("x")
        assert (await rule)["outcome"] == "user_denied"
    assert service.requests == []


# --- what the user is shown -----------------------------------------------------


async def test_agent_text_is_shown_as_text_only(setup, service):
    client, user = setup.session("x")
    async with client:
        await ask_rule(client, "GET /api/cards/*",
                       reason="fine\x1b[2J\x1b]0;title\x07\r\nd allow\x00\x9b31m \u202e\u2028")
    reason = field(user.prompts[0], "Reason")
    assert "fine" in reason and "d allow" in reason
    assert not any(ord(c) < 0x20 or 0x7f <= ord(c) < 0xa0 or c in "\u202e\u2028" for c in reason)


async def test_a_long_reason_is_cut_and_call_and_rule_are_whole(setup, service):
    setup.rules({"planka": {"GET /api/cards/**": "ask"}})
    path, pattern = "/api/cards/" + "c" * 200, "GET /api/cards/" + "*/" * 100 + "*"
    client, user = setup.session("xx")
    async with client:
        await request(client, "GET", path, reason="why " * 500)
        await ask_rule(client, pattern)
    call, rule = user.prompts
    assert len(field(call, "Reason")) < 500
    assert field(call, "Call") == f"GET {path}" and field(rule, "Path") == pattern.split(" ", 1)[1]
    for prompt in user.prompts:
        assert all(f["whole"] for f in prompt["fields"]
                   if f["label"] in ("Call", "Rule", "Methods", "Path"))


# --- access_rules and the tools -------------------------------------------------


async def test_access_rules_lists_resources_and_rules(setup, service):
    setup.rules({"planka": {"GET /api/**": "allow", "DELETE /api/**": "ask"}})
    setup.rules({"planka": {"POST /api/cards": "allow", "DELETE /api/boards/*": "deny"}},
                "project")
    client, user = setup.session()
    async with client:
        everything = await client.call_tool("list_resources", {})
        one = await client.call_tool("list_resources", {"resource": "planka"})
        unknown = await client.call_tool("list_resources", {"resource": "grafana"})
    (entry,) = everything.structured_content["resources"]
    assert entry["name"] == "planka" and entry["description"] == "The fake task tracker"
    assert entry["defined"] == "global"
    assert rules_of(everything) == rules_of(one) == {
        ("GET /api/**", "allow", "global"), ("DELETE /api/**", "ask", "global"),
        ("POST /api/cards", "allow", "project"), ("DELETE /api/boards/*", "deny", "project")}
    assert unknown.structured_content["outcome"] == "resource_not_found"


async def test_the_server_has_the_tools_and_no_instructions(setup, service):
    client, user = setup.session()
    async with client:
        tools = await client.list_tools()
        instructions = client.instructions
    assert {t.name for t in tools.tools} == {"list_resources", "access_resource",
                                         "add_resource_rule", "add_resource"}
    assert not instructions


async def test_the_project_file_is_written_in_place(setup, service):
    setup.write("project", "")
    inode = os.stat(setup.path("project")).st_ino
    client, user = setup.session("p")
    async with client:
        await ask_rule(client, "GET /api/cards/*")
    assert os.stat(setup.path("project")).st_ino == inode
    assert [p.name for p in setup.path("project").parent.iterdir()] == [
        setup.path("project").name]


async def test_a_new_project_file_is_private(setup, service):
    client, user = setup.session("p")
    async with client:
        await ask_rule(client, "GET /api/cards/*")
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
    client, user = setup.session()
    async with client:
        task = asyncio.ensure_future(ask_rule(client, "GET /api/cards/*"))
        await wait_for(lambda: user.current)
        setup.rules({"planka": {"GET /api/boards/*": "allow"}})  # by another session
        user.answer("p")
        assert (await task)["outcome"] == "added"


async def test_an_answer_never_reaches_a_request_whose_prompt_was_not_shown(setup, service):
    client, user = setup.session()
    async with client:
        first = asyncio.ensure_future(ask_rule(client, "GET /api/cards/*"))
        await wait_for(lambda: user.current)
        asked = user.current["id"]
        second = asyncio.ensure_future(ask_rule(client, "DELETE /api/**"))
        await wait_for(lambda: user.current["waiting"] == 2)
        setup.write("global", "{half written")  # the next prompt cannot be built from it
        first.cancel()
        await asyncio.sleep(0.1)
        user.broker.answer(asked, "p")  # to the request that is gone
        await asyncio.sleep(0.1)
        assert not second.done() and not setup.path("project").exists()
        assert user.current["id"] != asked and field(user.current, "Path") == "/api/**"
        second.cancel()


async def test_a_waiting_call_follows_its_resource(setup, service, tmp_path):
    setup.rules({"planka": {"GET /api/**": "ask"}})
    client, user = setup.session()
    async with client:
        moved = asyncio.ensure_future(request(client, "GET", "/api/cards/1"))
        await wait_for(lambda: user.current)
        other = Service_()
        try:
            setup.write("global", {"resources": {"planka": setup.resource(other.url)},
                                   "rules": {"planka": {"GET /api/**": "ask"}}})
            user.answer("a")
            assert (await moved)["outcome"] == "done"
            removed = asyncio.ensure_future(request(client, "GET", "/api/cards/2"))
            await wait_for(lambda: user.current)
            setup.write("global", {"rules": {"planka": {"GET /api/**": "ask"}}})
            user.broker.recheck()
            result = await removed
        finally:
            other.close()
    assert other.calls() == ["GET /api/cards/1"] and service.requests == []
    assert result["outcome"] == "broker_fail" and "no longer defined" in result["message"]


# --- add_resource -----------------------------------------------------------------


def proposal(**change):
    """add_resource's arguments, for a resource "tracker" with a token."""
    return {"name": "tracker", "description": "Another task tracker", "url": "http://h:8080",
            "path_prefix": "/api/", "auth_header": "X-Api-Key", "reason": "testing", **change}


async def add_resource(client, **change):
    result = await client.call_tool("add_resource", proposal(**change))
    assert not result.is_error, result.content
    return result.structured_content


async def test_resource_prompt_shows_the_proposal(setup, service):
    client, user = setup.session("x")
    async with client:
        result = await add_resource(client, reason="to check the tasks there")
    (prompt,) = user.prompts
    assert result["outcome"] == "user_denied" and prompt["title"] == "Add a resource?"
    assert keys(prompt) == "pgxc"
    assert field(prompt, "Description") == "Another task tracker"
    assert (field(prompt, "Name"), field(prompt, "Address"), field(prompt, "Paths")) == (
        "tracker", "http://h:8080", "/api/")
    assert "X-Api-Key" in field(prompt, "Token in")
    assert field(prompt, "Reason") == "to check the tasks there"
    assert all(f["whole"] for f in prompt["fields"] if f["label"] not in ("Reason", "Rules"))


async def test_correction_needed_adds_nothing(setup, service):
    client, user = setup.session("c")
    async with client:
        assert (await add_resource(client))["outcome"] == "correction_needed"
    assert not setup.path("project").exists() and "tracker" not in setup.stored("global")[
        "resources"]


@pytest.mark.parametrize("key, scope", [("p", "project"), ("g", "global")])
async def test_an_added_resource_is_written_with_an_empty_token(setup, service, key, scope):
    client, user = setup.session(key)
    tokens = []
    user.broker.on_token = tokens.append  # the launcher opens that file in the editor
    async with client:
        result = await add_resource(client)
        listed = (await client.call_tool("list_resources", {"resource": "tracker"}))
        call = (await client.call_tool("access_resource", {
            "resource": "tracker", "method": "GET", "path": "/api/x",
            "reason": "testing"})).structured_content
    assert result == {"outcome": "added", "resource": {
        "name": "tracker", "scope": scope, "token_header": "X-Api-Key"}}
    assert setup.stored(scope)["resources"]["tracker"] == {
        "type": "http", "description": "Another task tracker", "url": "http://h:8080",
        "path_prefix": "/api/", "auth": {"header": "X-Api-Key", "value": ""}}
    assert listed.structured_content["resources"][0]["defined"] == scope
    assert call["outcome"] == "broker_fail" and call["reason"] == "token_not_set"
    assert tokens == [setup.path(scope)]


async def test_a_resource_without_a_token_is_added_without_auth(setup, service):
    client, user = setup.session("p")
    tokens = []
    user.broker.on_token = tokens.append
    async with client:
        args = proposal(url=service.url, name="t" + "x" * 39)  # the longest name
        del args["auth_header"]
        result = (await client.call_tool("add_resource", args)).structured_content
    assert result["resource"]["token_header"] is None
    assert "auth" not in setup.stored("project")["resources"]["t" + "x" * 39]
    assert tokens == []  # no file to put a token in


async def test_rules_filed_under_the_name_apply_to_the_added_resource(setup, service):
    setup.rules({"tracker": {"GET /api/**": "allow"}})
    client, user = setup.session("p")
    async with client:
        before = rules_of(await client.call_tool("list_resources", {}), "planka")
        args = proposal(url=service.url)
        del args["auth_header"]
        assert (await client.call_tool("add_resource", args)).structured_content[
            "outcome"] == "added"
        after = rules_of(await client.call_tool("list_resources", {}), "tracker")
        call = await client.call_tool("access_resource", {
            "resource": "tracker", "method": "GET", "path": "/api/x", "reason": "testing"})
    assert before == set() and after == {("GET /api/**", "allow", "global")}
    assert call.structured_content["outcome"] == "done"
    assert "GET /api/** | allow, global" in field(user.prompts[0], "Rules")  # shown


async def test_a_resource_that_cannot_be_written_opens_no_editor(setup, service):
    client, user = setup.session("g")
    tokens = []
    user.broker.on_token = tokens.append
    setup.global_file.parent.chmod(0o555)  # also where the writes are locked
    try:
        async with client:
            result = await add_resource(client)
    finally:
        setup.global_file.parent.chmod(0o755)
    assert result["outcome"] == "broker_fail" and result["reason"] == "settings_not_written"
    assert tokens == []


@pytest.mark.parametrize("change", [
    {"name": "planka"},                 # defined already
    {"name": "Tracker"},
    {"name": "a" * 41},
    {"name": "x/y"},
    {"url": "http://h/path"},
    {"url": "file:///etc"},
    {"path_prefix": "api/"},
    {"path_prefix": "/api"},
    {"path_prefix": "/a/../"},
    {"path_prefix": "/*/"},
    {"path_prefix": "/a/**/"},
    {"description": ""},
    {"auth_header": "X Y"},
    {"auth_header": "X" * 101},
    {"url": "http://" + "h" * 100},
    {"path_prefix": "/" + "a" * 100 + "/"},
    {"description": "d" * 201},
    {"description": "fine\x1b[2J"},
    {"description": "two  spaces"},
    {"url": "http://h\x1bc:80"},
    {"url": "http://h\x07x"},
    {"url": "http://h‮:80"},
    {"reason": None},
    {"token": "secret"},
])
async def test_invalid_resource_proposals(setup, service, change):
    client, user = setup.session("p")
    args = {name: value for name, value in proposal(**change).items() if value is not None}
    async with client:
        result = (await client.call_tool("add_resource", args)).structured_content
    assert result["outcome"] == "bad_request" and result["message"]
    assert user.prompts == [] and not setup.path("project").exists()


async def test_a_name_defined_while_waiting_ends_the_proposal(setup, service):
    client, user = setup.session()
    async with client:
        task = asyncio.ensure_future(add_resource(client))
        await wait_for(lambda: user.current)
        setup.write("project", {"resources": {"tracker": setup.resource()}})
        user.broker.recheck()
        result = await task
    assert result["outcome"] == "broker_fail" and result["reason"] == "resource_changed"
