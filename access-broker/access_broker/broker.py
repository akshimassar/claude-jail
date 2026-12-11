"""The decision on each request, the requests waiting for the user's answer, and the answers."""
import asyncio
import itertools
import os
import re
import secrets
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .curl import CallFailed, perform
from .rules import Call, Pattern, Rule, deciding
from .settings import (SECRET_MAX, ResourceExists, ResourceGone, Settings, SettingsError,
                       SettingsStore, one_line)

# A response body longer than this goes to a file
BODY_INLINE_MAX = 20000
# The response files: in the files directory, named this and a random part
BODY_FILE_PREFIX, BODY_FILE_SUFFIX = "access-broker-", ".body"
# The keys that save and decline on a prompt that takes a text
ENTER, ESC = "Enter", "Esc"
DENY = ("x", "deny", ("end", "user_denied"))
CORRECTION = ("c", "correction needed", ("end", "correction_needed"))
# The answers to a prompt, by what it asks, as it lists them: rows of (key, label, effect).
# The effect is ("call",): the call is made; ("end", outcome): the request ends with that
# outcome; ("define", scope): the resource is added to the file of scope (asking for its
# secret first, when it takes one); ("rules", scope): the rule set is written to the file of
# scope; ("update",): the resource's settings are changed; ("secret",): the text typed is
# its secret
ANSWERS = {
    # a call an ask rule decides on
    "call": [[("a", "allow this once", ("call",)), DENY]],
    # a resource the agent proposes
    "resource": [[("p", "add to this project (workdir)", ("define", "project"))],
                 [("g", "add globally", ("define", "global"))],
                 [DENY, CORRECTION]],
    # a new rule set of a resource
    "rules": [[("p", "set for this project (workdir)", ("rules", "project"))],
              [("g", "set globally", ("rules", "global"))],
              [DENY, CORRECTION]],
    # new settings of a resource
    "update": [[("a", "apply the change", ("update",))], [DENY, CORRECTION]],
    # a resource's secret, typed by the user
    "secret": [[(ENTER, "save", ("secret",)), (ESC, "decline", ("end", "user_denied"))]],
}
# A resource's name, as the agent may propose it
NAME_RE = re.compile(r"[a-z][a-z0-9_-]{0,39}")
# How long a description (a resource's, a rule's) and a secret's instructions can be, and
# each of a resource's other settings
TEXT_MAX, FIELD_MAX = 2000, 100
# How many rows of a description, and of the text before it, the prompt shows at most
DESCRIPTION_ROWS, BEFORE_ROWS = 10, 2
# How much of the agent's reason for a call the prompt carries
REASON_MAX = 300
# How long a call's path and a pattern can be: the prompt shows them whole
SHOWN_WHOLE_MAX = 300
# How many rules a resource's set can have
RULES_MAX = 100
# A resource's settings as the prompt names them
SETTING_LABELS = {"type": "Type", "description": "Description", "url": "Address",
                  "auth": "Auth", "secret_instructions": "Secret from"}


def question(prompt: dict | None):
    """What of *prompt* an answer is about: not the count or the texts that may be cut."""
    return prompt and (prompt["id"], [f for f in prompt["fields"] if f["whole"]],
                       prompt["answers"])


def plain_text(text: str) -> str:
    """*text* as text only, safe to show: control and formatting characters (escape
    sequences, line breaks, direction overrides) become spaces, runs of spaces one."""
    safe = "".join(" " if unicodedata.category(c)[0] in "CZ" else c for c in text)
    return " ".join(safe.split())


def failed(outcome: str, reason: str, message: str) -> dict:
    """The result of a request the broker ("broker_fail") or the service ("service_fail")
    failed: *reason* says which way (SPEC.md), *message* more."""
    return {"outcome": outcome, "reason": reason, "message": message}


def auth_text(auth: dict | None) -> str:
    """A resource's auth setting as the prompt shows it."""
    return f"{auth['header']}: {auth['value']}" if auth else "none"


class Refused(Exception):
    """The request ends before anything is asked or called: its result."""

    def __init__(self, outcome: str, message: str, **more):
        super().__init__(message)
        self.result = {"outcome": outcome, "message": message, **more}


