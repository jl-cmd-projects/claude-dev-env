"""Find the words in a reply or a sent file that say something waits on the user.

The open tasks Stop gate reads the closing reply and each text file the turn
sent through this module::

    flag: Three items need you.                        -> "need you"
    flag: The docs pull request needs your merge.      -> "needs your"
    flag: Say when the demo sessions may be archived.  -> "Say when"
    flag: It isn't merged yet and needs your approval. -> "needs your"
    flag: Pull request 12 (not urgent) needs your approval.
    ok:   Nothing here needs you.
    ok:   None of the open items needs you.
    ok:   This change does not need you.
    ok:   Action required: none.
    ok:   The docs say when the token expires.
    ok:   The label reads `needs you`.                 (a code span)
    ok:   > What needs you?                            (a quote)

``operator_route_phrase`` reads a second set of phrases with the same clause
rules: a reply that sends work to the user's own computer, to a secret the user
hands over, or to a service the user runs::

    flag: The fix needs one step on your PC.             -> "your PC"
    flag: Local worker: it uploads the 10 files.         -> "Local worker"
    flag: It calls a small service you run.              -> "service you run"
    flag: You give this environment the access token.    -> "give this environment the access token"
    ok:   Cloud only, nothing on your PC.
    ok:   Don't paste the token in this chat.

``inability_claim_phrase`` reads a third set: a reply where the agent, as "I"
or "we" or a bare "Can't" opening a line, says it cannot do something. The
claim is already a negative, so the clause negations above do not apply; a
claim right after "nothing", "nobody" or "if" passes, and so does a finding
such as "I couldn't reproduce" or "I can't tell"::

    flag: I couldn't fire the routine on that account.  -> "I couldn't"
    flag: I'm unable to reach the host.                 -> "I'm unable to"
    flag: The browser is read-only for me.              -> "is read-only for me"
    ok:   Users can't see the draft.
    ok:   There is no way to know which run cached it.
    ok:   Nothing I can't redo.
    ok:   I couldn't reproduce the failure on main.

The rule behind every shape below: a wrong hold costs the agent one step, and
a wrong skip hides a step from the user. So an unclear line is flagged, and a
match is skipped only in the shapes this text names. The open tasks gate does
not call this reader for a quiet wake turn, as
``open_tasks_stop_gate.is_quiet_wake_turn`` reads one.

A match is skipped when its clause negates it. The clause is the text before
the match on the same line, back to a sentence mark, a comma, a semicolon, a
colon, a table bar, or one of the words and, but, so, then, and while. The read
looks 240 characters back for it. A line break always ends a clause, so
"Nothing on this list" wrapped onto "needs you." is flagged. A carriage return
counts as a line break. A paragraph that holds another character that ends a
line for ``str.splitlines``, such as a form feed or U+2028, is flagged at every
match, since readers do not agree on where its lines end.

The clause is read as words. A word is a run of characters with white space,
or an end of the paragraph, on each side. It counts only when all of it sits
inside the clause and it ends before the match. The asterisks and underscores
at its two ends are removed, and the rest must equal a negating word. So
"**No** item needs you." is skipped, and "No-reply inbox needs your record",
"(Nothing here needs you.)", and "Nothing*needs you." are flagged. Three shapes
negate a match:

- nothing, none, or nobody anywhere in the clause;
- no, neither, or nor as the first word of the clause, also after "there is",
  "there are", "there was", or "there were";
- not, never, without, "no longer", or a word ending in n't (with a straight
  or a curly apostrophe), with up to three words between it and the match.

The first word of a clause is the first one after its markers. A marker is a
word that holds only hyphens, plus signs, hash marks, greater-than signs,
digits, parentheses, and square brackets, or nothing, once the emphasis marks
at its ends are removed, as in "- [ ] No open item needs you." and
"**1)** No reviewer needs your approval." When the 240 characters hold no clause break
and do not reach the start of the paragraph, the clause start is out of view.
Then the second shape does not apply and "say when" does not count.

A match is skipped too when it is a label with nothing under it. The label
form is closed, it sits on one line, and it reads in this order::

    the match                         Action required
    a colon or a dash                 :
    none, nothing, n/a,               none
      "no action", "no actions",
      "no step", or "no steps"
    then, when present: needed,       at this time
      required, "for now",
      "at this time", or "right now"
    then, when present: one full      .
      stop, exclamation mark, or
      question mark
    the end of the line

Up to eight spaces, tabs, or Markdown emphasis marks may sit on each side of
the colon or dash, and up to three emphasis marks on each side of the closing
mark, as in ``**Action required:** none.`` Every other wording after a match is
flagged: "Action required: NO_PROXY must list the host", "blocked on you - nothing
else is holding it", "Action required: none. Merge item 12 first.", "Action
required: no", where a bare no can be an answer or an abbreviation, a
"What needs you" heading over a paragraph that says "Nothing.", and a match
that a line break splits, as in "Action" on one line and "required: none." on
the next.

"Say when" counts only at the start of its clause, where it is an instruction.
The words before it are read with the marker characters, full stops, and
emphasis marks at their ends removed. A word with no letter left is passed
over, and the rest must be nothing, the word please, the word just, or both
in that order, read with case folding. So "- [ ] Say when" counts, and "- [x] Say when" and "The docs
say when" do not. That rule covers "say" with white space right after it. With
an emphasis mark or the closing part of a link right after "say", the phrase
counts wherever it sits, as in "The docs **say** when" and "- [x] [Say](link)
when".

The words of a phrase are joined by white space. Up to three asterisks,
underscores, or opening square brackets may sit on each side of that white
space, so "needs **your** approval" and "waiting on [you](link)" count, and so
does "_needs your_ merge". The closing part of a link may sit before the white
space too. That part is a closing square bracket, alone or with a target in
parentheses or a label in square brackets after it, and then up to three
asterisks or underscores. So "[needs](link) your approval", "[needs][1] your
approval", and "**[You](link)** need to" count. The target or label holds no
white space and at most 256 characters. A target ends at its first closing
parenthesis, and a label at its first closing square bracket. So a link with
a title, as in ``[needs](link "title") your``, breaks the phrase, and so does
a target with parentheses inside it, as in
``[needs](https://example.com/A_(b)) your``, or a label with square brackets
inside it. Every place a phrase can
start is read, also inside another phrase. In Markdown an inline HTML tag or a
character entity between two words of a phrase breaks it.

These shapes read words. They do not read grammar, so a line can hold a
negating word in the same clause and still hand over a step, and that line is
skipped. The gate reads the whole reply and every sent file, and one phrase
outside the shapes is enough to flag the line.

Fences, HTML blocks, quoted paragraphs, and code spans are left out of Markdown
and plain text first, and each paragraph is read on its own. A code span reads
as a space between the words of a phrase. Everywhere else it reads as U+FFFC,
a character that is no letter and no white space, and one in the text itself
reads the same way. A match is flagged when a run of characters with no white
space holds that character joined to others, as in ``Not`-`e`` and "api`/`web".
That rule comes before the three negating shapes and the "say when" rule, so
it holds a match they would skip. The label form is read first, so a joined
run before "Action required: none." leaves it skipped. The runs are read in
the text the match looks back over: from the last clause break, or from 240
characters back when no break is that near, up to the match. So the part of a
word after a full stop counts, as in ``Done.`x`a No item needs you.``, and so
does a word that touches the match, as in ``It isn't a b c d`x`needs you.``
The asterisks and underscores at the two ends of a run are removed first, so
``No **`x`** item needs you.`` is skipped. The label form does not reach
across a code span, so "Action required: none." with a code span after it is
flagged.

An HTML file is read as its text, one block at a time, with every tag removed
and the contents of script, style, template, title, textarea, noscript, code,
pre, and blockquote elements left out. White space in the HTML source counts
as one space, a ``br`` as a line break, and an inline ``code`` element as
U+FFFC. Each block is read a second time with that character removed, so a
phrase that a ``code`` element splits still counts. A U+FFFC in the page text
itself is read as U+FFFD, which no reading removes. A hidden attribute and a style that hides an element are not read, so
that text still counts.
"""

