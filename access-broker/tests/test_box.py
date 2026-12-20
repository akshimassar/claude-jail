"""The launcher's box (box): the prompt's rows, the answer's key, and the box kept over the
output of a program that draws the screen."""
import itertools

import pytest

from access_broker.box import (CURSOR_OFF, QUIET, SYNC_OFF, SYNC_ON, WIDTH, Overlay, answer_key,
                               box_lines, box_rows, entry_lines, input_keys, tokens)
from access_broker import panel
from access_broker.panel import cells

# Prompts as the broker gives them: for a new rule, and for a call an ask rule decides on
RULE = {
    "id": 3, "title": "Add a rule for planka?", "waiting": 1,
    "fields": [{"label": "Methods", "text": "PATCH", "whole": True},
               {"label": "Path", "text": "/api/cards/*", "whole": True},
               {"label": "Reason", "text": "move the card to Done", "whole": False},
               {"label": "Rules", "table": [["GET /api/**", "allow, project"]], "whole": False}],
    "answers": [[{"key": "p", "label": "allow in this project (workdir)"}],
                [{"key": "g", "label": "allow globally"}, {"key": "a", "label": "ask each time"}],
                [{"key": "x", "label": "deny"}, {"key": "c", "label": "correction needed"}]]}
CALL = {
    "id": 4, "title": "Allow a call to planka?", "waiting": 1,
    "fields": [{"label": "Call", "text": "DELETE /api/cards/7", "whole": True},
               {"label": "Rule", "text": "DELETE /api/**: ask each time", "whole": True},
               {"label": "Reason", "text": "remove the duplicate", "whole": False},
               {"label": "Rules", "text": "none yet", "whole": False}],
    "answers": [[{"key": "a", "label": "allow this once"}, {"key": "x", "label": "deny"}]]}
def width(row):
    return sum(cells(char) for char in row)


def with_field(label, text, prompt=RULE):
    return {**prompt, "fields": [{**f, "text": text} if f["label"] == label else f
                                 for f in prompt["fields"]]}


def text_at(rows):
    """Where the fields' texts start in *rows*: after "│ " and the labels' column."""
    row = rows[2]  # the first field's
    return len(row) - len(row[2:].split(" ", 1)[1].lstrip())


def shown(rows, label):
    """The text the box's rows show for the field *label*, its rows joined."""
    at = text_at(rows)
    start = next(n for n, row in enumerate(rows) if row[2:].startswith(label + " "))
    out = ""
    for n, row in enumerate(rows[start:-1]):
        if n and row[2:at].strip():
            break
        out += row[at:-2].rstrip()
    return out


# --- the rows ---------------------------------------------------------------------


def test_the_box_shows_the_prompt():
    rows, whole = box_rows(RULE, 40, 120)
    assert whole
    text = "\n".join(rows)
    assert "Add a rule for planka?" in rows[0] and "1 of" not in rows[0]
    for part in ("PATCH", "/api/cards/*", "move the card to Done", "[p] allow in this project",
                 "[g] allow globally", "[x] deny", "[c] correction needed"):
        assert part in text
    assert len({width(row) for row in rows}) == 1
    assert "1 of 3 ─┐" in box_rows({**RULE, "waiting": 3}, 40, 120)[0][0]


def test_the_box_is_as_wide_as_its_content_needs():
    narrow, _ = box_rows(CALL, 40, 120)
    assert width(narrow[0]) < WIDTH
    long, _ = box_rows(with_field("Reason", "why " * 100, CALL), 40, 120)
    assert width(long[0]) == WIDTH


def test_text_is_wrapped_between_words():
    rows, _ = box_rows(with_field("Reason", "Test of the broker: allow changing cards "
                                            "(moving, renaming) in Planka."), 40, 50)
    reason = [row[text_at(rows):-2].rstrip() for row in rows if "Planka" in row or "Test" in row]
    assert all(not line.endswith(("Pla", "P")) for line in reason)
    assert any(line.endswith("Planka.") or "Planka." in line for line in reason)


