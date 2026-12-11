"""The decision on each request, the requests waiting for the user's answer, and the answers."""
import asyncio
import itertools
import os
import secrets
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .curl import CallFailed, perform
from .rules import Call, Pattern, Rule, deciding
from .settings import SettingsError, SettingsStore

# A response body longer than this goes to a file
BODY_INLINE_MAX = 20000
# The response files: in the files directory, named this and a random part
BODY_FILE_PREFIX, BODY_FILE_SUFFIX = "access-broker-", ".body"
# The answers to a prompt, by what it asks, as it lists them: rows of (key, label, effect).
# The effect is ("add", kind, scope): a rule of that kind is added in that scope for the
# pattern asked for; ("call",): the call is made; ("end", outcome): the request ends with that
# outcome
ANSWERS = {
    # a call an ask rule decides on
    "call": [[("a", "allow this once", ("call",)), ("x", "deny", ("end", "user_denied"))]],
    # a rule the agent asks for
    "rule": [[("p", "allow in this project (workdir)", ("add", "allow", "project"))],
             [("g", "allow globally", ("add", "allow", "global")),
              ("a", "ask each time", ("add", "ask", "global"))],
             [("x", "deny", ("end", "user_denied")),
              ("c", "correction needed", ("end", "correction_needed"))]],
}
# How much of the agent's reason the prompt carries
REASON_MAX = 300
# How long a call's path and a pattern can be: the prompt shows them whole
SHOWN_WHOLE_MAX = 300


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
    call: Call | None           # the call to make, when it asks about one
    pattern: Pattern            # the pattern of the ask rule that decides on the call, or of
                                # the rule asked for
    reason: str
    # Resolved with what becomes of the request: (an outcome, its detail or None)
    verdict: asyncio.Future