@dataclass
class Waiting:
    """A request waiting for the user's answer."""
    id: int
    asking: str                 # what it asks the user (a key of ANSWERS)
    resource: str
    # Resolved with what becomes of the request: (an outcome, its detail or None)
    verdict: asyncio.Future
    call: Call | None = None    # the call to make, when it asks about one
    pattern: Pattern | None = None  # the pattern of the ask rule that decides on the call
    reason: str = ""            # the agent's, for a call
    proposal: dict | None = None  # the resource's settings, when it proposes them
    rules: tuple[Rule, ...] | None = None  # the rule set, when it proposes one
    adding_to: str | None = None  # the scope a proposed resource goes to, once its secret is in


class Broker:
    """One launcher's broker.

    *on_prompt* is called with the prompt for the user, which is about the request at the
    front of those waiting: again whenever any of it changes, and with None when no request
    waits any more. The prompt says what to show and which answers there are, not how:
      {"id": its number, a new one for each request (so an answer is never taken for a
             question the user did not see),
       "title": what is asked, as a question (naming the resource, where there is one),
       "waiting": how many requests wait, this one included,
       "fields": [{"label", "text" or "table" (rows of cells), "whole": whether the user has
                   to see it whole to answer (else it can be cut), "rows": at most how many
                   rows it is cut to, if not the box's own}],
       "entry": the label of the text the user types, when the prompt takes one (the answer
                ENTER comes with it),
       "answers": rows of {"key": one small letter, or ENTER or ESC, "label"}}
    All its texts are safe to show: no control characters. The answer, one of the keys, comes
    back through answer().
    """

    def __init__(self, global_file: Path, directory: Path, files_dir: Path,
                 on_prompt: Callable[[dict | None], None]):
        self.files_dir = Path(files_dir)
        self.store = SettingsStore(global_file, directory)
        self.on_prompt = on_prompt
        self.waiting: list[Waiting] = []
        self.shown = None                  # the prompt last given to on_prompt
        self.settings = None               # the settings last read
        self.ids = itertools.count(1)      # of the requests
        self.saved: list[Path] = []        # the response files made

    # --- the tools ------------------------------------------------------------

    async def access_resource(self, resource: str, method: str, path: str, reason: str,
                              query: dict | None = None, body=None,
                              to_file: bool = False) -> dict:
        """The tool access_resource: its result, as SPEC.md gives it ({"outcome": ...})."""
        try:
            target = self._resource(resource)
            if len(path) > SHOWN_WHOLE_MAX:
                raise Refused("bad_request", f"a path longer than {SHOWN_WHOLE_MAX} characters")
            try:
                call = Call.parse(method, path)
            except ValueError as e:
                raise Refused("bad_request", str(e)) from None
            _check_secret(target)
        except Refused as e:
            return e.result
        outcome, detail = self._decided(deciding(target.rules, call), target.rules)
        if outcome == "ask":
            outcome, detail = await self._ask(Waiting(
                next(self.ids), "call", resource, self._future(), call=call,
                pattern=detail.pattern, reason=plain_text(reason)[:REASON_MAX]))
            if outcome == "call":  # as the resource is defined now, after the wait
                try:
                    target = self._resource(resource)
                except Refused as e:
                    if e.result["outcome"] == "broker_fail":  # the settings cannot be read
                        return e.result
                    target = None
                if target is None or (target.auth and not target.secret):
                    return failed("broker_fail", "resource_changed",
                                  f"the resource {resource!r} has changed while the user was "
                                  "asked")
        if outcome != "call":
            return self._ended(outcome, detail)
        try:
            response = await perform(target, call, query, body)
        except CallFailed as e:
            return failed("broker_fail" if e.reason == "curl_not_run" else "service_fail",
                          e.reason, str(e))
        result = {"outcome": "done", "status": response.status}
        text = response.body.decode(errors="replace")
        if to_file or len(text) > BODY_INLINE_MAX:
            try:
                result["body_file"] = str(self._save(response.body))
            except OSError as e:
                return failed("broker_fail", "file_not_saved",
                              f"the response could not be saved to a file: {e.strerror}")
        else:
            result["body"] = text
        return result

    async def add_resource(self, name: str, resource: dict) -> dict:
        """The tool add_resource: its result, as SPEC.md gives it ({"outcome": ...})."""
        try:
            settings = self._load()
            if not NAME_RE.fullmatch(name):
                raise Refused("bad_request", f"the name {name!r} is not a small letter, then up "
                                             "to 39 small letters, digits, - and _")
            if name in settings.resources:
                raise Refused("bad_request", f"the resource {name} is defined already")
            if name in settings.leftover:
                raise Refused("bad_request", f"this project's settings have a rule set under the "
                                             f"name {name}: the user removes it first (a "
                                             "resource is added with no rules)")
            self._check_settings(name, resource)
        except Refused as e:
            return e.result
        return self._ended(*await self._ask(Waiting(next(self.ids), "resource", name,
                                                    self._future(), proposal=resource)))

    async def update_resource(self, name: str, resource: dict) -> dict:
        """The tool update_resource: its result, as SPEC.md gives it ({"outcome": ...})."""
        try:
            target = self._resource(name)
            self._check_settings(name, resource)
            if resource == target.settings():
                raise Refused("bad_request", "these are its settings already")
        except Refused as e:
            return e.result
        return self._ended(*await self._ask(Waiting(next(self.ids), "update", name,
                                                    self._future(), proposal=resource)))

    async def set_resource_rules(self, resource: str, rules: list[dict]) -> dict:
        """The tool set_resource_rules: its result, as SPEC.md gives it ({"outcome": ...})."""
        try:
            target = self._resource(resource)
            if len(rules) > RULES_MAX:
                raise Refused("bad_request", f"more than {RULES_MAX} rules")
            asked = {}
            for n, rule in enumerate(rules, 1):
                if len(rule["path"]) > SHOWN_WHOLE_MAX:
                    raise Refused("bad_request", f"rule {n}: a path longer than "
                                                 f"{SHOWN_WHOLE_MAX} characters")
                try:
                    pattern = Pattern.of(rule["methods"], rule["path"])
                except ValueError as e:
                    raise Refused("bad_request", f"rule {n}: {e}") from None
                problem = _text_problem(rule["description"], TEXT_MAX)
                if not rule["description"] and Rule(pattern, rule["kind"], "") in target.rules:
                    problem = None  # one without a description, given back as it is
                if problem:
                    raise Refused("bad_request", f"rule {n}: the description {problem}")
                if pattern in asked:
                    raise Refused("bad_request", f"rule {n}: the same methods and path as "
                                                 "another rule")
                asked[pattern] = Rule(pattern, rule["kind"], rule["description"])
            if set(asked.values()) == set(target.rules):
                raise Refused("bad_request", "these are its rules already")
        except Refused as e:
            return e.result
        return self._ended(*await self._ask(Waiting(next(self.ids), "rules", resource,
                                                    self._future(),
                                                    rules=tuple(asked.values()))))

    async def request_resource_secret(self, resource: str) -> dict:
        """The tool request_resource_secret: its result, as SPEC.md gives it
        ({"outcome": ...})."""
        try:
            target = self._resource(resource)
            if not target.auth:
                raise Refused("bad_request", f"the resource {resource} takes no secret (it has "
                                             "no auth)")
        except Refused as e:
            return e.result
        return self._ended(*await self._ask(Waiting(next(self.ids), "secret", resource,
                                                    self._future())))

    async def list_resources(self, resource: str | None = None) -> dict:
        """The tool list_resources: its result, as SPEC.md gives it ({"outcome": "done",
        "resources": [...]} or another outcome)."""
        try:
            settings = self._load()
        except Refused as e:
            return e.result
        if resource is not None and resource not in settings.resources:
            return {"outcome": "resource_not_found", "message": f"no resource {resource!r}"}
        return {"outcome": "done", "resources": [
            {"name": r.name, "defined": r.scope, **r.settings(),
             **({"secret_set": bool(r.secret)} if r.auth else {}),
             "rules": [rule.as_dict() for rule in r.rules], "rules_from": r.rules_from}
            for r in settings.resources.values() if resource in (None, r.name)]}

    def _load(self) -> Settings:
        """The settings; Refused when they cannot be read."""
        try:
            return self.store.load()
        except SettingsError as e:
            raise Refused("broker_fail", str(e), reason="settings_unreadable") from None

    def _resource(self, name: str):
        """The resource *name*; Refused when there is none or the settings cannot be read."""
        settings = self._load()
        if name not in settings.resources:
            raise Refused("resource_not_found", f"no resource {name!r}")
        return settings.resources[name]

    def _check_settings(self, name: str, resource: dict) -> None:
        """Refused when *resource*, settings the agent proposes for the resource *name*, are
        not to be asked about."""
        too_long = [f"{field} is longer than {FIELD_MAX} characters"
                    for field, value in (("url", resource["url"]),
                                         *(("auth's " + k, v)
                                           for k, v in resource.get("auth", {}).items()))
                    if len(value) > FIELD_MAX]
        if too_long:
            raise Refused("bad_request", ", ".join(too_long))
        for field in ("description", "secret_instructions"):
            problem = field in resource and _text_problem(resource[field], TEXT_MAX)
            if problem:
                raise Refused("bad_request", f"the {field} {problem}")
        if "auth" in resource and "secret_instructions" not in resource:
            raise Refused("bad_request", "it has auth without secret_instructions: how the user "
                                         "gets the secret")
        try:
            self.store.check_resource(name, resource)
        except SettingsError as e:
            raise Refused("bad_request", str(e)) from None

    @staticmethod
    def _decided(rule: Rule | None, rules: tuple[Rule, ...]) -> tuple[str, object]:
        """What becomes of a call on which *rule* decides (None: no rule covers it), among
        the resource's *rules*: ("call", None), ("ask", the rule), or an outcome with its
        detail."""
        if rule is None:
            return "rule_not_found", rules
        if rule.kind == "deny":
            return "rule_denied", f"the rule {rule.pattern} denies it"
        return ("call" if rule.kind == "allow" else "ask"), rule

    @staticmethod
    def _ended(outcome: str, detail) -> dict:
        """The result of a request that ends with *outcome* and its *detail*."""
        if outcome == "rule_not_found":
            return {"outcome": outcome, "rules": [r.as_dict() for r in detail],
                    "message": "no rule covers this call"}
        if outcome in ("added", "changed"):
            return {"outcome": outcome, **detail}
        if outcome == "broker_fail":
            return failed(outcome, *detail)
        return {"outcome": outcome, **({"message": detail} if detail else {})}

    def _save(self, body: bytes) -> Path:
        """*body* in a new file of its own in the files directory, which the sandbox can write
        too: made under a random name, and only when nothing is there (so not through a link
        put there)."""
        path = self.files_dir / f"{BODY_FILE_PREFIX}{secrets.token_hex(8)}{BODY_FILE_SUFFIX}"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        self.saved.append(path)
        with open(fd, "wb") as file:
            file.write(body)
        return path

    def remove_files(self) -> None:
        """Remove the response files made (a link put in place of one is removed, not
        followed)."""
        for path in self.saved:
            path.unlink(missing_ok=True)
        self.saved.clear()

    # --- the requests waiting for the user ------------------------------------------

    @staticmethod
    def _future() -> asyncio.Future:
        return asyncio.get_running_loop().create_future()

    async def _ask(self, entry: Waiting):
        """Wait for the user's answer on the request *entry*; what becomes of it
        (Waiting.verdict)."""
        self.waiting.append(entry)
        self._refresh()
        try:
            return await entry.verdict
        finally:  # answered, or the call was cancelled
            if entry in self.waiting:
                self.waiting.remove(entry)
                self._refresh()

    def _resolve(self, entry: Waiting, outcome: str, detail=None) -> None:
        self.waiting.remove(entry)
        if not entry.verdict.done():
            entry.verdict.set_result((outcome, detail))

    def _refresh(self) -> bool:
        """Look at the waiting requests under the settings as they are now: a call no ask
        rule decides on any more is done with as that rule says; then prompt for the first
        one left. Whether the settings could be read."""
        try:
            settings = self.settings = self.store.load()
        except SettingsError:
            settings = None  # the requests wait on, until it reads again (a file being saved)
        for entry in list(self.waiting if settings else []):
            if entry.asking == "resource" or entry.adding_to:
                if entry.resource in settings.resources:
                    self._resolve(entry, "broker_fail",
                                  ("resource_changed", f"the resource {entry.resource!r} has "
                                                       "been defined meanwhile"))
            elif entry.resource not in settings.resources:
                self._resolve(entry, "broker_fail",
                              ("resource_changed", f"the resource {entry.resource!r} is no "
                                                   "longer defined"))
            elif entry.call is not None:
                rules = settings.resources[entry.resource].rules
                outcome, detail = self._decided(deciding(rules, entry.call), rules)
                if outcome != "ask":
                    self._resolve(entry, outcome, detail)
                else:
                    entry.pattern = detail.pattern
            elif entry.asking == "secret" and not settings.resources[entry.resource].auth:
                self._resolve(entry, "broker_fail",
                              ("resource_changed", f"the resource {entry.resource!r} takes "
                                                   "no secret any more"))
        prompt = None
        known = settings or self.settings  # as last read, when they cannot be read now
        if self.waiting and known:
            prompt = self._prompt(self.waiting[0], known)
        if prompt != self.shown:
            self.shown = prompt
            self.on_prompt(prompt)
        return settings is not None

    def _prompt(self, entry: Waiting, settings: Settings) -> dict:
        """The prompt (see Broker) for the request *entry*, under *settings*."""
        target = settings.resources.get(entry.resource)
        resource = plain_text(entry.resource)
        answers = ANSWERS[entry.asking]
        more = {}
        if entry.asking == "call":
            title = f"Allow a call to {resource}?"
            rules = target.rules if target else ()
            asked = [{"label": "Call", "text": str(entry.call), "whole": True},
                     {"label": "Rule", "text": f"{entry.pattern}: ask each time",
                      "whole": True},
                     {"label": "Reason", "text": entry.reason, "whole": False},
                     {"label": "Rules", "whole": False,
                      **({"table": [[str(r.pattern), r.kind] for r in rules]} if rules
                         else {"text": "none"})}]
        elif entry.asking == "resource":
            title = "Add a resource?"
            asked = [{"label": "Name", "text": resource, "whole": True},
                     *_setting_fields(entry.proposal)]
        elif entry.asking == "update":
            title = f"Change the resource {resource}?"
            asked = _change_fields(target.settings() if target else {}, entry.proposal)
        elif entry.asking == "rules":
            title = f"Change the rules for {resource}?"
            own = target and target.rules_from == "project"
            asked = [{"label": "Rules now", "whole": True,
                      "text": "this project's own set" if own else "the global set"},
                     *_rule_changes(target.rules if target else (), entry.rules)]
            if not target or target.scope == "project" or own:
                answers = [row for row in answers if row[0][0] != "g"]  # no global set to set
        else:
            title = f"Secret for {resource}"
            settings_ = entry.proposal or (target.settings() if target else {})
            scope = entry.adding_to or (target.scope if target else "global")
            asked = [{"label": "Auth", "text": auth_text(settings_.get("auth")), "whole": True}]
            if settings_.get("secret_instructions"):
                asked.append({"label": "How to get", "whole": False, "rows": DESCRIPTION_ROWS,
                              "text": settings_["secret_instructions"]})
            asked.append({"label": "Goes to", "whole": True,
                          "text": "this project's settings" if scope == "project"
                          else "the global settings"})
            more = {"entry": "Secret"}
        return {
            "id": entry.id, "title": title,
            "waiting": len(self.waiting),
            "fields": asked, **more,
            "answers": [[{"key": key, "label": label} for key, label, _ in row]
                        for row in answers]}

    def recheck(self) -> None:
        """The settings may have changed (the user edits a file, another launcher's answer
        changes them): the waiting requests and the prompt follow them."""
        if self.waiting or self.shown:  # else nothing follows them
            self._refresh()

    def answer(self, prompt_id: int, key: str, text: str | None = None) -> None:
        """The user's answer *key* to the prompt *prompt_id*, with the *text* typed for
        ENTER. Ignored when that prompt is not the one shown, or the key is no answer to
        it."""
        seen = self.shown
        if not self._refresh():  # the settings may have changed under the prompt
            return  # nor can they be read now (a file being saved): the request waits on
        if question(self.shown) != question(seen):
            return  # the user answered what is no longer asked; the new prompt is up now
        if not self.shown or self.shown["id"] != prompt_id \
                or not self.waiting or self.waiting[0].id != prompt_id:
            return
        front = self.waiting[0]
        offered = {answer["key"] for row in self.shown["answers"] for answer in row}
        effects = {k: effect for row in ANSWERS[front.asking] for k, _, effect in row}
        if key not in offered:
            return
        action, *details = effects[key]
        if action == "end":
            self._resolve(front, *details)
        elif action == "call":
            self._resolve(front, "call")
        elif action == "define" and "auth" in front.proposal:
            front.asking, front.adding_to = "secret", details[0]  # the secret first
        elif action == "define":
            self._write(front, "added", {"name": front.resource, "scope": details[0]},
                        self.store.add_resource, details[0], front.resource, front.proposal)
        elif action == "secret":
            secret = (text or "").strip()
            if not secret or not one_line(secret) or len(secret) > SECRET_MAX:
                return  # no answer: the prompt stays
            if front.adding_to:
                self._write(front, "added", {"name": front.resource, "scope": front.adding_to},
                            self.store.add_resource, front.adding_to, front.resource,
                            {**front.proposal, "secret": secret})
            else:
                target = self.settings.resources[front.resource]
                self._write(front, "changed", {"name": front.resource, "secret_set": True},
                            self.store.set_secret, target.scope, front.resource, secret)
        elif action == "update":
            target = self.settings.resources[front.resource]
            self._write(front, "changed", {"name": front.resource},
                        self.store.update_resource, target.scope, front.resource,
                        front.proposal)
        else:
            (scope,) = details
            self._write(front, "changed", {"name": front.resource, "rules_from": scope},
                        self.store.set_rules, scope, front.resource,
                        [rule.as_dict() for rule in front.rules])
        self._refresh()

    def _write(self, entry: Waiting, outcome: str, detail: dict, write, *args) -> None:
        """Call *write* with *args*, then end the request *entry* with *outcome* and *detail*,
        or with what made the write fail."""
        try:
            write(*args)
        except (ResourceExists, ResourceGone) as e:  # by someone else, just now
            self._resolve(entry, "broker_fail", ("resource_changed", str(e)))
        except SettingsError as e:
            self._resolve(entry, "broker_fail", ("settings_not_written", str(e)))
        else:
            self._resolve(entry, outcome, detail)