def test_a_long_rule_is_cut_and_the_box_still_answers():
    long = "GET /api/" + "x" * 80
    prompt = {**RULE, "fields": RULE["fields"][:3] + [{
        "label": "Rules", "whole": False, "table": [[long, "allow, global"]]}]}
    rows, whole = box_rows(prompt, 40, 200)
    assert whole and len({width(row) for row in rows}) == 1
    assert any("GET /api/xxx" in row and "…" in row for row in rows)


def test_the_rules_are_in_columns_one_per_row():
    prompt = {**RULE, "fields": RULE["fields"][:3] + [{
        "label": "Rules", "whole": False,
        "table": [["GET /api/**", "allow, project"], ["PATCH /api/cards/*", "allow, global"]]}]}
    rows, _ = box_rows(prompt, 40, 120)
    first = next(row for row in rows if "GET /api/**" in row)
    second = next(row for row in rows if "PATCH /api/cards/*" in row and "allow" in row)
    assert first.index("allow, project") == second.index("allow, global")
    many = {**prompt, "fields": RULE["fields"][:3] + [{
        "label": "Rules", "whole": False,
        "table": [[f"GET /api/{n}", "allow, global"] for n in range(20)]}]}
    assert "… and 15 more" in "\n".join(box_rows(many, 40, 120)[0])


@pytest.mark.parametrize("cols", [200, 76, 60, 30, 12, 5])
def test_every_row_is_as_wide_as_the_box(cols):
    prompt = with_field("Reason", "長い理由 " * 40)
    assert {width(row) for row in box_rows(prompt, 40, cols)[0]} == {min(WIDTH, cols)}


def test_a_wide_character_title_keeps_the_box_s_width():
    rows, _ = box_rows({**RULE, "title": "計画"}, 40, 120)
    assert len({width(row) for row in rows}) == 1 and rows[0].endswith("┐")


def test_a_terminal_too_narrow_has_no_box():
    assert box_rows(RULE, 40, 4) == ([], False)


LONG = "GET /api/" + "/".join(f"part{n}" for n in range(60))


@pytest.mark.parametrize("prompt, size", [
    (RULE, (8, 120)),                       # the answers would be below the last row
    (with_field("Path", LONG), (10, 80)),   # a long pattern would be cut at the bottom
    (RULE, (40, 20)),                       # the answers would be cut at the side
    (RULE, (40, 12)),
])
def test_a_box_that_cannot_show_the_prompt_whole_says_so_and_takes_no_answer(prompt, size):
    rows, whole = box_rows(prompt, *size)
    text = "".join(row[2:-2] for row in rows[1:-1])
    assert not whole and len(rows) <= size[0]
    assert "[p]" not in text and "[x]" not in text
    assert "PATCH" not in text and "part1" not in text  # no part of the call or the pattern
    out = overlay(prompt, size)
    assert out.answer_key(b"p") is None and out.answer_key(b"x") is None


def test_an_enlarged_terminal_takes_the_answer():
    size = [8, 120]
    out = overlay(size=size)
    assert out.answer_key(b"p") is None
    needed = "".join(box_rows(RULE, *size)[0])
    size[0] = 40
    assert out.answer_key(b"p") == ("p", None) and out.answer_key(b"q") is None
    assert f"{len(box_rows(RULE, *size)[0])} rows" in needed


def test_the_size_asked_for_is_the_size_that_shows_the_prompt():
    prompt = with_field("Path", LONG)
    note = " ".join("".join(row[2:-2] for row in box_rows(prompt, 6, 30)[0][1:-1]).split())
    words = note.split()
    cols, rows = int(words[words.index("columns") - 1]), int(words[words.index("rows") - 1])
    assert box_rows(prompt, rows, cols)[1]
    assert not box_rows(prompt, rows - 1, cols)[1] and not box_rows(prompt, rows, cols - 1)[1]


def test_whole_fields_are_shown_whole_and_others_are_cut():
    long = LONG.replace(" ", "")  # one word, so the rows join without the spaces between them
    for label, prompt, cols in (("Call", CALL, 80), ("Path", RULE, 60)):
        rows, whole = box_rows(with_field(label, long, prompt), 40, cols)
        assert whole and shown(rows, label) == long
    rows, whole = box_rows(with_field("Reason", long), 40, 80)
    cut = shown(rows, "Reason")
    assert whole and cut.endswith("…") and long.startswith(cut[:-1]) and len(cut) < 2 * WIDTH