from __future__ import annotations

import itertools
import re
import sys
from collections.abc import Iterable
from html.parser import HTMLParser
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from final_reply_gate import prose_paragraphs_with_code_as
from hooks_constants.open_tasks_stop_gate_constants import UTF8_ENCODING
from hooks_constants.setup_project_paths_constants import DECODE_ERRORS_POLICY
from hooks_constants.user_step_wording_constants import (
    ALL_ABSENCE_WORDS,
    ALL_CLAUSE_OPENING_NEGATORS,
    ALL_CONTRACTED_NEGATOR_ENDINGS,
    ALL_HEADING_MARKS,
    ALL_HTML_FILE_SUFFIXES,
    ALL_HTML_HEADING_TAGS,
    ALL_HTML_HIDDEN_TAGS,
    ALL_HTML_INLINE_TAGS,
    ALL_INSTRUCTION_OPENERS,
    ALL_LATE_NEGATORS,
    ALL_SENT_TEXT_FILE_SUFFIXES,
    ALL_THERE_VERBS,
    ASK_OPENER_PATTERN,
    ASK_PATTERN,
    BARE_IMPERATIVE_PATTERN,
    BINARY_READ_MODE,
    CLAUSE_BREAK_PATTERN,
    CLAUSE_LEAD_WINDOW_CHARACTERS,
    CLAUSE_WORD_PATTERN,
    CODE_SPAN_SPACE,
    CODE_SPAN_STAND_IN,
    EMPHASIS_MARKS,
    HTML_BLOCK_SEPARATOR,
    HTML_CHECKBOX_INPUT_TYPE,
    HTML_INPUT_TAG,
    HTML_INPUT_TYPE_ATTRIBUTE,
    HTML_LINE_BREAK_TAG,
    HTML_LITERAL_STAND_IN_TEXT,
    HTML_SOURCE_SPACE,
    HTML_SOURCE_SPACE_PATTERN,
    LINE_BREAK,
    LINE_ENDING_PATTERN,
    MARKER_WORD_PATTERN,
    MAXIMUM_SENT_FILE_BYTES,
    MAXIMUM_WORDS_AFTER_LATE_NEGATOR,
    OPENER_MARKER_CHARACTERS,
    NEGATED_TAIL_PATTERN,
    ODD_LINE_END_PATTERN,
    INABILITY_CLAIM_PATTERN,
    INABILITY_DOUBLE_NEGATIVE_WORDS,
    OBJECT_ASK_OPENER_PATTERN,
    OPEN_QUESTION_WORD_PATTERN,
    OPERATOR_ROUTE_PATTERN,
    PHRASE_GROUP,
    ALL_NO_LONGER_WORDS,
    THERE_WORD,
    QUESTION_END_PATTERN,
    SENTENCE_BREAK_PATTERN,
    USER_STEP_PATTERN,
    WORD_RUN_PATTERN,
)


