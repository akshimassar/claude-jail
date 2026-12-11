"""The broker's prompt as a box at the top centre of the terminal, kept over the screen of a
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
    """*text* in rows of exactly *width* cells (at least 1): as many as it takes, at least
    one; with *rows* given at most that many, the last one cut with "…" when the text is
    longer."""
    out = []
    while True:
        if rows is not None and len(out) == rows - 1:
            return out + [fit(text, width)]
        row, text = take_cells(text, width)
        if not row.strip() and text:  # a character wider than the row
            row, text = fit(text, width), ""
        out.append(row)
        if not text:
            return out


def box_rows(prompt: dict, rows: int, cols: int) -> tuple[list[str], bool]:
    """The rows of the box for *prompt* (as Broker gives it) on a terminal of *rows* by
    *cols*, each as wide as the box, and whether the box is the prompt's: with its answers,
    and all the user has to see to answer. On a terminal too small for that, the box only
    says so (in what room there is), and is nothing to answer."""
    width = min(WIDTH, cols)
    inner = width - 4
    if inner < 1 or rows < 1:
        return [], False
    head = "┌ Access request "
    tail = (f" {prompt['title']}"
            + (f" · 1 of {prompt['waiting']}" if prompt["waiting"] > 1 else "") + " ┐")
    top = fit(head + "─" * (width - width_of(head) - width_of(tail)) + tail, width)
    bottom = "└" + "─" * (width - 2) + "┘"
    labels = max((width_of(field["label"]) for field in prompt["fields"]), default=0) + 2
    answers = ["   ".join(f"{answer['key']} {answer['label']}" for answer in row)
               for row in prompt["answers"]]

    def lines_in(inner: int) -> list[str]:
        """The prompt's lines in a box with *inner* cells for them."""
        lines = []
        for field in prompt["fields"]:
            texts = wrap(field["text"], max(inner - labels, 1),
                         None if field["whole"] else CUT_ROWS)
            label = field["label"] + ":"
            lines += [(label + " " * (labels - width_of(label)) if n == 0 else " " * labels)
                      + text for n, text in enumerate(texts)]
        return lines + ["", *answers]

    lines = lines_in(inner)
    if len(lines) + 2 <= rows and all(width_of(line) <= inner for line in lines):
        return [top] + ["│ " + fit(line, inner) + " │" for line in lines] + [bottom], True
    # The smallest box with room for the answers and a cell of each field, or this width
    enough = max(inner, min(max([labels + 1, *map(width_of, answers)]), WIDTH - 4))
    notes = wrap(f"A window of {enough + 4} columns by {len(lines_in(enough)) + 2} rows shows"
                 " the request: enlarge it to answer.", inner)
    return ([top] + ["│ " + note + " │" for note in notes] + [bottom])[:rows], False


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
        self.remains = 0         # rows of the program's screen a box was drawn over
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

    def _box(self) -> bytes:
        """The box at the top centre; the cursor and the text attributes end as they were.
        That takes the terminal's one saved cursor (DECSC), on the assumption that the
        program does not keep a cursor saved there across the end of a frame."""
        rows, cols = self.size()
        lines, _ = box_rows(self.prompt, rows, cols)
        self.remains = max(self.remains, len(lines))
        left = (cols - min(WIDTH, cols)) // 2 + 1
        return (b"\x1b7" + STYLE
                + b"".join(f"\x1b[{y + 1};{left}H{line}".encode()
                           for y, line in enumerate(lines)) + b"\x1b8")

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
        """Whether the program's screen has rows of a box that the box of the prompt now does
        not cover (there is none any more, or a lower one): the program then has to redraw.
        Asking counts as that being done."""
        now = len(box_rows(self.prompt, *self.size())[0]) if self.prompt else 0
        stale = self.remains > now
        self.remains = min(self.remains, now)
        return stale