def _text_problem(text: str, limit: int) -> str | None:
    """What is wrong with *text*, a description the prompt shows: None when nothing."""
    if not text.strip():
        return "is empty"
    if len(text) > limit:
        return f"is longer than {limit} characters"
    if plain_text(text) != text:  # shown, and stored, as proposed
        return "has control characters, line breaks or runs of spaces"
    return None


def _setting_fields(settings: dict) -> list[dict]:
    """The prompt's fields that show a resource's *settings*."""
    fields = [{"label": "Description", "text": settings["description"], "whole": False,
               "rows": DESCRIPTION_ROWS},
              {"label": "Address", "text": settings["url"], "whole": True},
              {"label": "Auth", "text": auth_text(settings.get("auth")), "whole": True}]
    if "secret_instructions" in settings:
        fields.append({"label": "Secret from", "text": settings["secret_instructions"],
                       "whole": False, "rows": DESCRIPTION_ROWS})
    return fields


def _change_fields(before: dict, after: dict) -> list[dict]:
    """The prompt's fields that show what changes from the settings *before* to *after*:
    each setting that changes, as it will be and as it was."""
    fields = []
    for name, label in SETTING_LABELS.items():
        old, new = before.get(name), after.get(name)
        if name == "type":
            old, new = old or "http", new or "http"
        if old == new:
            continue
        if name == "auth":
            old, new = (auth_text(v) if v else None for v in (old, new))
        long = name in ("description", "secret_instructions")
        fields += [{"label": label, "text": new if new is not None else "(none)",
                    "whole": not long, **({"rows": DESCRIPTION_ROWS} if long else {})},
                   {"label": "  was", "text": old if old is not None else "(none)",
                    "whole": False, "rows": BEFORE_ROWS}]
    return fields or [{"label": "Changes", "text": "none: the settings are so already",
                       "whole": True}]