def waiting_phrase_in_prose(prose_text: str) -> str | None:
    """Return the first phrase in the prose that says something waits on the user, or None.

    ::

        >>> waiting_phrase_in_prose("The key is set. Two items need you.")
        'need you'
        >>> waiting_phrase_in_prose("Nothing else is waiting on you.") is None
        True

    Each match looks back over a fixed window for its clause, so a long text
    reads in time that grows with its length.
    """
    return step_phrase_in_prose(prose_text, USER_STEP_PATTERN)


def step_phrase_in_prose(prose_text: str, step_pattern: re.Pattern[str]) -> str | None:
    """Return the first phrase the pattern finds in the prose whose clause does not negate it, or None.

    ::

        >>> step_phrase_in_prose("Run the worker on your PC.", OPERATOR_ROUTE_PATTERN)
        'your PC'
        >>> step_phrase_in_prose("Nothing runs on your PC.", OPERATOR_ROUTE_PATTERN) is None
        True
    """
    clause_text = LINE_ENDING_PATTERN.sub(LINE_BREAK, prose_text)
    phrase_text = clause_text.replace(CODE_SPAN_STAND_IN, CODE_SPAN_SPACE)
    has_odd_line_end = ODD_LINE_END_PATTERN.search(clause_text) is not None
    for each_match in step_pattern.finditer(phrase_text):
        if has_odd_line_end or _hands_over_a_step(clause_text, each_match):
            return each_match.group(PHRASE_GROUP)
    return None


