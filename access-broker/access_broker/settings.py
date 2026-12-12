"""The settings: the global file (~/.claude-code/broker/global.json) and the project's own
(~/.claude-code/broker/projects/<the project's path, / as _>.json). Each has one section,
"resources": what the broker gives access to, each with its secret and its rules. A project's
file may also hold a rule set of its own for a resource the global file defines, in place of
the global one. No sandbox sees either file."""
import fcntl
import json
import os
import re
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import urlsplit

from .rules import KINDS, Pattern, Rule

GLOBAL_FILE = Path.home() / ".claude-code" / "broker" / "global.json"
# The projects' files: in this directory next to the global file
PROJECTS_DIR = "projects"
# A header's name: an HTTP token
HEADER_NAME_RE = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")
# Where the secret goes in the auth header's value
SECRET_MARK = "{secret}"
# How long a secret can be (it goes to curl through a pipe, which holds far more)
SECRET_MAX = 4000
# A resource's settings, as the agent sees and proposes them (all but the secret and the
# rules); the required ones, then the others
REQUIRED, OPTIONAL = ("description", "url"), ("type", "auth", "secret_instructions")
# A rule's fields
RULE_FIELDS = ("methods", "path", "kind", "description")


def project_file(global_file: Path, directory: Path) -> Path:
    """The settings file of the project *directory*."""
    return Path(global_file).parent / PROJECTS_DIR / (str(directory).replace("/", "_") + ".json")


class SettingsError(Exception):
    """A settings file cannot be read as what it should hold, or not written, or the two
    files clash."""


class ResourceExists(SettingsError):
    """A resource to be added is defined already."""


class ResourceGone(SettingsError):
    """A resource to be changed is not defined (any more) where it was."""


@dataclass(frozen=True)
class Resource:
    """A service the broker gives access to, with the rules in effect for it."""
    name: str
    type: str           # the kind of access; "http" is the only one so far
    description: str
    url: str            # the service's address, without a path
    auth: tuple[str, str] | None  # the header that carries the secret: (name, value with
    #                               SECRET_MARK)
    secret_instructions: str | None  # how the user gets the secret
    secret: str | None  # None: not set
    scope: str          # the file that defines it: "global" or "project"
    rules: tuple[Rule, ...]
    rules_from: str     # the file its rules in effect are in: "global" or "project"

    def settings(self) -> dict:
        """Its settings, as the agent sees and proposes them."""
        return {"type": self.type, "description": self.description, "url": self.url,
                **({"auth": {"header": self.auth[0], "value": self.auth[1]}}
                   if self.auth else {}),
                **({"secret_instructions": self.secret_instructions}
                   if self.secret_instructions is not None else {})}

    def header(self) -> tuple[str, str] | None:
        """The header that carries the secret, with the secret in it; None without one."""
        return self.auth and (self.auth[0], self.auth[1].replace(SECRET_MARK, self.secret or ""))


@dataclass(frozen=True)
class Settings:
    """The settings in effect: the resources by name, and the names the project's file has a
    rule set for that no resource has (it has no effect)."""
    resources: dict[str, Resource]
    leftover: frozenset[str] = frozenset()


