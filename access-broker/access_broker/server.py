"""The broker as an MCP server: the tools and their schemas."""
import json

import jsonschema
from mcp import types
from mcp.server.lowlevel import Server

from .broker import Broker
from .rules import KINDS, METHODS

NAME = "access-broker"

ACCESS_RESOURCE = types.Tool(
    name="access_resource",
    description="Make one HTTP call to a resource, if the user's rules allow it; under an "
                "ask rule the user is asked, and the call waits for the answer. Returns "
                "{outcome: done | rule_not_found | resource_not_found | user_denied | "
                "rule_denied | bad_request | broker_fail | service_fail, ...}.",
    input_schema={
        "type": "object",
        "properties": {
            "resource": {"type": "string", "description": "The resource's name, e.g. planka"},
            "method": {"type": "string", "enum": list(METHODS)},
            "path": {"type": "string",
                     "description": "The path, e.g. /api/cards/123: no query string, no "
                                    "percent-encoding"},
            "reason": {"type": "string",
                       "description": "One sentence on what the call is for; the user sees it "
                                      "when asked"},
            "query": {"type": "object", "description": "The query parameters",
                      "additionalProperties": {"anyOf": [
                          {"type": ["string", "number", "boolean"]},
                          {"type": "array",
                           "items": {"type": ["string", "number", "boolean"]}}]}},
            "body": {"description": "The request body, sent as JSON"},
            "to_file": {"type": "boolean",
                        "description": "Give the response body as a file (body_file) "
                                       "whatever its length"},
        },
        "required": ["resource", "method", "path", "reason"],
        "additionalProperties": False,
    })

# A resource's settings, as the agent proposes them and sees them (list_resources)
SETTINGS_SCHEMA = {
    "type": "object",
    "properties": {
        "type": {"const": "http", "description": "The kind of access: \"http\" only so far"},
        "description": {"type": "string",
                        "description": "What it is and what it is there for, as plain text on "
                                       "one line (at most 2000 characters)"},
        "url": {"type": "string",
                "description": "Its address: http(s)://host[:port], nothing more"},
        "auth": {"type": "object",
                 "description": "The header that carries its secret, if it takes one",
                 "properties": {
                     "header": {"type": "string", "description": "e.g. X-Api-Key"},
                     "value": {"type": "string",
                               "description": "The header's text, with {secret} where the "
                                              "secret goes, e.g. \"Bearer {secret}\""}},
                 "required": ["header", "value"], "additionalProperties": False},
        "secret_instructions": {"type": "string",
                                "description": "How the user gets the secret (needed with "
                                               "auth), as plain text on one line"},
    },
    "required": ["type", "description", "url"],
    "additionalProperties": False,
}

RULE_SCHEMA = {
    "type": "object",
    "properties": {
        "methods": {"type": "array", "minItems": 1, "uniqueItems": True,
                    "items": {"type": "string", "enum": [*METHODS, "*"]},
                    "description": "The methods it covers, e.g. [\"GET\", \"POST\"]; [\"*\"] "
                                   "for any"},
        "path": {"type": "string",
                 "description": "The path pattern: * is one segment and a final ** any rest, "
                                "e.g. /api/cards/*"},
        "kind": {"type": "string", "enum": list(KINDS),
                 "description": "allow (made without asking), ask (the user is asked about "
                                "each call) or deny"},
        "description": {"type": "string",
                        "description": "What the rule is there for, as plain text on one line"},
    },
    "required": ["methods", "path", "kind", "description"],
    "additionalProperties": False,
}

SET_RESOURCE_RULES = types.Tool(
    name="set_resource_rules",
    description="Ask the user to make this the resource's whole rule set, in place of the one "
                "in effect (list_resources gives it): the user sees what changes, and sets it "
                "for this project or globally. The call waits for the answer. Returns "
                "{outcome: changed | user_denied | correction_needed | resource_not_found | "
                "bad_request | broker_fail, ...}.",
    input_schema={
        "type": "object",
        "properties": {
            "resource": {"type": "string", "description": "The resource's name, e.g. planka"},
            "rules": {"type": "array", "items": RULE_SCHEMA},
        },
        "required": ["resource", "rules"],
        "additionalProperties": False,
    })