def _clause_start(prose_text: str, phrase_start: int) -> tuple[int, bool]:
    window_start = max(0, phrase_start - CLAUSE_LEAD_WINDOW_CHARACTERS)
    all_break_ends = [
        each_break.end() for each_break in CLAUSE_BREAK_PATTERN.finditer(prose_text, window_start, phrase_start)
    ]
    if all_break_ends:
        return all_break_ends[-1], True
    return window_start, window_start == 0


def _clause_words(prose_text: str, clause_start: int, phrase_start: int) -> list[str]:
    return [
        each_word.group().strip(EMPHASIS_MARKS).lower()
        for each_word in CLAUSE_WORD_PATTERN.finditer(prose_text, clause_start, phrase_start)
        if each_word.end() < phrase_start
    ]


def _holds_a_negator(all_clause_words: list[str]) -> bool:
    if not ALL_ABSENCE_WORDS.isdisjoint(all_clause_words):
        return True
    all_late_words = all_clause_words[-(MAXIMUM_WORDS_AFTER_LATE_NEGATOR + 1) :]
    if any(
        each_word in ALL_LATE_NEGATORS or each_word.endswith(ALL_CONTRACTED_NEGATOR_ENDINGS)
        for each_word in all_late_words
    ):
        return True
    all_no_longer_reach = all_clause_words[-(MAXIMUM_WORDS_AFTER_LATE_NEGATOR + len(ALL_NO_LONGER_WORDS)) :]
    return ALL_NO_LONGER_WORDS in itertools.pairwise(all_no_longer_reach)


def _opens_with_a_negator(all_clause_words: list[str]) -> bool:
    all_lead_words = itertools.dropwhile(MARKER_WORD_PATTERN.fullmatch, all_clause_words)
    first_word = next(all_lead_words, None)
    if first_word == THERE_WORD and next(all_lead_words, None) in ALL_THERE_VERBS:
        first_word = next(all_lead_words, None)
    return first_word in ALL_CLAUSE_OPENING_NEGATORS


def _opens_an_instruction(all_clause_words: list[str]) -> bool:
    all_bare_words = (each_word.strip(OPENER_MARKER_CHARACTERS).casefold() for each_word in all_clause_words)
    all_lettered_words = tuple(each_word for each_word in all_bare_words if any(map(str.isalpha, each_word)))
    return all_lettered_words in ALL_INSTRUCTION_OPENERS


def _holds_a_joined_code_span(prose_text: str, clause_start: int, phrase_start: int) -> bool:
    all_word_runs = (
        each_run.strip(EMPHASIS_MARKS) for each_run in WORD_RUN_PATTERN.findall(prose_text, clause_start, phrase_start)
    )
    return any(CODE_SPAN_STAND_IN in each_run and each_run.strip(CODE_SPAN_STAND_IN) for each_run in all_word_runs)


def _hands_over_a_step(clause_text: str, phrase_match: re.Match[str]) -> bool:
    phrase_start = phrase_match.start(PHRASE_GROUP)
    phrase = phrase_match.group(PHRASE_GROUP)
    is_phrase_on_one_line = LINE_BREAK not in phrase
    if is_phrase_on_one_line and NEGATED_TAIL_PATTERN.match(clause_text, phrase_match.end(PHRASE_GROUP)):
        return False
    clause_start, is_clause_start_in_view = _clause_start(clause_text, phrase_start)
    if _holds_a_joined_code_span(clause_text, clause_start, phrase_start):
        return True
    all_clause_words = _clause_words(clause_text, clause_start, phrase_start)
    if _holds_a_negator(all_clause_words):
        return False
    is_bare_imperative = BARE_IMPERATIVE_PATTERN.match(phrase) is not None
    if not is_clause_start_in_view:
        return not is_bare_imperative
    if _opens_with_a_negator(all_clause_words):
        return False
    return not is_bare_imperative or _opens_an_instruction(all_clause_words)