# --- the answer's key -------------------------------------------------------------


@pytest.mark.parametrize("data", [b"p", b"\x1b[112u", b"\x1b[112;1u"])
def test_the_answer_s_key_in_each_form_the_terminal_sends(data):
    assert answer_key(RULE, data) == "p"


@pytest.mark.parametrize("data", [b"P", b"pp", b"s", b"\r", b"\x1b", b"\x1b[112;2u",
                                  b"\x1b[112;5u", b"\x1b[27;2;83~", b"\x1b[200~p\x1b[201~", b""])
def test_other_input_is_no_answer(data):
    assert answer_key(RULE, data) is None


def test_only_the_prompt_s_own_answers_count():
    assert answer_key(CALL, b"a") == "a" and answer_key(CALL, b"p") is None


def test_a_key_counts_only_after_a_while_without_keys():
    now = [100.0]
    out = Overlay(lambda: (40, 120), lambda: now[0])
    out.prompt = RULE

    def key(data, after):
        now[0] += after
        return out.answer_key(data)

    assert key(b"p", QUIET / 2) is None        # typed as the box came up
    assert key(b"p", QUIET * 0.9) is None      # each key starts the wait again
    assert key(b"q", QUIET * 1.1) is None      # no answer, but a key
    assert key(b"p", QUIET / 2) is None
    out.prompt = {**RULE, "waiting": 2}        # the same box, changed: no new wait
    assert key(b"p", QUIET * 1.1) == ("p", None)
    now[0] += 10 * QUIET
    out.prompt = CALL                            # another box
    assert key(b"x", QUIET / 2) is None
    assert key(b"x", QUIET * 1.1) == ("x", None)
    now[0] += 10 * QUIET
    out.restart_quiet()                         # the box appears again
    assert key(b"x", QUIET / 2) is None
    assert key(b"x", QUIET * 1.1) == ("x", None)


def test_esc_gives_the_answer_the_prompt_names_for_it():
    prompt = {"id": "q", "title": "Go on?", "waiting": 1, "fields": [], "esc": "n",
              "answers": [[{"key": "n", "label": "no"}], [{"key": "y", "label": "yes"}]]}
    assert overlay(prompt).answer_key(b"\x1b") == ("n", None)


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


def overlay(prompt=RULE, size=(40, 120)):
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
    assert box.startswith(b"\x1b7") and box.endswith(b"\x1b8" + CURSOR_OFF) \
        and "planka".encode() in box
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
    assert "\x1b[4;" not in box and "[p]" not in box


def test_rows_a_box_leaves_uncovered_are_reported_once():
    out = overlay()
    assert not out.take_remains()  # nothing drawn yet
    out.paint()
    assert not out.take_remains()  # the box covers what it drew
    out.prompt = CALL               # a smaller box
    assert out.take_remains() and not out.take_remains()
    out.prompt = None              # the smaller box's own rows are still on the screen
    assert out.take_remains() and not out.take_remains()


def test_a_changed_question_waits_again_and_a_changed_count_does_not():
    now = [100.0]
    out = Overlay(lambda: (40, 120), lambda: now[0])
    out.prompt = RULE
    now[0] += 10 * QUIET
    out.prompt = {**RULE, "waiting": 2,                     # the count and a cut text
                  "fields": RULE["fields"][:2] + [{**RULE["fields"][2], "text": "other"}]
                  + RULE["fields"][3:]}
    assert out.answer_key(b"p") == ("p", None)
    now[0] += 10 * QUIET
    out.prompt = with_field("Path", "/api/cards/7")  # what is asked
    assert out.answer_key(b"p") is None


# --- a prompt that takes a text ------------------------------------------------------

SECRET_PROMPT = {
    "id": 5, "title": "Secret for planka", "waiting": 1, "entry": "Secret",
    "fields": [{"label": "Auth", "text": "X-Api-Key: {secret}", "whole": True}],
    "answers": [[{"key": "Enter", "label": "save"}, {"key": "Esc", "label": "decline"}]]}


