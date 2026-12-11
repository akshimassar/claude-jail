"""The broker's prompt as a box at the centre of the terminal, kept over the screen of a
full-screen program (claude) that does not know about it and keeps drawing.

The box is drawn again at the end of each frame the program draws (synchronized update, mode
2026), so frame and box reach the screen as one update; output outside a frame is wrapped into
an update of its own, with the box at its end."""
import time
import unicodedata
from collections.abc import Callable

from .broker import question

# Synchronized update: what is drawn between them reaches the screen at once
SYNC_ON, SYNC_OFF = b"\x1b[?2026h", b"\x1b[?2026l"
# The box's width, where the terminal has it
WIDTH = 76
# Its colours: bright on dark grey
STYLE = b"\x1b[0;38;5;255;48;5;236m"
# An answer counts only after this long without a key since the box appeared, seconds: what
# the user is typing to the program as the box comes up is no answer
QUIET = 0.5
# How many rows a field gets that need not be shown whole
CUT_ROWS = 2
# An unfinished sequence longer than this is passed on as it is
SEQUENCE_MAX = 65536


# --- the program's output ---------------------------------------------------------------

def incomplete_tail(buf: bytes, start: int, end: int) -> int:
    """How many bytes at the end of buf[start:end] begin a UTF-8 character without finishing
    it."""
    for k in range(1, 4):
        if end - k < start:
            break
        b = buf[end - k]
        if b >= 0xC0:
            need = 2 if b < 0xE0 else 3 if b < 0xF0 else 4
            return k if need > k else 0
        if b < 0x80:
            break
    return 0


def tokens(buf: bytes) -> tuple[list[tuple[str, bytes]], int]:
    """Split terminal output into whole tokens: (kind, bytes), kind one of "text", "csi", "str"
    (OSC, DCS, APC, PM, SOS) and "esc". Returns the tokens and how much of buf they cover; the
    rest is an unfinished sequence or character, to be scanned again with what comes next."""
    out = []
    i, n = 0, len(buf)
    while i < n:
        if buf[i] != 0x1B:
            j = buf.find(b"\x1b", i)
            if j < 0:
                j = n - incomplete_tail(buf, i, n)
            if j == i:
                break
            out.append(("text", buf[i:j]))
            i = j
            if i < n and buf[i] != 0x1B:
                break
            continue
        if i + 1 >= n:
            break
        c = buf[i + 1]
        if c == 0x5B:  # [
            k = i + 2
            while k < n and not 0x40 <= buf[k] <= 0x7E:
                k += 1
            if k >= n:
                break
            out.append(("csi", buf[i:k + 1]))
            i = k + 1
        elif c in b"]PX^_":
            ends = [(e, len(t)) for t in ((b"\x07",) if c == 0x5D else ()) + (b"\x1b\\",)
                    if (e := buf.find(t, i + 2)) >= 0]
            if not ends:
                break
            e, length = min(ends)
            out.append(("str", buf[i:e + length]))
            i = e + length
        elif 0x20 <= c <= 0x2F:
            k = i + 2
            while k < n and 0x20 <= buf[k] <= 0x2F:
                k += 1
            if k >= n:
                break
            out.append(("esc", buf[i:k + 1]))
            i = k + 1
        elif c == 0x1B:  # a stray ESC: the next one starts a sequence
            out.append(("esc", buf[i:i + 1]))
            i += 1
        else:
            out.append(("esc", buf[i:i + 2]))
            i += 2
    return out, i


def sync_switch(kind: str, data: bytes) -> bytes | None:
    """b"h" or b"l" when the token switches synchronized update (mode 2026) on or off."""
    if kind == "csi" and data[2:3] == b"?" and data[-1:] in (b"h", b"l") \
            and b"2026" in data[3:-1].split(b";"):
        return data[-1:]
    return None


# --- the box's rows -----------------------------------------------------------------------

def cells(char: str) -> int:
    """How many terminal cells *char* takes."""
    if unicodedata.category(char) in ("Mn", "Me", "Cf", "Cc"):
        return 0
    return 2 if unicodedata.east_asian_width(char) in "WF" else 1


def take_cells(text: str, width: int) -> tuple[str, str]:
    """The start of *text* that fits *width* cells, padded with spaces to exactly that, and
    the rest of the text."""
    used = 0
    for n, char in enumerate(text):
        w = cells(char)
        if used + w > width:
            return text[:n] + " " * (width - used), text[n:]
        used += w
    return text + " " * (width - used), ""