def waiting_phrase(shown_text: str) -> str | None:
    """Return the first phrase in Markdown or plain text that says something waits on the user, or None."""
    line_fed_text = LINE_ENDING_PATTERN.sub(LINE_BREAK, shown_text)
    return _first_waiting_phrase(prose_paragraphs_with_code_as(line_fed_text, CODE_SPAN_STAND_IN))


def _puts_a_question(prose_block: str) -> bool:
    """Return True when the block asks a question it does not answer itself.

    ::

        "Merge it now? Both checks are green."    -> True
        "Which branch is the base?"               -> True
        "Why did it fail? The cache was stale."   -> False, the block answers it
        "**What changed?**"                       -> False, a heading
    """
    for each_mark in QUESTION_END_PATTERN.finditer(prose_block):
        all_breaks = [each.end() for each in SENTENCE_BREAK_PATTERN.finditer(prose_block, 0, each_mark.start())]
        sentence_start = all_breaks[-1] if all_breaks else 0
        is_open_question = OPEN_QUESTION_WORD_PATTERN.match(prose_block, sentence_start) is not None
        is_heading = prose_block.startswith(ALL_HEADING_MARKS, sentence_start)
        is_last = each_mark.end() == len(prose_block)
        if not is_open_question or (is_last and not is_heading):
            return True
    return False


def asks_the_user(shown_text: str) -> bool:
    """Return True when Markdown or plain text asks the user for an answer or a step.

    ::

        >>> asks_the_user("Ready to merge?")
        True
        >>> asks_the_user("Approve pull request 240, then I will merge it.")
        True
        >>> asks_the_user("Nothing for you to do.")
        False
    """
    line_fed_text = LINE_ENDING_PATTERN.sub(LINE_BREAK, shown_text)
    return any(
        _puts_a_question(each_block)
        or any(
            step_phrase_in_prose(each_block, each_pattern) is not None
            for each_pattern in (USER_STEP_PATTERN, ASK_PATTERN, ASK_OPENER_PATTERN, OBJECT_ASK_OPENER_PATTERN)
        )
        for each_block in prose_paragraphs_with_code_as(line_fed_text, CODE_SPAN_STAND_IN)
    )


def operator_route_phrase(shown_text: str) -> str | None:
    """Return the first phrase in Markdown or plain text that sends work to the user's computer, a secret, or a new service, or None.

    ::

        >>> operator_route_phrase("Local worker: it uploads the files.")
        'Local worker'
        >>> operator_route_phrase("Cloud only, nothing on your PC.") is None
        True
    """
    line_fed_text = LINE_ENDING_PATTERN.sub(LINE_BREAK, shown_text)
    all_phrases = (
        step_phrase_in_prose(each_block, OPERATOR_ROUTE_PATTERN)
        for each_block in prose_paragraphs_with_code_as(line_fed_text, CODE_SPAN_STAND_IN)
    )
    return next((each_phrase for each_phrase in all_phrases if each_phrase is not None), None)


def inability_claim_phrase(shown_text: str) -> str | None:
    """Return the first phrase in Markdown or plain text where the agent says it cannot do something, or None.

    ::

        >>> inability_claim_phrase("I couldn't fire the routine on that account.")
        "I couldn't"
        >>> inability_claim_phrase("The browser is read-only for me.")
        'is read-only for me'
        >>> inability_claim_phrase("A test that can't fail proves nothing.") is None
        True
        >>> inability_claim_phrase("There is no way to know which run cached it.") is None
        True
        >>> inability_claim_phrase("Without network access I can't fetch it.")
        "I can't"
        >>> inability_claim_phrase("I couldn't reproduce the failure on main.") is None
        True
    """
    line_fed_text = LINE_ENDING_PATTERN.sub(LINE_BREAK, shown_text)
    for each_block in prose_paragraphs_with_code_as(line_fed_text, CODE_SPAN_STAND_IN):
        phrase_text = each_block.replace(CODE_SPAN_STAND_IN, CODE_SPAN_SPACE)
        for each_match in INABILITY_CLAIM_PATTERN.finditer(phrase_text):
            all_words_before = phrase_text[: each_match.start()].split()
            word_before = all_words_before[-1].strip(EMPHASIS_MARKS).lower() if all_words_before else ""
            if word_before not in INABILITY_DOUBLE_NEGATIVE_WORDS:
                return each_match.group(PHRASE_GROUP)
    return None