def test_keys_type_the_text_which_the_box_shows():
    out = overlay(SECRET_PROMPT)
    for data in (b"ab", b"\x1b[200~c d\r\n\x1b[201~", b"\x7f", b"\x1b[A", "é".encode(),
                 b"z!\x7f\x7f"):  # keys typed fast, in one read
        assert out.answer_key(data) is None
    assert out.typed == "abc é"  # the paste's line break dropped, an arrow key types nothing
    assert shown(box_rows(out.shown(), 40, 120)[0], "Secret") == "abc é"
    assert out.answer_key(b"\r") == ("Enter", "abc é")


def test_enter_with_nothing_typed_is_no_answer_and_esc_declines():
    out = overlay(SECRET_PROMPT)
    assert out.answer_key(b"\r") is None and out.answer_key(b" ") is None
    assert out.answer_key(b"\r") is None  # only a space
    assert out.answer_key(b"\x1b") == ("Esc", None)


def test_typing_counts_at_once_after_the_first_key_and_starts_anew_with_another_prompt():
    now = [100.0]
    out = Overlay(lambda: (40, 120), lambda: now[0])
    out.prompt = SECRET_PROMPT
    assert out.answer_key(b"x") is None and out.typed == ""  # typed as the box came up
    now[0] += QUIET * 1.1
    out.answer_key(b"a")
    out.answer_key(b"b")  # at once after the one before
    assert out.typed == "ab"
    out.prompt = {**SECRET_PROMPT, "waiting": 2}  # the same question: the text stays
    assert out.typed == "ab"
    out.prompt = {**SECRET_PROMPT, "id": 6}
    assert out.typed == "" and out.answer_key(b"c") is None and out.typed == ""


@pytest.mark.parametrize("data, keys", [
    (b"\x1b[D\x1bOC\x1b[1;5D\x1b[H\x1b[4~", ["left", "right", "ctrl+left", "home", "end"]),
    (b"\x01\x05\x15\x0b\x17\x7f\x08", ["ctrl+a", "ctrl+e", "ctrl+u", "ctrl+k", "ctrl+w",
                                       "backspace", "backspace"]),
    (b"\x1bb\x1bf\x1b\x7f\x1b[3~", ["alt+b", "alt+f", "alt+backspace", "delete"]),
    (b"\x1b[97;5u\x1b[127;5u\x1b[27;5;101~", ["ctrl+a", "ctrl+backspace", "ctrl+e"]),  # kitty,
    (b"\x1b[13u\r\x1b[27u\x1b", ["enter", "enter", "esc", "esc"]),            # modifyOtherKeys
])
def test_editing_keys_are_named_in_any_form_the_terminal_sends(data, keys):
    assert input_keys(data) == [("key", key) for key in keys]


def test_letters_come_as_text_plain_or_as_csi_u():
    assert input_keys(b"a\x1b[98u\x1b[99:67;2u") == [("text", "a"), ("text", "b"), ("text", "C")]


def typed(*data):
    out = overlay(SECRET_PROMPT)
    for d in data:
        assert out.answer_key(d) is None
    return out.entry.text, out.entry.at


def test_the_cursor_moves_and_text_goes_in_where_it_is():
    assert typed(b"acd", b"\x1b[D\x1b[D", b"b") == ("abcd", 2)
    assert typed(b"bc", b"\x01", b"\x1b[200~a\x1b[201~", b"\x05", b"d") == ("abcd", 4)
    assert typed(b"ab", b"\x1b[D" * 5, b"\x1b[C" * 5) == ("ab", 2)  # stops at either end


def test_keys_delete_around_the_cursor():
    assert typed(b"abc", b"\x1b[D", b"\x7f") == ("ac", 1)
    assert typed(b"abc", b"\x1b[D\x1b[D", b"\x1b[3~") == ("ac", 1)
    assert typed(b"abc", b"\x1b[D", b"\x15") == ("c", 0)
    assert typed(b"abc", b"\x1b[D", b"\x0b") == ("ab", 2)
    assert typed(b"one two-three", b"\x17") == ("one ", 4)
    assert typed(b"one two-three", b"\x1b\x7f") == ("one two-", 8)


