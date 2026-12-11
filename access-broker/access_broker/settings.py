"""The settings: the global file (~/.claude-code/access.json) and the project's own
(~/.claude-code/projects/<the project's path, / as _>.json). Each has two sections,
"resources" (what the broker gives access to, with the tokens) and "rules" (the user's rules
for them); the two files are merged into the settings in effect. No sandbox sees either."""
import fcntl
import json
import os
import re
import unicodedata
from contextlib import contextmanager
from urllib.parse import urlsplit
from dataclasses import dataclass
from pathlib import Path

from .rules import KINDS, Call, Pattern, Rule

GLOBAL_FILE = Path.home() / ".claude-code" / "access.json"
# The projects' files: in this directory next to the global file
PROJECTS_DIR = "projects"
SECTIONS = ("resources", "rules")
# A header's name: an HTTP token
HEADER_NAME_RE = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")


def project_file(global_file: Path, directory: Path) -> Path:
    """The settings file of the project *directory*."""
    return Path(global_file).parent / PROJECTS_DIR / (str(directory).replace("/", "_") + ".json")


class SettingsError(Exception):
    """A settings file cannot be read as what it should hold, or not written, or the two
    files clash."""


class ResourceExists(SettingsError):
    """A resource to be added is defined already."""


@dataclass(frozen=True)
class Resource:
    """A service the broker gives access to."""
    name: str
    type: str           # the kind of access; "http" is the only one so far
    description: str
    url: str            # the service's address, without a path
    path_prefix: str    # the calls' paths lie under it
    auth: tuple[str, str] | None  # the header that carries its token: (name, value)
    scope: str          # the file that defines it: "global" or "project"


@dataclass(frozen=True)
class Settings:
    """The settings in effect: the resources by name, and the rules filed for each name,
    defined or not."""
    resources: dict[str, Resource]
    rules: dict[str, list[Rule]]

    def rules_of(self, resource: str) -> list[Rule]:
        """The rules of *resource*: none while it is not defined."""
        return self.rules.get(resource, []) if resource in self.resources else []

    def filed_for(self, name: str) -> list[Rule]:
        """The rules filed under *name*, which apply once a resource of that name is
        defined."""
        return self.rules.get(name, [])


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
    if not isinstance(data, dict) or set(data) - set(SECTIONS) \
            or not all(isinstance(data.get(s, {}), dict) for s in SECTIONS):
        raise SettingsError(f"{path}: needs an object with \"resources\" and \"rules\" only, "
                            "each an object")
    return data


def _resources(path: Path, data: dict, scope: str) -> dict[str, Resource]:
    """The resources section of the file *path* (holding *data*), by name."""
    resources = {}
    for name, entry in data.get("resources", {}).items():
        fields = ("description", "url", "path_prefix")
        if not isinstance(entry, dict) or not all(isinstance(entry.get(f), str) for f in fields):
            raise SettingsError(f"{path}: resource {name}: needs the texts {', '.join(fields)}")
        if set(entry) - {*fields, "type", "auth"}:
            raise SettingsError(f"{path}: resource {name}: has fields other than "
                                f"{', '.join(fields)}, type and auth")
        if entry.get("type", "http") != "http":
            raise SettingsError(f"{path}: resource {name}: the type can only be \"http\"")
        prefix = entry["path_prefix"]
        try:
            if not prefix.startswith("/") or not prefix.endswith("/"):
                raise ValueError("it does not start and end with /")
            if prefix != "/":
                Call.parse("GET", prefix[:-1])  # its segments are as a call's path
        except ValueError as e:
            raise SettingsError(f"{path}: resource {name}: path_prefix {prefix!r}: {e}") \
                from None
        if any(unicodedata.category(c)[0] in "CZ" for c in entry["url"]):
            raise SettingsError(f"{path}: resource {name}: url has a space or a control "
                                "character")
        url = urlsplit(entry["url"])
        try:
            url.port  # a port that is no number is an error
        except ValueError:
            url = None
        if not url or url.scheme not in ("http", "https") or not url.hostname or url.username \
                or url.password or url.path not in ("", "/") or url.query or url.fragment:
            raise SettingsError(f"{path}: resource {name}: url has to be http(s)://host[:port] "
                                "only")
        auth = entry.get("auth")
        if auth is not None:
            if not isinstance(auth, dict) or set(auth) != {"header", "value"} \
                    or not isinstance(auth["header"], str) \
                    or not HEADER_NAME_RE.fullmatch(auth["header"]) \
                    or not isinstance(auth["value"], str) \
                    or any(c in auth["value"] for c in "\r\n\0"):
                raise SettingsError(f"{path}: resource {name}: auth has to be {{\"header\": a "
                                    "header's name, \"value\": the text it carries, on one "
                                    "line}")
            auth = (auth["header"], auth["value"])
        resources[name] = Resource(name, "http", entry["description"], entry["url"].rstrip("/"),
                                   entry["path_prefix"], auth, scope)
    return resources