def fit(text: str, width: int) -> str:
    """*text* in exactly *width* cells: padded, or cut with "…" at its end."""
    out, rest = take_cells(text, width)
    if rest and width > 0:
        out = take_cells(text, width - 1)[0] + "…"
    return out


def width_of(text: str) -> int:
    """How many terminal cells *text* takes."""
    return sum(cells(char) for char in text)


def wrap(text: str, width: int, rows: int | None = None) -> list[str]:
    """*text* in rows of exactly *width* cells (at least 1), broken between words (a word
    longer than a row is broken inside): as many rows as it takes, at least one; with *rows*
    given at most that many, the last one cut with "…" when the text is longer."""
    width = max(width, 1)
    lines, line = [], ""
    for word in text.split(" "):
        joined = f"{line} {word}" if line else word
        if width_of(joined) <= width:
            line = joined
            continue
        if line:
            lines.append(line)
        while width_of(word) > width:
            part, word = take_cells(word, width)
            if not part.strip():  # a character wider than the row
                part, word = fit(word, width), ""
            lines.append(part)
        line = word
    lines.append(line)
    if rows is not None and len(lines) > rows:
        lines = lines[:rows - 1] + [fit(" ".join(lines[rows - 1:]), width)]
    return [take_cells(line, width)[0] for line in lines]


# A line of a panel: its parts, each (what it is, its text); what a part is chooses its style
Line = list[tuple[str, str]]
# The styles by what a part is, on top of STYLE
STYLES = {"text": b"", "frame": b"", "title": b"\x1b[1m", "label": b"\x1b[2m",
          "key": b"\x1b[1;38;5;220m"}
# The gap between the columns of the answers and of a table
GAP = "   "
# How many rows a table gets that need not be shown whole
TABLE_ROWS = 6


def line_width(line: Line) -> int:
    return sum(width_of(text) for _, text in line)


def plain(line: Line) -> str:
    """The text of *line*, without its styles."""
    return "".join(text for _, text in line)


def styled(line: Line) -> bytes:
    """*line* as the terminal draws it."""
    return b"".join(STYLE + STYLES[kind] + text.encode() for kind, text in line)


def padded(line: Line, width: int) -> Line:
    """*line* in exactly *width* cells: padded, or cut with "…"."""
    if line_width(line) <= width:
        return line + [("text", " " * (width - line_width(line)))]
    out, used = [], 0
    for kind, text in line:
        room = width - 1 - used
        if width_of(text) > room:
            return out + [(kind, take_cells(text, room)[0] + "…")]
        out.append((kind, text))
        used += width_of(text)
    return out


def panel(title: str, right: str, lines: list[Line], width: int) -> list[Line]:
    """*lines* in a frame *width* cells wide, *title* in its top edge and *right* (if any) at
    the top edge's right end."""
    inner = width - 4
    head = [("frame", "┌─ "), ("title", title), ("frame", " ")]
    tail = [("frame", f" {right} ─┐" if right else "─┐")]
    if line_width(head) + line_width(tail) > width:
        tail = [("frame", "─┐")]  # the count goes first
    fill = width - line_width(head) - line_width(tail)
    top = (head + [("frame", "─" * fill)] + tail if fill >= 0
           else padded(head, width - 1) + [("frame", "┐")])
    return ([top] + [[("frame", "│ ")] + padded(line, inner) + [("frame", " │")]
                     for line in lines]
            + [[("frame", "└" + "─" * (width - 2) + "┘")]])


def key_items(rows: list[list[tuple[str, str]]]) -> list[Line]:
    """Rows of (key, label) as lines of "[key] label" items, in columns where a row has
    more than one."""
    items = [[[("key", f"[{key}]"), ("text", f" {label}")] for key, label in row]
             for row in rows]
    columns = {}
    for row in items:
        if len(row) > 1:
            for n, item in enumerate(row[:-1]):
                columns[n] = max(columns.get(n, 0), line_width(item))
    lines = []
    for row in items:
        line = []
        for n, item in enumerate(row):
            line += item if n == len(row) - 1 else (padded(item, columns[n])
                                                     + [("text", GAP)])
        lines.append(line)
    return lines