def test_word_moves_go_by_letters_and_digits():
    assert typed(b"one two-three", b"\x1b[1;5D", b"\x1bb", b"X") == ("one Xtwo-three", 5)
    assert typed(b"one two", b"\x01", b"\x1bf", b"!") == ("one! two", 4)


def test_the_box_shows_the_cursor_inverted_where_it_is():
    out = overlay(SECRET_PROMPT)
    out.answer_key(b"abc")
    out.answer_key(b"\x1b[D")
    lines, _ = box_lines(out.shown(), 40, 120)
    assert [("text", "ab"), ("cursor", "c"), ("text", "")] in [line[2:5] for line in lines]
    assert b"\x1b[7mc" in out.paint()


def test_a_long_text_shows_the_rows_around_the_cursor():
    text = "x" * 9 + "y" * 9
    assert entry_lines(text, 18, 3, 2) == [[("text", "yyy")], [("text", ""), ("cursor", " "),
                                                                ("text", "")]]
    assert entry_lines(text, 0, 3, 2) == [[("text", ""), ("cursor", "x"), ("text", "xx")],
                                          [("text", "xxx")]]
    assert entry_lines("", 0, 3, 2) == [[("text", ""), ("cursor", " "), ("text", "")]]
    assert entry_lines("ab", 2, None, 6) == [[("text", "ab"), ("cursor", " "), ("text", "")]]


# --- the highlight, Enter and Esc ---------------------------------------------------


def chosen(key, label):
    """The answer *key* as the box draws it highlighted: an arrow, then the key."""
    style = panel.STYLE.decode()
    return (f"{style}{panel.STYLES['key'].decode()}>{style} {style}{panel.STYLES['chosen'].decode()}"
            f"[{key}]{style} {label}")


def test_enter_answers_with_the_first_answer_highlighted_at_first():
    out = overlay()
    assert chosen("p", "allow in this project") in out.paint().decode()
    assert out.answer_key(b"\r") == ("p", None)


def test_the_arrow_keys_move_the_highlight_and_stop_at_the_ends():
    out = overlay()  # answers p g a x c
    for data in (b"\x1b[B", b"\x1b[C", b"\x1bOB", b"\x1b[A"):  # down, right, down, up
        assert out.answer_key(data) is None
    assert out.answer_key(b"\r") == ("a", None)
    out = overlay()
    assert out.answer_key(b"\x1b[A") is None and out.answer_key(b"\r") == ("p", None)
    out = overlay(CALL)
    for _ in range(5):
        out.answer_key(b"\x1b[B")
    assert chosen("x", "deny") in out.paint().decode() and out.answer_key(b"\r") == ("x", None)


def test_esc_denies():
    assert overlay().answer_key(b"\x1b") == ("x", None)
    assert overlay(CALL).answer_key(b"\x1b[27u") == ("x", None)


def test_moving_the_highlight_lets_the_next_key_count_at_once():
    now = [100.0]
    out = Overlay(lambda: (40, 120), lambda: now[0])
    out.prompt = RULE
    now[0] += QUIET * 1.1
    assert out.answer_key(b"\x1b[B") is None
    assert out.answer_key(b"\r") == ("g", None)  # right after
    out.prompt = CALL  # another question: from the first answer again, after a wait
    assert out.answer_key(b"\r") is None
    now[0] += QUIET * 1.1
    assert out.answer_key(b"\r") == ("a", None)


def test_a_long_secret_typed_is_cut_and_the_keys_still_work():
    out = overlay(SECRET_PROMPT, (24, 80))
    out.answer_key(b"s" * 2000)
    assert box_rows(out.shown(), 24, 80)[1]  # the box still shows the prompt
    out.answer_key(b"\x7f")
    assert len(out.typed) == 1999
    assert out.answer_key(b"\r") == ("Enter", "s" * 1999)
    assert out.answer_key(b"\x1b") == ("Esc", None)