LIST_RESOURCES = types.Tool(
    name="list_resources",
    description="The resources: each one's settings (as add_resource takes them), whether its "
                "secret is set, and its rule set in effect, the global one or this project's "
                "own (rules_from). Returns {outcome: done | resource_not_found | bad_request | "
                "broker_fail, ...}.",
    input_schema={
        "type": "object",
        "properties": {"resource": {"type": "string",
                                    "description": "Only this resource; without it, all"}},
        "additionalProperties": False,
    })

ADD_RESOURCE = types.Tool(
    name="add_resource",
    description="Ask the user to add a resource (an HTTP service), with no rules; with auth, the "
                "user then types its secret in. The call waits for the answer. Returns "
                "{outcome: added | user_denied | correction_needed | bad_request | broker_fail, "
                "...}.",
    input_schema={
        "type": "object",
        "properties": {
            "name": {"type": "string",
                     "description": "Its name: a small letter, then up to 39 small letters, "
                                    "digits, - and _, e.g. grafana"},
            "resource": SETTINGS_SCHEMA,
        },
        "required": ["name", "resource"],
        "additionalProperties": False,
    })

UPDATE_RESOURCE = types.Tool(
    name="update_resource",
    description="Ask the user to change a resource's settings: the new ones whole, as "
                "add_resource takes them; its secret and rules stay. The call waits for the "
                "answer. Returns {outcome: changed | user_denied | correction_needed | "
                "resource_not_found | bad_request | broker_fail, ...}.",
    input_schema={
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "The resource's name, e.g. planka"},
            "resource": SETTINGS_SCHEMA,
        },
        "required": ["name", "resource"],
        "additionalProperties": False,
    })

REQUEST_RESOURCE_SECRET = types.Tool(
    name="request_resource_secret",
    description="Ask the user to type in a new secret for a resource (one with auth), as its "
                "secret_instructions say. The call waits for the answer. Returns {outcome: "
                "changed | user_denied | resource_not_found | bad_request | broker_fail, ...}.",
    input_schema={
        "type": "object",
        "properties": {
            "resource": {"type": "string", "description": "The resource's name, e.g. planka"},
        },
        "required": ["resource"],
        "additionalProperties": False,
    })

# The tools by name, with what runs them
TOOLS = {tool.name: (tool, run) for tool, run in (
    (ACCESS_RESOURCE, Broker.access_resource),
    (LIST_RESOURCES, Broker.list_resources),
    (ADD_RESOURCE, Broker.add_resource),
    (UPDATE_RESOURCE, Broker.update_resource),
    (SET_RESOURCE_RULES, Broker.set_resource_rules),
    (REQUEST_RESOURCE_SECRET, Broker.request_resource_secret))}


def _result(data: dict) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(data, ensure_ascii=False))],
        structured_content=data)


def make_server(broker: Broker) -> Server:
    """The MCP server whose tools are *broker*'s."""

    async def list_tools(ctx, params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[tool for tool, _ in TOOLS.values()])

    async def call_tool(ctx, params) -> types.CallToolResult:
        if params.name not in TOOLS:
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=f"no tool {params.name!r}")],
                is_error=True)
        tool, run = TOOLS[params.name]
        arguments = params.arguments or {}
        problem = jsonschema.exceptions.best_match(
            jsonschema.Draft202012Validator(tool.input_schema).iter_errors(arguments))
        if problem:
            return _result({"outcome": "bad_request", "message": problem.message})
        return _result(await run(broker, **arguments))

    return Server(NAME, version="1", on_list_tools=list_tools, on_call_tool=call_tool)