def _rules(path: Path, data: dict, scope: str) -> dict[str, dict[Pattern, Rule]]:
    """The rules section of the file *path* (holding *data*): by resource, by pattern."""
    rules = {}
    for resource, patterns in data.get("rules", {}).items():
        if not isinstance(patterns, dict):
            raise SettingsError(f"{path}: rules of {resource}: not an object")
        rules[resource] = {}
        for text, kind in patterns.items():
            if kind not in KINDS:
                raise SettingsError(f"{path}: rules of {resource}: {text}: the kind is not one "
                                    f"of {', '.join(KINDS)}")
            try:
                pattern = Pattern.parse(text)
            except ValueError as e:
                raise SettingsError(f"{path}: rules of {resource}: {e}") from None
            if pattern in rules[resource]:  # e.g. "GET,POST /x" and "POST,GET /x"
                raise SettingsError(f"{path}: rules of {resource}: {text}: the same pattern "
                                    f"as {rules[resource][pattern].pattern}, written twice")
            rules[resource][pattern] = Rule(pattern, kind, scope)
    return rules


class SettingsStore:
    """The two settings files of one project: read anew each time, and written when the user
    adds a rule or a resource."""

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
        """The settings in effect. A resource is defined in one of the files only; a rule of
        the project's file replaces the global one with the same pattern. SettingsError when
        a file cannot be read, or both define a resource of the same name."""
        try:
            with self._locked(fcntl.LOCK_SH):  # not halfway through a write
                data = {scope: _read_json(path) for scope, path in self.files.items()}
        except OSError as e:
            raise SettingsError(f"{self.lock}: {e.strerror}") from None
        resources = _resources(self.files["global"], data["global"], "global")
        for name, resource in _resources(self.files["project"], data["project"],
                                         "project").items():
            if name in resources:
                raise SettingsError(f"the resource {name} is defined both in "
                                    f"{self.files['global']} and in {self.files['project']}")
            resources[name] = resource
        rules = _rules(self.files["global"], data["global"], "global")
        for resource, patterns in _rules(self.files["project"], data["project"],
                                         "project").items():
            rules.setdefault(resource, {}).update(patterns)
        return Settings(resources, {name: list(patterns.values())
                                    for name, patterns in rules.items()})

    def add(self, resource: str, rule: Rule) -> None:
        """Write *rule* for *resource* to the file of its scope, in place of a rule with the
        same pattern there. SettingsError when that fails."""
        def change(data):
            patterns = data.setdefault("rules", {}).setdefault(resource, {})
            for text in [t for t in patterns if Pattern.parse(t) == rule.pattern]:
                del patterns[text]  # however it was written ("POST,GET" for "GET,POST")
            patterns[str(rule.pattern)] = rule.kind
        self._change(rule.scope, change)

    @staticmethod
    def check_resource(name: str, entry: dict) -> None:
        """SettingsError when the resource *name*, defined by *entry* (as in the files), would
        not read."""
        _resources(Path("the proposal"), {"resources": {name: entry}}, "project")

    def add_resource(self, scope: str, name: str, entry: dict) -> None:
        """Write the resource *name*, defined by *entry* (as in the files), to the file of
        *scope*. SettingsError when that fails, or when either file defines that name."""
        _resources(self.files[scope], {"resources": {name: entry}}, scope)  # it reads
        other = self.files["global" if scope == "project" else "project"]

        def change(data):
            if name in data.get("resources", {}) or name in _read_json(other).get(
                    "resources", {}):
                raise ResourceExists(f"the resource {name} is defined already")
            data.setdefault("resources", {})[name] = entry
        self._change(scope, change)

    def _change(self, scope: str, change) -> None:
        """Apply *change* (a function changing the data in place) to the file of *scope*,
        which has to read as settings before (what is added is checked by the caller).
        SettingsError when that fails."""
        path = self.files[scope]
        try:
            with self._locked(fcntl.LOCK_EX):  # each write on what the one before left
                data = _read_json(path)
                _resources(path, data, scope)  # the whole file reads as settings
                _rules(path, data, scope)
                change(data)
                # In place (the readers wait for the lock); private: it holds tokens
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with open(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), "w",
                          encoding="utf-8") as file:
                    os.fchmod(file.fileno(), 0o600)  # one the user made too
                    file.truncate()
                    file.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        except OSError as e:
            raise SettingsError(f"{path}: {e.strerror}") from None
