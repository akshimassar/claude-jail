"""The launcher's box (box): the prompt's rows, the answer's key, and the box kept over the
output of a program that draws the screen."""
import itertools

import pytest

from access_broker.box import (QUIET, SYNC_OFF, SYNC_ON, WIDTH, Overlay, answer_key, box_rows,
                               cells, tokens)

GRANT = {
    "id": 3, "title": "planka", "waiting": 1,
    "fields": [{"label": "Call", "text": "PATCH /api/cards/7", "whole": True},
               {"label": "Grant", "text": "PATCH /api/cards/*", "whole": True},
               {"label": "Reason", "text": "move the card to Done", "whole": False},
               {"label": "Rules", "text": "none yet", "whole": False}],
    "answers": [[{"key": "s", "label": "session"}, {"key": "d", "label": "directory"}],
                [{"key": "x", "label": "deny"}]]}
ASK = {**GRANT, "id": 4, "answers": [[{"key": "a", "label": "allow this once"},
                                      {"key": "x", "label": "deny"}]]}


def width(row):
    return sum(cells(char) for char in row)


def with_field(label, text):
    return {**GRANT, "fields": [{**f, "text": text} if f["label"] == label else f
                                for f in GRANT["fields"]]}


def shown(rows, label):
    """The text the box's rows show for the field *label*, its rows joined."""
    start = next(n for n, row in enumerate(rows) if row[2:].startswith(label + ":"))
    out = ""
    for n, row in enumerate(rows[start:-1]):
        if n and row[2:].strip() and not row[2:].startswith(" "):
            break
        out += row[2:-2][len("Reason: "):]
    return out.rstrip()


# --- the rows ---------------------------------------------------------------------


def test_the_box_shows_the_prompt():
    rows, whole = box_rows(GRANT, 40, 120)
    assert whole
    text = "\n".join(rows)
    assert "planka" in rows[0] and "1 of" not in rows[0]
    for part in ("PATCH /api/cards/7", "PATCH /api/cards/*", "move the card to Done", "none yet",
                 "s session", "d directory", "x deny"):
        assert part in text
    assert all(width(row) == WIDTH for row in rows)
    assert "1 of 3" in box_rows({**GRANT, "waiting": 3}, 40, 120)[0][0]


@pytest.mark.parametrize("cols", [200, 76, 60, 30, 12, 5])
def test_every_row_is_as_wide_as_the_box(cols):
    prompt = with_field("Reason", "長い理由 " * 40)
    assert {width(row) for row in box_rows(prompt, 40, cols)[0]} == {min(WIDTH, cols)}


def test_a_wide_character_title_keeps_the_box_s_width():
    rows, _ = box_rows({**GRANT, "title": "計画"}, 40, 120)
    assert {width(row) for row in rows} == {WIDTH} and rows[0].endswith("┐")


def test_a_terminal_too_narrow_has_no_box():
    assert box_rows(GRANT, 40, 4) == ([], False)


LONG = "GET /api/" + "/".join(f"part{n}" for n in range(60))


@pytest.mark.parametrize("prompt, size", [
    (GRANT, (8, 120)),                      # the answers would be below the last row
    (with_field("Grant", LONG), (10, 80)),  # a long pattern would be cut at the bottom
    (GRANT, (40, 20)),                      # the answers would be cut at the side
    (GRANT, (40, 12)),
])
def test_a_box_that_cannot_show_the_prompt_whole_says_so_and_takes_no_answer(prompt, size):
    rows, whole = box_rows(prompt, *size)
    text = "".join(row[2:-2] for row in rows[1:-1])
    assert not whole and len(rows) <= size[0]
    assert "s session" not in text and "x deny" not in text
    assert "PATCH" not in text and "part1" not in text  # no part of the call or the pattern
    out = overlay(prompt, size)
    assert out.answer_key(b"s") is None and out.answer_key(b"x") is None


def test_an_enlarged_terminal_takes_the_answer():
    size = [8, 120]
    out = overlay(size=size)
    assert out.answer_key(b"s") is None
    needed = "".join(box_rows(GRANT, *size)[0])
    size[0] = 40
    assert out.answer_key(b"s") == "s" and out.answer_key(b"q") is None
    assert f"{len(box_rows(GRANT, *size)[0])} rows" in needed