def table_lines(table: list[list[str]], width: int, whole: bool) -> list[Line]:
    """*table*'s rows as lines in columns; not *whole*: at most TABLE_ROWS of them, the last
    saying how many more there are."""
    if not whole and len(table) > TABLE_ROWS:
        table = table[:TABLE_ROWS - 1] + [[f"… and {len(table) - TABLE_ROWS + 1} more"]]
    columns = {}
    for row in table:
        for n, cell in enumerate(row[:-1]):
            columns[n] = max(columns.get(n, 0), width_of(cell))
    return [[("text", "".join(cell + " " * (columns[n] - width_of(cell)) + GAP
                              for n, cell in enumerate(row[:-1])) + row[-1])]
            for row in table]


def prompt_lines(prompt: dict, inner: int) -> list[Line]:
    """The lines of the box of *prompt* (as Broker gives it), *inner* cells wide."""
    labels = max((width_of(field["label"]) for field in prompt["fields"]), default=0) + 3
    lines = [[]]
    for field in prompt["fields"]:
        if "table" in field:
            texts = table_lines(field["table"], inner - labels, field["whole"])
        else:
            texts = [[("text", text.rstrip())] for text in wrap(
                field["text"], inner - labels, None if field["whole"] else CUT_ROWS)]
        lines += [[("label", field["label"].ljust(labels) if n == 0 else " " * labels)] + text
                  for n, text in enumerate(texts)]
    return lines + [[]] + key_items([[(answer["key"], answer["label"]) for answer in row]
                                     for row in prompt["answers"]])


def box_lines(prompt: dict, rows: int, cols: int) -> tuple[list[Line], bool]:
    """The lines of the box for *prompt* (as Broker gives it) on a terminal of *rows* by
    *cols*, each as wide as the box, and whether the box is the prompt's: with its answers,
    and all the user has to see to answer. On a terminal too small for that, the box only
    says so (in what room there is), and is nothing to answer. The box is as wide as its
    content needs, up to WIDTH."""
    right = f"1 of {prompt['waiting']}" if prompt["waiting"] > 1 else ""
    full = prompt_lines(prompt, 1 << 20)  # each line as long as it would be unwrapped
    natural = max([line_width(line) for line in full]
                  + [width_of(prompt["title"]) + width_of(right) + 4]) + 4
    width = min(WIDTH, cols, natural)
    if width < 5 or rows < 1:
        return [], False
    lines = prompt_lines(prompt, width - 4)
    if len(lines) + 2 <= rows and all(line_width(line) <= width - 4 for line in lines):
        return panel(prompt["title"], right, lines, width), True
    # The narrowest box that would show it (the answers and the tables are not wrapped), and
    # how tall the prompt is in it
    enough = next((w for w in range(5, min(natural, WIDTH) + 1)
                   if all(line_width(line) <= w - 4 for line in prompt_lines(prompt, w - 4))),
                  min(natural, WIDTH))
    notes = wrap(f"A window of {enough} columns by {len(prompt_lines(prompt, enough - 4)) + 2}"
                 " rows shows the request: enlarge it to answer.", width - 4)
    return panel(prompt["title"], right, [[("text", note)] for note in notes],
                 width)[:rows], False


def box_rows(prompt: dict, rows: int, cols: int) -> tuple[list[str], bool]:
    """box_lines, the lines as plain text."""
    lines, whole = box_lines(prompt, rows, cols)
    return [plain(line) for line in lines], whole


def answer_key(prompt: dict, data: bytes) -> str | None:
    """The answer of *prompt* that the terminal input *data* is the key of, if any: the
    letter plain, or as CSI u (a terminal that reports every key that way)."""
    for row in prompt["answers"]:
        for answer in row:
            code = ord(answer["key"])
            if data in (answer["key"].encode(), b"\x1b[%du" % code, b"\x1b[%d;1u" % code):
                return answer["key"]
    return None


# --- the box over the program's screen ---------------------------------------------------