def _rule_changes(before: tuple[Rule, ...], after: tuple[Rule, ...]) -> list[dict]:
    """The prompt's fields that show what changes from the rule set *before* to *after*: the
    rules added, changed and removed, each with its description."""
    old = {rule.pattern: rule for rule in before}
    new = {rule.pattern: rule for rule in after}
    fields = []

    def rule_fields(label, rule, kind):
        return [{"label": label, "text": f"{kind}  {rule.pattern}", "whole": True},
                {"label": "", "text": rule.description or "(no description)", "whole": False}]
    for pattern, rule in new.items():
        if pattern not in old:
            fields += rule_fields("Add", rule, rule.kind)
    for pattern, rule in new.items():
        if pattern in old and old[pattern] != rule:
            kind = (rule.kind if old[pattern].kind == rule.kind
                    else f"{old[pattern].kind} → {rule.kind}")
            fields += rule_fields("Change", rule, kind)
    for pattern, rule in old.items():
        if pattern not in new:
            fields += rule_fields("Remove", rule, rule.kind)
    return fields or [{"label": "Changes", "text": "none: the rules are so already",
                       "whole": True}]


def _check_secret(resource) -> None:
    """Refused when *resource* takes a secret that is not set yet."""
    if resource.auth and not resource.secret:
        raise Refused("broker_fail", f"the secret of {resource.name} is not set yet: "
                                     "request_resource_secret asks the user for it",
                      reason="secret_not_set")