class Broker:
    """One launcher's broker.

    *on_prompt* is called with the prompt for the user, which is about the request at the
    front of those waiting: again whenever any of it changes, and with None when no request
    waits any more. The prompt says what to show and which answers there are, not how:
      {"id": its number, a new one for each request (so an answer is never taken for a
             question the user did not see),
       "title": what is asked, as a question naming the resource,
       "waiting": how many requests wait, this one included,
       "fields": [{"label", "text" or "table" (rows of cells), "whole": whether the user has
                   to see it whole to answer (else it can be cut)}],
       "answers": rows of {"key": one small letter, "label"}}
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
            target, settings = self._resource(resource)
            if len(path) > SHOWN_WHOLE_MAX:
                raise Refused("bad_request", f"a path longer than {SHOWN_WHOLE_MAX} characters")
            try:
                call = Call.parse(method, path)
            except ValueError as e:
                raise Refused("bad_request", str(e)) from None
            if not call.path.startswith(target.path_prefix):
                raise Refused("bad_request", f"the path is not under {target.path_prefix}")
            _check_token(target)
        except Refused as e:
            return e.result
        rules = settings.rules_of(resource)
        outcome, detail = self._decided(deciding(rules, call), rules)
        if outcome == "ask":
            outcome, detail = await self._ask("call", resource, call, detail.pattern, reason)
            if outcome == "call":  # as the resource is defined now, after the wait
                try:
                    target, _ = self._resource(resource)
                except Refused as e:
                    if e.result["outcome"] == "broker_fail":  # the settings cannot be read
                        return e.result
                    target = None
                if target is None or not call.path.startswith(target.path_prefix) \
                        or (target.auth and not target.auth[1]):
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

    async def add_resource_rule(self, resource: str, methods: list[str], path: str,
                                reason: str) -> dict:
        """The tool add_resource_rule: its result, as SPEC.md gives it ({"outcome": ...})."""
        try:
            target, _ = self._resource(resource)
            if len(path) > SHOWN_WHOLE_MAX:
                raise Refused("bad_request", f"a path longer than {SHOWN_WHOLE_MAX} characters")
            try:
                asked = Pattern.of(methods, path)
            except ValueError as e:
                raise Refused("bad_request", str(e)) from None
            if not asked.path.startswith(target.path_prefix):
                raise Refused("bad_request",
                              f"the pattern's path is not under {target.path_prefix}")
        except Refused as e:
            return e.result
        return self._ended(*await self._ask("rule", resource, None, asked, reason))

    async def list_resources(self, resource: str | None = None) -> dict:
        """The tool list_resources: its result, as SPEC.md gives it ({"outcome": "done",
        "resources": [{"name", "description", "defined", "rules"}]} or another outcome)."""
        try:
            settings = self.store.load()
        except SettingsError as e:
            return failed("broker_fail", "settings_unreadable", str(e))
        if resource is not None and resource not in settings.resources:
            return {"outcome": "resource_not_found", "message": f"no resource {resource!r}"}
        return {"outcome": "done", "resources": [
            {"name": r.name, "description": r.description, "defined": r.scope,
             "rules": [rule.as_dict() for rule in settings.rules_of(r.name)]}
            for r in settings.resources.values() if resource in (None, r.name)]}

    def _resource(self, name: str):
        """The resource *name* and the settings it is in; Refused when there is none or the
        settings cannot be read."""
        try:
            settings = self.store.load()
        except SettingsError as e:
            raise Refused("broker_fail", str(e), reason="settings_unreadable") from None
        if name not in settings.resources:
            raise Refused("resource_not_found", f"no resource {name!r}")
        return settings.resources[name], settings

    @staticmethod
    def _decided(rule: Rule | None, rules: list[Rule]) -> tuple[str, object]:
        """What becomes of a call on which *rule* decides (None: no rule covers it), among
        the resource's *rules*: ("call", None), ("ask", the rule), or an outcome with its
        detail."""
        if rule is None:
            return "rule_not_found", rules
        if rule.kind == "deny":
            return "rule_denied", f"the rule {rule.pattern} ({rule.scope}) denies it"
        return ("call" if rule.kind == "allow" else "ask"), rule

    @staticmethod
    def _ended(outcome: str, detail) -> dict:
        """The result of a request that ends with *outcome* and its *detail*."""
        if outcome == "rule_not_found":
            return {"outcome": outcome, "rules": [r.as_dict() for r in detail],
                    "message": "no rule covers this call"}
        if outcome == "added":
            return {"outcome": outcome, "rule": detail.as_dict()}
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

    async def _ask(self, asking: str, resource: str, call: Call | None, pattern: Pattern,
                   reason: str):
        """Wait for the user's answer on the request; what becomes of it (Waiting.verdict)."""
        entry = Waiting(next(self.ids), asking, resource, call, pattern,
                        plain_text(reason)[:REASON_MAX], asyncio.get_running_loop().create_future())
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
            if entry.resource not in settings.resources:
                self._resolve(entry, "broker_fail",
                              ("resource_changed", f"the resource {entry.resource!r} is no "
                                                   "longer defined"))
            elif entry.call is not None:
                rules = settings.rules_of(entry.resource)
                outcome, detail = self._decided(deciding(rules, entry.call), rules)
                if outcome != "ask":
                    self._resolve(entry, outcome, detail)
                else:
                    entry.pattern = detail.pattern
        prompt = None
        if self.waiting:
            front = self.waiting[0]
            known = settings or self.settings  # the rules last read, when they cannot be now
            prompt = self._prompt(front, known.rules_of(front.resource) if known else [])
        if prompt != self.shown:
            self.shown = prompt
            self.on_prompt(prompt)
        return settings is not None

    def _prompt(self, entry: Waiting, rules: list[Rule]) -> dict:
        """The prompt (see Broker) for the request *entry*, *rules* those of its resource."""
        in_effect = ({"table": [[str(r.pattern), f"{r.kind}, {r.scope}"] for r in rules]}
                     if rules else {"text": "none yet"})
        resource = plain_text(entry.resource)
        if entry.call is not None:
            title = f"Allow a call to {resource}?"
            asked = [{"label": "Call", "text": str(entry.call), "whole": True},
                     {"label": "Rule", "text": f"{entry.pattern}: ask each time", "whole": True}]
        else:
            title = f"Add a rule for {resource}?"
            methods = entry.pattern.method_text
            asked = [{"label": "Methods", "text": "any" if methods == "*" else
                      methods.replace(",", ", "), "whole": True},
                     {"label": "Path", "text": entry.pattern.path, "whole": True}]
        return {
            "id": entry.id, "title": title,
            "waiting": len(self.waiting),
            "fields": [*asked,
                       {"label": "Reason", "text": entry.reason, "whole": False},
                       {"label": "Rules", **in_effect, "whole": False}],
            "answers": [[{"key": key, "label": label} for key, label, _ in row]
                        for row in ANSWERS[entry.asking]]}

    def recheck(self) -> None:
        """The settings may have changed (the user edits a file, another launcher's answer
        adds a rule): the waiting requests and the prompt follow them."""
        if self.waiting or self.shown:  # else nothing follows them
            self._refresh()

    def answer(self, prompt_id: int, key: str) -> None:
        """The user's answer *key* to the prompt *prompt_id*. Ignored when that prompt is not
        the one shown, or the key is no answer to it."""
        seen = self.shown
        if not self._refresh():  # the settings may have changed under the prompt
            return  # nor can they be read now (a file being saved): the request waits on
        if question(self.shown) != question(seen):
            return  # the user answered what is no longer asked; the new prompt is up now
        if not self.shown or self.shown["id"] != prompt_id \
                or not self.waiting or self.waiting[0].id != prompt_id:
            return
        front = self.waiting[0]
        effects = {k: effect for row in ANSWERS[front.asking] for k, _, effect in row}
        if key not in effects:
            return
        action, *details = effects[key]
        if action == "end":
            self._resolve(front, *details)
        elif action == "call":
            self._resolve(front, "call")
        else:
            kind, scope = details
            rule = Rule(front.pattern, kind, scope)
            try:
                self.store.add(front.resource, rule)
            except SettingsError as e:
                self._resolve(front, "broker_fail", ("settings_not_written", str(e)))
            else:
                self._resolve(front, "added", rule)
        self._refresh()


def _check_token(resource) -> None:
    """Refused when *resource* needs a token that is not set yet."""
    if resource.auth and not resource.auth[1]:
        raise Refused("broker_fail", f"the token of {resource.name} is not set yet: the user "
                                     "puts it into the settings", reason="token_not_set")