class Overlay:
    """Keeps the box of the prompt over the program's screen: all the program's output to the
    terminal goes through feed(), in order."""

    def __init__(self, size: Callable[[], tuple[int, int]],
                 clock: Callable[[], float] = time.monotonic):
        self.size = size         # the terminal's (rows, columns) now
        self.clock = clock       # the time now, seconds
        self._prompt = None
        self.quiet_from = 0.0    # when the box of the prompt appeared, or the last key since
        # The part of the program's screen boxes were drawn over: (top, left, bottom, right)
        # rows and columns from 1, inclusive; None: none
        self.covered = None
        self.forget_stream()

    @property
    def prompt(self) -> dict | None:
        """What the box shows (None: no box)."""
        return self._prompt

    @prompt.setter
    def prompt(self, prompt: dict | None) -> None:
        if prompt and question(prompt) != question(self._prompt):
            self.quiet_from = self.clock()  # another question: the keys under way are not for it
        self._prompt = prompt

    def forget_stream(self) -> None:
        """Forget where the program's output stands (after output was dropped)."""
        self.rest = b""          # an unfinished sequence or character of the output
        self.in_frame = False    # the program has synchronized update on
        self.own_sync = False    # we turned it on, for output outside a frame

    def _place(self) -> tuple[list[Line], tuple[int, int, int, int] | None]:
        """The box's lines, and where they go: the centre of the terminal."""
        rows, cols = self.size()
        lines, _ = box_lines(self.prompt, rows, cols) if self.prompt else ([], False)
        if not lines:
            return lines, None
        top = (rows - len(lines)) // 2 + 1
        left = (cols - line_width(lines[0])) // 2 + 1
        return lines, (top, left, top + len(lines) - 1, left + line_width(lines[0]) - 1)

    def _box(self) -> bytes:
        """The box at the centre; the cursor and the text attributes end as they were.
        That takes the terminal's one saved cursor (DECSC), on the assumption that the
        program does not keep a cursor saved there across the end of a frame."""
        lines, place = self._place()
        if not place:
            return b""
        top, left, bottom, right = place
        if self.covered:
            self.covered = (min(self.covered[0], top), min(self.covered[1], left),
                            max(self.covered[2], bottom), max(self.covered[3], right))
        else:
            self.covered = place
        return (b"\x1b7" + b"".join(f"\x1b[{top + y};{left}H".encode() + styled(line)
                                    for y, line in enumerate(lines)) + b"\x1b[0m\x1b8")

    def feed(self, data: bytes) -> bytes:
        """The program's output *data* as it goes to the terminal: with the box drawn again
        before the end of each frame, and after output outside a frame (wrapped into a
        synchronized update of our own). An unfinished sequence at the end is kept for the
        next call."""
        buf = self.rest + data
        toks, used = tokens(buf)
        self.rest = buf[used:]
        if len(self.rest) > SEQUENCE_MAX:
            toks.append(("text", self.rest))
            self.rest = b""
        out = bytearray()
        for kind, tok in toks:
            switch = sync_switch(kind, tok)
            if switch == b"h":
                self.in_frame = True
                self.own_sync = False    # the program's frame goes on in our update
            elif switch == b"l":
                self.in_frame = False
                if self.prompt:
                    out += self._box()
            elif not self.in_frame and self.prompt and not self.own_sync:
                self.own_sync = True
                out += SYNC_ON
            out += tok
        if self.own_sync and not self.rest:
            self.own_sync = False
            out += (self._box() if self.prompt else b"") + SYNC_OFF  # the prompt may be gone
        return bytes(out)

    def paint(self) -> bytes:
        """The box, to draw now. Empty without a prompt, and inside a frame: feed() draws it at
        the frame's end."""
        if not self.prompt or self.in_frame or self.own_sync:
            return b""
        return SYNC_ON + self._box() + SYNC_OFF

    def restart_quiet(self) -> None:
        """The box appears again (after it was not shown): keys count only after QUIET."""
        self.quiet_from = self.clock()

    def answer_key(self, data: bytes) -> str | None:
        """The user's key *data* while the box is up: the answer to the prompt it is the key
        of, if any. None while the box does not show the prompt whole (the terminal is too
        small), and for a key that comes less than QUIET after the box appeared or after the
        key before it."""
        since, self.quiet_from = self.quiet_from, self.clock()
        if not self.prompt or self.quiet_from - since < QUIET \
                or not box_rows(self.prompt, *self.size())[1]:
            return None
        return answer_key(self.prompt, data)

    def take_remains(self) -> bool:
        """Whether the program's screen has parts of a box that the box of the prompt now does
        not cover (there is none any more, or a smaller one, or one elsewhere): the program
        then has to redraw. Asking counts as that being done."""
        _, now = self._place()
        if not self.covered:
            return False
        stale = not now or not (now[0] <= self.covered[0] and now[1] <= self.covered[1]
                                and self.covered[2] <= now[2] and self.covered[3] <= now[3])
        if stale:
            self.covered = now  # the rest is redrawn; this box is (or is about to be) drawn
        return stale