def _first_waiting_phrase(all_blocks: Iterable[str]) -> str | None:
    all_phrases = (waiting_phrase_in_prose(each_block) for each_block in all_blocks)
    return next((each_phrase for each_phrase in all_phrases if each_phrase is not None), None)


def _is_checkbox(all_attributes: list[tuple[str, str | None]]) -> bool:
    return any(
        each_name == HTML_INPUT_TYPE_ATTRIBUTE
        and (each_value or "").strip().lower() == HTML_CHECKBOX_INPUT_TYPE
        for each_name, each_value in all_attributes
    )


class _VisibleTextParser(HTMLParser):
    def __init__(self, heading_mark: str, task_box_mark: str) -> None:
        super().__init__(convert_charrefs=True)
        self.all_text_runs: list[str] = []
        self.hidden_depth = 0
        self.heading_mark = heading_mark
        self.task_box_mark = task_box_mark

    def handle_starttag(self, tag: str, all_attributes: list[tuple[str, str | None]]) -> None:
        if tag in ALL_HTML_HIDDEN_TAGS:
            self.hidden_depth += 1
        if tag in ALL_HTML_HIDDEN_TAGS and tag in ALL_HTML_INLINE_TAGS:
            self.all_text_runs.append(CODE_SPAN_STAND_IN)
        if tag == HTML_LINE_BREAK_TAG:
            self.all_text_runs.append(LINE_BREAK)
        elif tag not in ALL_HTML_INLINE_TAGS:
            self.all_text_runs.append(HTML_BLOCK_SEPARATOR)
        if tag in ALL_HTML_HEADING_TAGS and not self.hidden_depth:
            self.all_text_runs.append(self.heading_mark)
        if tag == HTML_INPUT_TAG and not self.hidden_depth and _is_checkbox(all_attributes):
            self.all_text_runs.append(self.task_box_mark)

    def handle_endtag(self, tag: str) -> None:
        if tag in ALL_HTML_HIDDEN_TAGS and self.hidden_depth:
            self.hidden_depth -= 1
        if tag not in {HTML_LINE_BREAK_TAG, HTML_INPUT_TAG} and tag not in ALL_HTML_INLINE_TAGS:
            self.all_text_runs.append(HTML_BLOCK_SEPARATOR)

    def handle_data(self, data: str) -> None:
        if not self.hidden_depth:
            shown_data = data.replace(CODE_SPAN_STAND_IN, HTML_LITERAL_STAND_IN_TEXT)
            self.all_text_runs.append(HTML_SOURCE_SPACE_PATTERN.sub(HTML_SOURCE_SPACE, shown_data))


def html_visible_text(page_markup: str) -> str:
    """Return the text of an HTML page, with its tags removed.

    ::

        <h2>What needs you</h2><p>Add the <b>key</b>.</p>  -> "What needs you", "Add the key."
        <script>var needsYou = 1</script>                  -> nothing
        <code>needs you</code>                             -> nothing

    Script, style, template, title, textarea, noscript, code, pre, and
    blockquote contents are left out. A tag that is not an inline tag leaves a
    blank line, so a heading and the paragraph after it stay apart, and
    ``file_waiting_phrase`` reads each such block on its own. White space in
    the source becomes one space, and a ``br`` leaves a line break. Text under
    a hidden attribute or a hiding style is kept.
    """
    return _html_text_with_code_marks(page_markup).replace(CODE_SPAN_STAND_IN, "")


def _html_text_with_code_marks(
    page_markup: str, heading_mark: str = "", task_box_mark: str = ""
) -> str:
    text_parser = _VisibleTextParser(heading_mark, task_box_mark)
    text_parser.feed(page_markup)
    text_parser.close()
    return "".join(text_parser.all_text_runs)


