"""Calls, patterns and rules: which calls a pattern covers."""
import re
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
    """A class of calls: "<method or *> <path with * and a final ** segments>"."""
    method: str
    segments: tuple[str, ...]

    @classmethod
    def parse(cls, text: str) -> "Pattern":
        """The pattern written as *text*; ValueError says what is wrong with it."""
        method, space, path = text.partition(" ")
        if not space:
            raise ValueError(f"the pattern {text!r} is not \"<method> <path>\"")
        if method != ONE and method not in METHODS:
            raise ValueError(f"the pattern {text!r}: the method is not * or one of "
                             f"{', '.join(METHODS)}")
        try:
            return cls(method, _segments(path, wildcards=True))
        except ValueError as e:
            raise ValueError(f"the pattern {text!r}: {e}") from None

    def covers(self, call: Call) -> bool:
        if self.method not in (ONE, call.method):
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

    def specificity(self) -> tuple:
        """Orders the patterns that cover one call, the most specific last: the path segment
        by segment from the left (a written-out segment before *, * before **, and a path that
        ends before a ** at that place), then a written-out method before *. Two different
        patterns that cover the same call never come out equal."""
        ranks = tuple(0 if s == REST else 1 if s == ONE else 2 for s in self.segments)
        return ranks + (() if self.segments[-1] == REST else (3,)), self.method != ONE

    def __str__(self) -> str:
        return f"{self.method} {self.path}"


@dataclass(frozen=True)
class Rule:
    """A rule of the settings: its pattern, its kind (KINDS) and its scope (SCOPES), the
    file it is in."""
    pattern: Pattern
    kind: str
    scope: str

    def as_dict(self) -> dict:
        """{"pattern", "kind", "scope"}, as the tools and the prompt give a rule."""
        return {"pattern": str(self.pattern), "kind": self.kind, "scope": self.scope}


def deciding(rules: list[Rule], call: Call) -> Rule | None:
    """The rule of *rules* that decides on *call*: the most specific one that covers it
    (Pattern.specificity). None when none covers it."""
    return max((rule for rule in rules if rule.pattern.covers(call)),
               key=lambda rule: rule.pattern.specificity(), default=None)