def test_the_size_asked_for_is_the_size_that_shows_the_prompt():
    prompt = with_field("Grant", LONG)
    note = " ".join("".join(row[2:-2] for row in box_rows(prompt, 6, 30)[0][1:-1]).split())
    words = note.split()
    cols, rows = int(words[words.index("columns") - 1]), int(words[words.index("rows") - 1])
    assert box_rows(prompt, rows, cols)[1]
    assert not box_rows(prompt, rows - 1, cols)[1] and not box_rows(prompt, rows, cols - 1)[1]


def test_whole_fields_are_shown_whole_and_others_are_cut():
    long = LONG
    for label, cols in (("Call", 80), ("Grant", 60)):
        rows, whole = box_rows(with_field(label, long), 40, cols)
        assert whole and shown(rows, label) == long
    rows, whole = box_rows(with_field("Reason", long), 40, 80)
    cut = shown(rows, "Reason")
    assert whole and cut.endswith("…") and long.startswith(cut[:-1]) and len(cut) < 2 * WIDTH


# --- the answer's key -------------------------------------------------------------


@pytest.mark.parametrize("data", [b"s", b"\x1b[115u", b"\x1b[115;1u"])
def test_the_answer_s_key_in_each_form_the_terminal_sends(data):
    assert answer_key(GRANT, data) == "s"


@pytest.mark.parametrize("data", [b"S", b"ss", b"g", b"\r", b"\x1b", b"\x1b[115;2u",
                                  b"\x1b[115;5u", b"\x1b[27;2;83~", b"\x1b[200~s\x1b[201~", b""])
def test_other_input_is_no_answer(data):
    assert answer_key(GRANT, data) is None


def test_only_the_prompt_s_own_answers_count():
    assert answer_key(ASK, b"a") == "a" and answer_key(ASK, b"s") is None


def test_a_key_counts_only_after_a_while_without_keys():
    now = [100.0]
    out = Overlay(lambda: (40, 120), lambda: now[0])
    out.prompt = GRANT

    def key(data, after):
        now[0] += after
        return out.answer_key(data)

    assert key(b"s", QUIET / 2) is None        # typed as the box came up
    assert key(b"s", QUIET * 0.9) is None      # each key starts the wait again
    assert key(b"q", QUIET * 1.1) is None      # no answer, but a key
    assert key(b"s", QUIET / 2) is None
    out.prompt = {**GRANT, "waiting": 2}        # the same box, changed: no new wait
    assert key(b"s", QUIET * 1.1) == "s"
    now[0] += 10 * QUIET
    out.prompt = ASK                            # another box
    assert key(b"x", QUIET / 2) is None
    assert key(b"x", QUIET * 1.1) == "x"
    now[0] += 10 * QUIET
    out.restart_quiet()                         # the box appears again
    assert key(b"x", QUIET / 2) is None
    assert key(b"x", QUIET * 1.1) == "x"


# --- the program's output ---------------------------------------------------------


def test_tokens_keep_an_unfinished_character_or_sequence():
    data = "é".encode()
    assert tokens(b"ab" + data[:1]) == ([("text", b"ab")], 2)
    assert tokens(b"ab\x1b[38;5") == ([("text", b"ab")], 2)
    assert tokens(b"\x1b]0;title") == ([], 0)
    assert tokens(b"\x1b\x1b[1m") == ([("esc", b"\x1b"), ("csi", b"\x1b[1m")], 5)
    assert tokens(b"a\x1b[1mb\x1b]0;t\x07\x1b7") == (
        [("text", b"a"), ("csi", b"\x1b[1m"), ("text", b"b"), ("str", b"\x1b]0;t\x07"),
         ("esc", b"\x1b7")], 14)


def overlay(prompt=GRANT, size=(40, 120)):
    """An Overlay showing *prompt*, for a user who takes their time between keys."""
    out = Overlay(lambda: size, lambda ticks=itertools.count(0, 10 * QUIET): next(ticks))
    out.prompt = prompt
    return out


def box_of(out):
    """The box as *out* draws it, when asked outside a frame."""
    painted = out.paint()
    assert painted.startswith(SYNC_ON) and painted.endswith(SYNC_OFF)
    return painted[len(SYNC_ON):-len(SYNC_OFF)]