def html_text_blocks(page_markup: str, heading_mark: str, task_box_mark: str = "") -> list[str]:
    """Return the shown text of an HTML page as blocks, with a mark before each heading.

    ::

        <h2>Open questions</h2><p>Pick one.</p> with "# "  -> ["# Open questions", "Pick one."]
        <p>Run <code>x</code> now.</p>                    -> ["Run \\ufffc now."]
        <li><input type="checkbox"> Saved?</li> with "- [ ] " -> ["- [ ]  Saved?"]

    The blocks are the ones ``file_waiting_phrase`` reads. The text of a code
    element stays as the object replacement character.

    Args:
        page_markup: The HTML source of the page.
        heading_mark: The text put before the text of each h1 to h6 element.
        task_box_mark: The text put where a checkbox ``input`` element sits.

    Returns:
        Each block that holds shown text, with the white space at its ends removed.
    """
    all_blocks = _html_text_with_code_marks(page_markup, heading_mark, task_box_mark).split(
        HTML_BLOCK_SEPARATOR
    )
    return [each_block.strip() for each_block in all_blocks if each_block.strip()]


def is_html_file_path(file_path_text: str) -> bool:
    """Return True when the path ends in .html or .htm, in any letter case.

    >>> is_html_file_path("page.HTML")
    True
    >>> is_html_file_path("notes.md")
    False
    """
    return Path(file_path_text).suffix.lower() in ALL_HTML_FILE_SUFFIXES


def sent_file_location(file_path_text: str, working_directory: object) -> Path | None:
    """Return the regular Markdown, text, or HTML file a sent path names, or None.

    ::

        "notes.md" with cwd "/work"  -> Path("/work/notes.md"), when it is a file
        "/tmp/shot.png"              -> None

    A path that is not absolute is resolved from the working directory. A path
    with another suffix, and a path that is no regular file (a pipe, a device,
    a directory, a missing file), give None.
    """
    file_path = Path(file_path_text)
    if not file_path.is_absolute() and isinstance(working_directory, str):
        file_path = Path(working_directory) / file_path
    if file_path.suffix.lower() not in ALL_SENT_TEXT_FILE_SUFFIXES:
        return None
    try:
        return file_path if file_path.is_file() else None
    except (OSError, ValueError):
        return None


def sent_file_text(file_path_text: str, working_directory: object) -> str | None:
    """Return the text of a Markdown, text, or HTML file sent to the user, or None.

    ::

        "notes.md" with cwd "/work"  -> the text of /work/notes.md
        "/tmp/page.html"             -> the page source
        "/tmp/shot.png"              -> None

    A path that is not absolute is read from the working directory. A file with
    another suffix, a path that is no regular file (a pipe, a device, a
    directory), a file over the size limit, and a file that cannot be read give
    None. The read stops one byte past the size limit.

    Args:
        file_path_text: The path the tool call names.
        working_directory: The session's ``cwd`` from the hook payload.

    Returns:
        The file text decoded as UTF-8 with bad bytes replaced, or None.
    """
    file_path = sent_file_location(file_path_text, working_directory)
    if file_path is None:
        return None
    try:
        with file_path.open(BINARY_READ_MODE) as sent_file:
            file_bytes = sent_file.read(MAXIMUM_SENT_FILE_BYTES + 1)
    except (OSError, ValueError):
        return None
    if len(file_bytes) > MAXIMUM_SENT_FILE_BYTES:
        return None
    return file_bytes.decode(UTF8_ENCODING, errors=DECODE_ERRORS_POLICY)


def file_waiting_phrase(file_path_text: str, working_directory: object) -> str | None:
    """Return the first waiting phrase in a text file the turn sent to the user, or None.

    The file is read through ``sent_file_text``, so each file it skips gives None.
    """
    file_text = sent_file_text(file_path_text, working_directory)
    if file_text is None:
        return None
    if is_html_file_path(file_path_text):
        all_blocks = _html_text_with_code_marks(file_text).split(HTML_BLOCK_SEPARATOR)
        return _first_waiting_phrase(
            each_reading for each_block in all_blocks for each_reading in (each_block, each_block.replace(CODE_SPAN_STAND_IN, ""))
        )
    return waiting_phrase(file_text)