def _read_json(path: Path) -> dict:
    """What the settings file *path* holds; an empty object when it is missing or empty."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise SettingsError(f"{path}: {e.strerror}") from None
    except ValueError as e:
        raise SettingsError(f"{path}: {e}") from None
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except ValueError as e:
        raise SettingsError(f"{path}: {e}") from None
    if not isinstance(data, dict) or set(data) - {"resources"} \
            or not isinstance(data.get("resources", {}), dict):
        raise SettingsError(f"{path}: needs an object with \"resources\" only, an object")
    return data


def one_line(text: str) -> bool:
    """Whether *text* has no control characters (so no line breaks)."""
    return not any(unicodedata.category(c) == "Cc" for c in text)


def _rule_set(where: str, rules) -> tuple[Rule, ...]:
    """The rule set *rules*, as in the files; *where* names it for the errors."""
    if not isinstance(rules, list):
        raise SettingsError(f"{where}: rules: not a list")
    out = {}
    for n, rule in enumerate(rules, 1):
        at = f"{where}: rule {n}"
        if not isinstance(rule, dict) or set(rule) - set(RULE_FIELDS) \
                or not {"methods", "path", "kind"} <= set(rule):
            raise SettingsError(f"{at}: needs methods, path and kind, and may have a "
                                "description, nothing else")
        if rule["kind"] not in KINDS:
            raise SettingsError(f"{at}: the kind is not one of {', '.join(KINDS)}")
        description = rule.get("description", "")
        if not isinstance(description, str) or not one_line(description):
            raise SettingsError(f"{at}: the description is not a text on one line")
        if not isinstance(rule["methods"], list) or not isinstance(rule["path"], str):
            raise SettingsError(f"{at}: methods has to be a list and path a text")
        try:
            pattern = Pattern.of(rule["methods"], rule["path"])
        except ValueError as e:
            raise SettingsError(f"{at}: {e}") from None
        if pattern in out:  # e.g. ["GET", "POST"] and ["POST", "GET"]
            raise SettingsError(f"{at}: the same methods and path as another rule")
        out[pattern] = Rule(pattern, rule["kind"], description)
    return tuple(out.values())


def _resources(path: Path, data: dict, scope: str) -> tuple[dict, dict]:
    """The resources section of the file *path* (holding *data*): the resources it defines,
    by name, as (Resource with its own rules); and, in a project's file, the rule sets it has
    for resources it does not define, by name."""
    resources, overrides = {}, {}
    for name, entry in data.get("resources", {}).items():
        where = f"{path}: resource {name}"
        if not isinstance(entry, dict):
            raise SettingsError(f"{where}: not an object")
        if scope == "project" and set(entry) == {"rules"}:
            overrides[name] = _rule_set(where, entry["rules"])
            continue
        if not all(isinstance(entry.get(f), str) for f in REQUIRED):
            raise SettingsError(f"{where}: needs the texts {', '.join(REQUIRED)}")
        if set(entry) - {*REQUIRED, *OPTIONAL, "secret", "rules"}:
            raise SettingsError(f"{where}: has fields other than {', '.join(REQUIRED)}, "
                                f"{', '.join(OPTIONAL)}, secret and rules")
        if entry.get("type", "http") != "http":
            raise SettingsError(f"{where}: the type can only be \"http\"")
        if any(unicodedata.category(c)[0] in "CZ" for c in entry["url"]):
            raise SettingsError(f"{where}: url has a space or a control character")
        url = urlsplit(entry["url"])
        try:
            url.port  # a port that is no number is an error
        except ValueError:
            url = None
        if not url or url.scheme not in ("http", "https") or not url.hostname or url.username \
                or url.password or url.path not in ("", "/") or url.query or url.fragment:
            raise SettingsError(f"{where}: url has to be http(s)://host[:port] only")
        auth = entry.get("auth")
        if auth is not None:
            if not isinstance(auth, dict) or set(auth) != {"header", "value"} \
                    or not isinstance(auth["header"], str) \
                    or not HEADER_NAME_RE.fullmatch(auth["header"]) \
                    or not isinstance(auth["value"], str) or not one_line(auth["value"]) \
                    or auth["value"].count(SECRET_MARK) != 1:
                raise SettingsError(f"{where}: auth has to be {{\"header\": a header's name, "
                                    f"\"value\": its text on one line, with {SECRET_MARK} "
                                    "once, where the secret goes}")
            auth = (auth["header"], auth["value"])
        for field in ("secret_instructions", "secret"):
            if field in entry and not isinstance(entry[field], str):
                raise SettingsError(f"{where}: {field} is not a text")
        if not one_line(entry.get("secret", "")) or len(entry.get("secret", "")) > SECRET_MAX:
            raise SettingsError(f"{where}: the secret is not on one line of at most "
                                f"{SECRET_MAX} characters")
        resources[name] = Resource(
            name, "http", entry["description"], entry["url"].rstrip("/"), auth,
            entry.get("secret_instructions"), entry.get("secret") or None, scope,
            _rule_set(where, entry.get("rules", [])), scope)
    return resources, overrides


class SettingsStore:
    """The two settings files of one project: read anew each time, and written when the user
    approves a change."""

    def __init__(self, global_file: Path, directory: Path):
        self.files = {"global": Path(global_file),
                      "project": project_file(global_file, directory)}
        self.lock = self.files["global"].with_name(self.files["global"].name + ".lock")

    @contextmanager
    def _locked(self, how: int):
        """Hold the lock of the settings files: shared to read, exclusive to write (the
        brokers of other sessions read and write the same files)."""
        try:
            self.lock.parent.mkdir(parents=True, exist_ok=True)
            lock = open(self.lock, "a")
        except OSError:
            if how != fcntl.LOCK_SH:
                raise
            yield  # no lock to be had: then no broker can write either
            return
        with lock:
            fcntl.flock(lock, how)
            yield

    def load(self) -> Settings:
        """The settings in effect. A resource is defined in one of the files only; a rule set
        the project's file has for a global resource is its rule set in this project.
        SettingsError when a file cannot be read, or both define a resource of the same
        name."""
        try:
            with self._locked(fcntl.LOCK_SH):  # not halfway through a write
                data = {scope: _read_json(path) for scope, path in self.files.items()}
        except OSError as e:
            raise SettingsError(f"{self.lock}: {e.strerror}") from None
        resources, _ = _resources(self.files["global"], data["global"], "global")
        own, overrides = _resources(self.files["project"], data["project"], "project")
        for name, resource in own.items():
            if name in resources:
                raise SettingsError(f"the resource {name} is defined both in "
                                    f"{self.files['global']} and in {self.files['project']}")
            resources[name] = resource
        for name, rules in overrides.items():  # of a resource defined nowhere: no effect
            if name in resources:
                resources[name] = replace(resources[name], rules=rules, rules_from="project")
        return Settings(resources, frozenset(overrides) - set(resources))

    @staticmethod
    def check_resource(name: str, entry: dict) -> None:
        """SettingsError when the resource *name*, defined by *entry* (as in the files), would
        not read."""
        _resources(Path("the request"), {"resources": {name: entry}}, "global")

    def add_resource(self, scope: str, name: str, entry: dict) -> None:
        """Write the resource *name*, defined by *entry* (as in the files), to the file of
        *scope*. ResourceExists when either file has that name (a project's rule set of its
        own under it too: the resource is added with no rules); SettingsError when the write
        fails."""
        other = self.files["global" if scope == "project" else "project"]

        def change(data):
            if name in data.get("resources", {}) or name in _read_json(other).get(
                    "resources", {}):
                raise ResourceExists(f"the resource {name} is defined already, or this "
                                     "project's settings have a rule set under its name")
            data.setdefault("resources", {})[name] = entry
        self._change(scope, change)

    def update_resource(self, scope: str, name: str, settings: dict) -> None:
        """Make *settings* (as Resource.settings gives them) those of the resource *name*,
        defined in the file of *scope*; its secret and rules stay. ResourceGone when it is not
        defined there; SettingsError when the write fails."""
        def change(data):
            entry = self._defined(data, scope, name)
            data["resources"][name] = {**settings, **{f: entry[f] for f in ("secret", "rules")
                                                      if f in entry}}
        self._change(scope, change)

    def set_secret(self, scope: str, name: str, secret: str) -> None:
        """Make *secret* the secret of the resource *name*, defined in the file of *scope*.
        ResourceGone when it is not defined there; SettingsError when the write fails."""
        def change(data):
            self._defined(data, scope, name)["secret"] = secret
        self._change(scope, change)

    def set_rules(self, scope: str, name: str, rules: list[dict]) -> None:
        """Make *rules* (as in the files) the rule set of the resource *name* in the file of
        *scope*: in its entry, where that file defines it, else (a project's file, for a
        global resource) as the project's own set. ResourceGone when the resource is defined
        neither there nor, for a project's set, globally; SettingsError when the write
        fails."""
        def change(data):
            entries = data.setdefault("resources", {})
            entry = entries.get(name)
            if scope == "project" and (entry is None or set(entry) == {"rules"}):
                globals_ = _resources(self.files["global"], _read_json(self.files["global"]),
                                      "global")[0]
                if name not in globals_:
                    raise ResourceGone(f"the resource {name} is no longer defined")
                entries[name] = {"rules": rules}
            else:
                self._defined(data, scope, name)["rules"] = rules
        self._change(scope, change)

    @staticmethod
    def _defined(data: dict, scope: str, name: str) -> dict:
        """The entry that defines the resource *name* in *data*, a file of *scope*."""
        entry = data.get("resources", {}).get(name)
        if not isinstance(entry, dict) or scope == "project" and set(entry) == {"rules"}:
            raise ResourceGone(f"the resource {name} is no longer defined in the {scope} "
                               "settings")
        return entry

    def _change(self, scope: str, change) -> None:
        """Apply *change* (a function changing the data in place) to the file of *scope*,
        which has to read as settings before and after. SettingsError when that fails."""
        path = self.files[scope]
        try:
            with self._locked(fcntl.LOCK_EX):  # each write on what the one before left
                data = _read_json(path)
                _resources(path, data, scope)  # the whole file reads as settings
                change(data)
                _resources(path, data, scope)  # and still does
                # In place (the readers wait for the lock); private: it holds secrets
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with open(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), "w",
                          encoding="utf-8") as file:
                    os.fchmod(file.fileno(), 0o600)  # one the user made too
                    file.truncate()
                    file.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        except OSError as e:
            raise SettingsError(f"{path}: {e.strerror}") from None