def test_without_a_prompt_the_output_passes_unchanged():
    out = overlay(None)
    data = b"plain" + SYNC_ON + b"frame" + SYNC_OFF + b"\x1b[2J"
    assert out.feed(data) == data and out.paint() == b""
    assert not out.take_remains()


def test_the_box_is_drawn_at_the_end_of_each_frame():
    out = overlay()
    box = box_of(out)
    assert box.startswith(b"\x1b7") and box.endswith(b"\x1b8") and "planka".encode() in box
    fed = out.feed(SYNC_ON + b"one" + SYNC_OFF + SYNC_ON + b"two" + SYNC_OFF)
    assert fed == SYNC_ON + b"one" + box + SYNC_OFF + SYNC_ON + b"two" + box + SYNC_OFF


def test_a_frame_in_pieces_gets_the_box_once():
    out = overlay()
    data = SYNC_ON + "fram€".encode() + SYNC_OFF
    fed = b"".join(out.feed(data[n:n + 1]) for n in range(len(data)))
    assert fed == data[:-len(SYNC_OFF)] + box_of(out) + SYNC_OFF


def test_output_outside_a_frame_becomes_an_update_with_the_box():
    out = overlay()
    assert out.feed(b"text\x1b[1m") == SYNC_ON + b"text\x1b[1m" + box_of(out) + SYNC_OFF


def test_an_update_of_our_own_waits_for_the_end_of_a_sequence():
    out = overlay()
    first, second = out.feed(b"text\x1b[3"), out.feed(b"8;5;1mmore")
    assert first == SYNC_ON + b"text"
    assert second == b"\x1b[38;5;1mmore" + box_of(out) + SYNC_OFF
    assert out.paint() != b""


def test_a_frame_that_starts_in_our_update_ends_it():
    out = overlay()
    fed = out.feed(b"text" + SYNC_ON + b"frame") + out.feed(SYNC_OFF)
    assert fed == SYNC_ON + b"text" + SYNC_ON + b"frame" + box_of(out) + SYNC_OFF


def test_the_prompt_gone_in_the_middle_of_an_update():
    out = overlay()
    first = out.feed(b"text\x1b[3")
    out.prompt = None
    assert first + out.feed(b"1m") == SYNC_ON + b"text\x1b[31m" + SYNC_OFF
    out = overlay()
    first = out.feed(SYNC_ON + b"frame")
    out.prompt = None
    assert first + out.feed(SYNC_OFF) == SYNC_ON + b"frame" + SYNC_OFF


def test_paint_draws_the_box_now_but_not_inside_a_frame():
    out = overlay()
    assert out.paint() == SYNC_ON + box_of(out) + SYNC_OFF
    out.feed(SYNC_ON + b"frame")
    assert out.paint() == b""
    out.feed(SYNC_OFF)
    assert out.paint() != b""


def test_dropped_output_is_forgotten():
    out = overlay()
    out.feed(SYNC_ON + b"frame\x1b[3")
    out.forget_stream()
    assert out.feed(b"next") == SYNC_ON + b"next" + box_of(out) + SYNC_OFF


def test_the_box_fits_the_terminal():
    out = overlay(size=(3, 20))
    box = box_of(out).decode()
    assert "\x1b[3;1H" in box and "\x1b[4;" not in box and "s session" not in box


def test_rows_a_box_leaves_uncovered_are_reported_once():
    out = overlay()
    assert not out.take_remains()  # nothing drawn yet
    out.paint()
    assert not out.take_remains()  # the box covers what it drew
    out.prompt = ASK               # a lower box
    assert out.take_remains() and not out.take_remains()
    out.prompt = None              # the lower box's own rows are still on the screen
    assert out.take_remains() and not out.take_remains()


def test_a_changed_question_waits_again_and_a_changed_count_does_not():
    now = [100.0]
    out = Overlay(lambda: (40, 120), lambda: now[0])
    out.prompt = GRANT
    now[0] += 10 * QUIET
    out.prompt = {**GRANT, "waiting": 2,                     # the count and a cut text
                  "fields": GRANT["fields"][:2] + [{**GRANT["fields"][2], "text": "other"}]
                  + GRANT["fields"][3:]}
    assert out.answer_key(b"s") == "s"
    now[0] += 10 * QUIET
    out.prompt = with_field("Grant", "PATCH /api/cards/7")  # what is asked
    assert out.answer_key(b"s") is None
