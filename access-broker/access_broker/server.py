"""The broker as an MCP server: the tools and their schemas."""
import json

import jsonschema
from mcp import types
from mcp.server.lowlevel import Server

from .broker import Broker
from .rules import METHODS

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

ADD_RESOURCE_RULE = types.Tool(
    name="add_resource_rule",
    description="Ask the user to add a rule for a resource; the call waits for the answer. "
                "Returns {outcome: added | user_denied | correction_needed | "
                "resource_not_found | bad_request | broker_fail, ...}.",
    input_schema={
        "type": "object",
        "properties": {
            "resource": {"type": "string", "description": "The resource's name, e.g. planka"},
            "methods": {"type": "array", "minItems": 1, "uniqueItems": True,
                        "items": {"type": "string", "enum": [*METHODS, "*"]},
                        "description": "The methods the rule covers, e.g. [\"GET\", \"POST\"]; "
                                       "[\"*\"] for any"},
            "path": {"type": "string",
                     "description": "The path pattern: * is one segment and a final ** any "
                                    "rest, e.g. /api/cards/*"},
            "reason": {"type": "string",
                       "description": "One sentence on what the rule is for; the user sees it"},
        },
        "required": ["resource", "methods", "path", "reason"],
        "additionalProperties": False,
    })

LIST_RESOURCES = types.Tool(
    name="list_resources",
    description="The resources and, for each, the rules in effect: pattern, kind (allow, ask "
                "or deny) and scope (project or global). Returns {outcome: done | "
                "resource_not_found | bad_request | broker_fail, ...}.",
    input_schema={
        "type": "object",
        "properties": {"resource": {"type": "string",
                                    "description": "Only this resource; without it, all"}},
        "additionalProperties": False,
    })

ADD_RESOURCE = types.Tool(
    name="add_resource",
    description="Ask the user to add a resource (an HTTP service); the call waits for the "
                "answer. Its token, if it needs one, the user puts in themselves. Returns "
                "{outcome: added | user_denied | correction_needed | bad_request | broker_fail, "
                "...}.",
    input_schema={
        "type": "object",
        "properties": {
            "name": {"type": "string",
                     "description": "Its name: a small letter, then up to 39 small letters, "
                                    "digits, - and _, e.g. grafana"},
            "description": {"type": "string",
                            "description": "What it is, in a sentence (at most 200 "
                                           "characters)"},
            "url": {"type": "string",
                    "description": "Its address: http(s)://host[:port], nothing more"},
            "path_prefix": {"type": "string",
                            "description": "The paths of its calls lie under this, e.g. /api/ "
                                           "(starts and ends with /)"},
            "auth_header": {"type": "string",
                            "description": "The header that carries its token, e.g. "
                                           "Authorization; left out when it needs none"},
            "reason": {"type": "string",
                       "description": "One sentence on what it is needed for; the user sees it"},
        },
        "required": ["name", "description", "url", "path_prefix", "reason"],
        "additionalProperties": False,
    })

# The tools by name, with what runs them
TOOLS = {ACCESS_RESOURCE.name: (ACCESS_RESOURCE, Broker.access_resource),
         ADD_RESOURCE_RULE.name: (ADD_RESOURCE_RULE, Broker.add_resource_rule),
         ADD_RESOURCE.name: (ADD_RESOURCE, Broker.add_resource),
         LIST_RESOURCES.name: (LIST_RESOURCES, Broker.list_resources)}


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
