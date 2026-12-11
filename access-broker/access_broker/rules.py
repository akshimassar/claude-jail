"""Calls, patterns and rules: which calls a pattern covers."""
import re
from collections.abc import Iterable
from dataclasses import dataclass

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
KINDS = ("allow", "ask", "deny")
SCOPES = ("project", "global")

# A path segment, of a call or written out in a pattern: the characters a URL path takes as
# they are, without "%" (no encoded form of a character) and "*" (the patterns' wildcard)
SEGMENT_RE = re.compile(r"[A-Za-z0-9\-._~!$&'()+,;=:@]+")
ONE, REST = "*", "**"


def _segments(path: str, wildcards: bool) -> tuple[str, ...]:
    """The segments of *path*; with *wildcards*, a segment may be "*" and the last one "**"."""
    if not path.startswith("/"):
        raise ValueError(f"the path {path!r} does not start with /")
    segments = tuple(path[1:].split("/"))
    for n, segment in enumerate(segments):
        if wildcards and (segment == ONE or segment == REST and n == len(segments) - 1):
            continue
        if segment in (".", "..") or not SEGMENT_RE.fullmatch(segment):
            raise ValueError(f"the path {path!r} has the segment {segment!r}, which is not accepted")
    return segments


@dataclass(frozen=True)
class Call:
    """One HTTP request to a resource: a method and a path, both validated."""
    method: str
    segments: tuple[str, ...]

    @classmethod
    def parse(cls, method: str, path: str) -> "Call":
        """The call of *method* and *path*; ValueError says what is not accepted."""
        if method not in METHODS:
            raise ValueError(f"the method {method!r} is not one of {', '.join(METHODS)}")
        return cls(method, _segments(path, wildcards=False))

    @property
    def path(self) -> str:
        return "/" + "/".join(self.segments)

    def __str__(self) -> str:
        """"<method> <path>"."""
        return f"{self.method} {self.path}"


@dataclass(frozen=True)
class Pattern:
    """A class of calls: a set of methods (all of them: any method) and a path pattern, with
    * and a final ** segments. Written "<methods, by commas, or *> <path>"."""
    methods: frozenset[str]
    segments: tuple[str, ...]

    @classmethod
    def of(cls, methods: list[str], path: str) -> "Pattern":
        """The pattern of *methods* (["*"]: any) and *path*; ValueError says what is wrong."""
        if methods == [ONE]:
            chosen = frozenset(METHODS)
        elif not methods or len(set(methods)) != len(methods) \
                or not all(method in METHODS for method in methods):
            raise ValueError(f"the methods {methods!r} are not [\"*\"] or a set of "
                             f"{', '.join(METHODS)}")
        else:
            chosen = frozenset(methods)
        return cls(chosen, _segments(path, wildcards=True))

    @classmethod
    def parse(cls, text: str) -> "Pattern":
        """The pattern written as *text*; ValueError says what is wrong with it."""
        methods, space, path = text.partition(" ")
        if not space:
            raise ValueError(f"the pattern {text!r} is not \"<methods> <path>\"")
        try:
            return cls.of(methods.split(","), path)
        except ValueError as e:
            raise ValueError(f"the pattern {text!r}: {e}") from None

    def covers(self, call: Call) -> bool:
        if call.method not in self.methods:
            return False
        open_ended = self.segments[-1] == REST
        fixed = self.segments[:-1] if open_ended else self.segments
        if len(call.segments) < len(fixed):
            return False
        if len(call.segments) > len(fixed) and not open_ended:
            return False
        return all(p in (ONE, s) for p, s in zip(fixed, call.segments))

    @property
    def path(self) -> str:
        return "/" + "/".join(self.segments)

    @property
    def method_list(self) -> list[str]:
        """The methods as a rule gives them: ["*"] for all, else in the order of METHODS."""
        return self.method_text.split(",")

    @property
    def method_text(self) -> str:
        """The methods as written: "*" for all, else by commas in the order of METHODS."""
        if self.methods == frozenset(METHODS):
            return ONE
        return ",".join(method for method in METHODS if method in self.methods)

    def specificity(self) -> tuple:
        """Orders the patterns that cover one call, the most specific last: the path segment
        by segment from the left (a written-out segment before *, * before **, and a path that
        ends before a ** at that place), then fewer methods before more. Patterns of the same
        path with as many methods come out equal (see deciding)."""
        ranks = tuple(0 if s == REST else 1 if s == ONE else 2 for s in self.segments)
        return ranks + (() if self.segments[-1] == REST else (3,)), -len(self.methods)

    def __str__(self) -> str:
        return f"{self.method_text} {self.path}"


@dataclass(frozen=True)
class Rule:
    """A rule of a resource: its pattern, its kind (KINDS) and why it is there."""
    pattern: Pattern
    kind: str
    description: str

    def as_dict(self) -> dict:
        """The rule as the settings files, the tools and the requests give it."""
        return {"methods": self.pattern.method_list, "path": self.pattern.path,
                "kind": self.kind, "description": self.description}


# How cautious a kind of rule is: of rules equally specific, the most cautious decides
CAUTION = {"allow": 0, "ask": 1, "deny": 2}


def deciding(rules: Iterable[Rule], call: Call) -> Rule | None:
    """The rule of *rules* that decides on *call*: the most specific one that covers it
    (Pattern.specificity), of equally specific ones the most cautious (deny, then ask, then
    allow). None when none covers it."""
    return max((rule for rule in rules if rule.pattern.covers(call)),
               key=lambda rule: (rule.pattern.specificity(), CAUTION[rule.kind]), default=None)
