"""Panels drawn on a terminal: lines in a frame with a title, in the broker's style (bright on
dark grey). The broker's dialog box and the launcher's menus draw with it. It uses nothing
else, so the launcher can load it without the broker."""
import unicodedata

# The colours: bright on dark grey
STYLE = b"\x1b[0;38;5;255;48;5;236m"
# A line of a panel: its parts, each (what it is, its text); what a part is chooses its style
Line = list[tuple[str, str]]
# The styles by what a part is, on top of STYLE
STYLES = {"text": b"", "frame": b"", "title": b"\x1b[1m", "label": b"\x1b[2m",
          "key": b"\x1b[1;38;5;220m", "chosen": b"\x1b[1;38;5;220;7m",
          "cursor": b"\x1b[7m"}
# The keys that move the highlight over a list of items: up (or left), down (or right); plain,
# or in the cursor keys' application mode
PREVIOUS_KEYS = (b"\x1b[A", b"\x1bOA", b"\x1b[D", b"\x1bOD")
NEXT_KEYS = (b"\x1b[B", b"\x1bOB", b"\x1b[C", b"\x1bOC")
# The gap between columns
GAP = "   "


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
        tail = [("frame", "─┐")]  # the right part goes first
    fill = width - line_width(head) - line_width(tail)
    top = (head + [("frame", "─" * fill)] + tail if fill >= 0
           else padded(head, width - 1) + [("frame", "┐")])
    return ([top] + [[("frame", "│ ")] + padded(line, inner) + [("frame", " │")]
                     for line in lines]
            + [[("frame", "└" + "─" * (width - 2) + "┘")]])


def key_items(rows: list[list[tuple[str, str]]], chosen: int | None = None) -> list[Line]:
    """Rows of (key, label) as lines of "  [key] label" items, in columns where a row has
    more than one; the item *chosen* (counted across the rows) as "> [key] label", its key
    highlighted."""
    numbers = iter(range(sum(len(row) for row in rows)))
    items = [[[("text", "  "), ("key", f"[{key}]"), ("text", f" {label}")]
              if next(numbers) != chosen
              else [("key", ">"), ("text", " "), ("chosen", f"[{key}]"), ("text", f" {label}")]
              for key, label in row]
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


def moved(chosen: int, count: int, data: bytes) -> int | None:
    """Where the highlight over *count* items goes from the item *chosen* on the key *data*;
    None when *data* is no key that moves it. It stops at either end."""
    if data in PREVIOUS_KEYS:
        return max(chosen - 1, 0)
    if data in NEXT_KEYS:
        return min(chosen + 1, count - 1)
    return None


def centred(lines: list[Line], rows: int, cols: int) -> bytes:
    """*lines* (as panel gives them) drawn at the centre of a terminal of *rows* by *cols*,
    as many as fit; the text attributes end reset."""
    if not lines:
        return b""
    top = max((rows - len(lines)) // 2, 0) + 1
    left = max((cols - line_width(lines[0])) // 2, 0) + 1
    return b"".join(f"\x1b[{top + y};{left}H".encode() + styled(line)
                    for y, line in enumerate(lines[:rows])) + b"\x1b[0m"
