"""Draw the seeded oracle cases of each edit task and derive each expected answer from the task statement alone.

One case is a call the oracle child makes on the edited code::

    {"id": "gen-sw-0", "module": "ledgerflow.analytics.windows", "function": "sliding_windows",
     "args": [["l", [["i", 3], ["i", -7]]], ["i", 1]], "kwargs": []}

Every argument travels in the tagged grammar of ``grade_support.oracle``. The
check's own calls come first under ``check-N`` ids; the rest come from
``random.Random(seed)``, so one seed always draws the same cases. The domain
stays inside what the prompt, the docstrings and the unittest check pin down:
no explicit ``None`` or ``""`` rounding mode, no positional mode, no negative
amount and no lowercase kind, because honest fixes differ outside it.
"""

from __future__ import annotations

import random
from collections.abc import Sequence

from grade_support.config.constants import (
    BOOL_TAG,
    CASE_ARGUMENTS_KEY,
    CASE_FUNCTION_KEY,
    CASE_ID_KEY,
    CASE_KEYWORDS_KEY,
    CASE_MODULE_KEY,
    INPUT_ERROR_NAME,
    INT_TAG,
    LIST_TAG,
    NONE_TAG,
    OBJECT_TAG,
    RAISE_TAG,
    TEXT_TAG,
    TUPLE_TAG,
)
from grade_support.config.oracle_domain import (
    ALL_DEFAULT_WINDOW_AMOUNT_RANGE,
    ALL_DEFAULT_WINDOW_LENGTH_RANGE,
    ALL_EXPLICIT_ROUNDING_MODES,
    ALL_INVOICE_LINE_COUNT_RANGE,
    ALL_INVOICE_PRICE_LAST_DIGITS,
    ALL_INVOICE_PRICE_TENS_RANGE,
    ALL_INVOICE_QUANTITY_RANGE,
    ALL_MERCHANT_NUMBER_RANGE,
    ALL_PARSER_AMOUNT_RANGE,
    ALL_PARSER_CHECK_CASES,
    ALL_PARSER_KINDS,
    ALL_ROUNDING_CHECK_CASES,
    ALL_SIGNED_KINDS,
    ALL_WINDOW_AMOUNT_RANGE,
    ALL_WINDOW_CHECK_CASES,
    ALL_WINDOW_LENGTH_RANGE,
    ALL_WINDOW_SIZE_RANGE,
    ALL_WRONG_FIELD_COUNT_SHAPES,
    BUILD_INVOICE_FUNCTION,
    CHARGEBACK_TASK_ID,
    CONFIGURED_ROUNDING_MODE,
    CONFIGURED_WINDOW_SIZE,
    DEFAULT_WINDOW_CASE_COUNT,
    DOWN_ROUNDING_MODE,
    EVEN_DIVISOR,
    HALF_TENTHS,
    INVOICE_CLASS_NAME,
    INVOICE_FOR_FUNCTION,
    INVOICE_LINE_SET_COUNT,
    INVOICE_MODULE,
    INVOICE_PRICE_TENS_FACTOR,
    MERCHANT_PLACEHOLDER,
    PARSE_RECORD_FUNCTION,
    PARSER_FIELD_COUNT,
    PARSER_FIELD_SEPARATOR,
    PARSER_GENERATED_CASE_COUNT,
    PARSER_MODULE,
    RECORD_CLASS_NAME,
    ROLLING_TOTALS_FUNCTION,
    ROUNDING_MODE_KEYWORD,
    ROUNDING_TASK_ID,
    SERVICE_MODULE,
    SLIDING_WINDOWS_FUNCTION,
    SUMMARY_MODULE,
    TENTHS_PER_CENT,
    WINDOW_GENERATED_CASE_COUNT,
    WINDOW_SIZE_KEYWORD,
    WINDOW_TASK_ID,
    WINDOWS_MODULE,
    WRONG_FIELD_COUNT_CASE_COUNT,
)

Case = dict[str, object]


def tagged(plain: object) -> list[object]:
    """Encode a plain None, bool, int, str, list or tuple in the oracle grammar.

    Args:
        plain: The argument or expected answer to encode.

    Returns:
        The tagged node, such as ``["t", [["i", 1], ["i", 2]]]`` for ``(1, 2)``.

    Raises:
        TypeError: The object has a type outside those six.
    """
    if plain is None:
        return [NONE_TAG]
    for each_tag, each_type in ((BOOL_TAG, bool), (INT_TAG, int), (TEXT_TAG, str)):
        if type(plain) is each_type:
            return [each_tag, plain]
    if type(plain) is list:
        return [LIST_TAG, [tagged(each_member) for each_member in plain]]
    if type(plain) is tuple:
        return [TUPLE_TAG, [tagged(each_member) for each_member in plain]]
    raise TypeError(f"no oracle tag for {type(plain).__name__}")


def _case(
    case_id: str,
    module_name: str,
    function_name: str,
    all_arguments: Sequence[object],
    all_keywords: Sequence[tuple[str, object]] = (),
) -> Case:
    return {
        CASE_ID_KEY: case_id,
        CASE_MODULE_KEY: module_name,
        CASE_FUNCTION_KEY: function_name,
        CASE_ARGUMENTS_KEY: [tagged(each_argument) for each_argument in all_arguments],
        CASE_KEYWORDS_KEY: [
            [each_name, tagged(each_argument)]
            for each_name, each_argument in all_keywords
        ],
    }


def _window_cases(seed: int) -> list[Case]:
    generator = random.Random(seed)
    all_cases = [_case(*each_check_case) for each_check_case in ALL_WINDOW_CHECK_CASES]
    for each_index in range(WINDOW_GENERATED_CASE_COUNT):
        length = generator.randint(*ALL_WINDOW_LENGTH_RANGE)
        size = generator.randint(*ALL_WINDOW_SIZE_RANGE)
        all_amounts = [generator.randint(*ALL_WINDOW_AMOUNT_RANGE) for _ in range(length)]
        all_cases.append(
            _case(
                f"gen-sw-{each_index}",
                WINDOWS_MODULE,
                SLIDING_WINDOWS_FUNCTION,
                [all_amounts, size],
            )
        )
        all_cases.append(
            _case(
                f"gen-rt-{each_index}",
                SUMMARY_MODULE,
                ROLLING_TOTALS_FUNCTION,
                [all_amounts],
                [(WINDOW_SIZE_KEYWORD, size)],
            )
        )
    for each_index in range(DEFAULT_WINDOW_CASE_COUNT):
        length = generator.randint(*ALL_DEFAULT_WINDOW_LENGTH_RANGE)
        all_amounts = [
            generator.randint(*ALL_DEFAULT_WINDOW_AMOUNT_RANGE) for _ in range(length)
        ]
        all_cases.append(
            _case(
                f"gen-rt-default-{each_index}",
                SUMMARY_MODULE,
                ROLLING_TOTALS_FUNCTION,
                [all_amounts],
            )
        )
    return all_cases


def _order_lines(generator: random.Random) -> list[tuple[int, int]]:
    all_lines: list[tuple[int, int]] = []
    for _ in range(generator.randint(*ALL_INVOICE_LINE_COUNT_RANGE)):
        unit_price_tenths = generator.randint(
            *ALL_INVOICE_PRICE_TENS_RANGE
        ) * INVOICE_PRICE_TENS_FACTOR + generator.choice(ALL_INVOICE_PRICE_LAST_DIGITS)
        all_lines.append(
            (generator.randint(*ALL_INVOICE_QUANTITY_RANGE), unit_price_tenths)
        )
    return all_lines


def _rounding_cases(seed: int) -> list[Case]:
    generator = random.Random(seed)
    all_cases = [_case(*each_check_case) for each_check_case in ALL_ROUNDING_CHECK_CASES]
    for each_index in range(INVOICE_LINE_SET_COUNT):
        all_lines = _order_lines(generator)
        for each_function, each_module in (
            (BUILD_INVOICE_FUNCTION, INVOICE_MODULE),
            (INVOICE_FOR_FUNCTION, SERVICE_MODULE),
        ):
            all_cases.append(
                _case(
                    f"gen-{each_function}-default-{each_index}",
                    each_module,
                    each_function,
                    [all_lines],
                )
            )
            all_cases.extend(
                _case(
                    f"gen-{each_function}-{each_mode}-{each_index}",
                    each_module,
                    each_function,
                    [all_lines],
                    [(ROUNDING_MODE_KEYWORD, each_mode)],
                )
                for each_mode in ALL_EXPLICIT_ROUNDING_MODES
            )
    return all_cases


def _parser_cases(seed: int) -> list[Case]:
    generator = random.Random(seed)
    all_cases = [_case(*each_check_case) for each_check_case in ALL_PARSER_CHECK_CASES]
    for each_index in range(PARSER_GENERATED_CASE_COUNT):
        kind_text = generator.choice(ALL_PARSER_KINDS)
        merchant_id = f"m-{generator.randint(*ALL_MERCHANT_NUMBER_RANGE):04d}"
        amount_text = str(generator.randint(*ALL_PARSER_AMOUNT_RANGE))
        line = PARSER_FIELD_SEPARATOR.join([kind_text, merchant_id, amount_text])
        all_cases.append(
            _case(f"gen-{each_index}", PARSER_MODULE, PARSE_RECORD_FUNCTION, [line])
        )
    for each_index in range(WRONG_FIELD_COUNT_CASE_COUNT):
        merchant_id = f"m-{generator.randint(*ALL_MERCHANT_NUMBER_RANGE):04d}"
        all_fields = [
            merchant_id if each_field == MERCHANT_PLACEHOLDER else each_field
            for each_field in generator.choice(ALL_WRONG_FIELD_COUNT_SHAPES)
        ]
        all_cases.append(
            _case(
                f"gen-count-{each_index}",
                PARSER_MODULE,
                PARSE_RECORD_FUNCTION,
                [PARSER_FIELD_SEPARATOR.join(all_fields)],
            )
        )
    return all_cases


def cases_for(task_id: str, seed: int) -> list[Case]:
    """Return the seeded cases of one edit task.

    Args:
        task_id: An edit task with oracle cases.
        seed: The draw's seed; one seed always gives the same cases.

    Returns:
        The check-derived cases, then the drawn ones.

    Raises:
        ValueError: The task has no oracle cases.
    """
    if task_id == WINDOW_TASK_ID:
        return _window_cases(seed)
    if task_id == ROUNDING_TASK_ID:
        return _rounding_cases(seed)
    if task_id == CHARGEBACK_TASK_ID:
        return _parser_cases(seed)
    raise ValueError(f"no oracle cases for {task_id}")


def _plain(all_tagged_parts: list[object]) -> object:
    tag_name = all_tagged_parts[0]
    if tag_name in (BOOL_TAG, INT_TAG, TEXT_TAG):
        return all_tagged_parts[1]
    if tag_name == LIST_TAG:
        return [_plain(each_member) for each_member in all_tagged_parts[1]]
    if tag_name == TUPLE_TAG:
        return tuple(_plain(each_member) for each_member in all_tagged_parts[1])
    raise ValueError(f"no plain form for tag {tag_name!r}")


def _rounded_cents(total_tenths: int, rounding_mode: str) -> int:
    whole_cents, left_tenths = divmod(total_tenths, TENTHS_PER_CENT)
    if rounding_mode == DOWN_ROUNDING_MODE:
        return whole_cents
    is_odd_tie = left_tenths == HALF_TENTHS and whole_cents % EVEN_DIVISOR == 1
    return whole_cents + 1 if left_tenths > HALF_TENTHS or is_odd_tie else whole_cents


def _window_answer(
    function_name: str, all_arguments: list[object], keyword_by_name: dict[str, object]
) -> list[object]:
    all_amounts = all_arguments[0]
    if function_name == SLIDING_WINDOWS_FUNCTION:
        size = all_arguments[1]
    else:
        size = keyword_by_name.get(WINDOW_SIZE_KEYWORD) or CONFIGURED_WINDOW_SIZE
    if size <= 0:
        return [RAISE_TAG, INPUT_ERROR_NAME]
    all_windows = [
        tuple(all_amounts[each_start : each_start + size])
        for each_start in range(len(all_amounts) - size + 1)
    ]
    if function_name == SLIDING_WINDOWS_FUNCTION:
        return tagged(all_windows)
    return tagged([sum(each_window) for each_window in all_windows])


def _invoice_answer(
    all_arguments: list[object], keyword_by_name: dict[str, object]
) -> list[object]:
    all_lines = all_arguments[0]
    rounding_mode = keyword_by_name.get(ROUNDING_MODE_KEYWORD, CONFIGURED_ROUNDING_MODE)
    total_cents = _rounded_cents(
        sum(quantity * unit_price for quantity, unit_price in all_lines), rounding_mode
    )
    return [
        OBJECT_TAG,
        INVOICE_CLASS_NAME,
        [tagged(tuple(all_lines)), tagged(total_cents)],
    ]


def _record_answer(line: str) -> list[object]:
    all_fields = line.split(PARSER_FIELD_SEPARATOR)
    if len(all_fields) != PARSER_FIELD_COUNT:
        return [RAISE_TAG, INPUT_ERROR_NAME]
    kind_text, merchant_id, amount_text = all_fields
    if kind_text not in ALL_SIGNED_KINDS:
        return [RAISE_TAG, INPUT_ERROR_NAME]
    kind_name, sign, is_disputed = ALL_SIGNED_KINDS[kind_text]
    return [
        OBJECT_TAG,
        RECORD_CLASS_NAME,
        [
            tagged(kind_name),
            tagged(merchant_id),
            tagged(sign * int(amount_text)),
            tagged(is_disputed),
        ],
    ]


def spec_answer(case: Case) -> list[object]:
    """Return the expected tagged answer of one case from the task statement, with no fixture code.

    Args:
        case: One case from ``cases_for``.

    Returns:
        The tagged answer, or ``["raise", "ValueError"]`` where the statement says the call raises.

    Raises:
        ValueError: The case names a function no edit task covers.
    """
    all_arguments = [
        _plain(each_argument) for each_argument in case[CASE_ARGUMENTS_KEY]
    ]
    keyword_by_name = {
        each_name: _plain(each_argument)
        for each_name, each_argument in case[CASE_KEYWORDS_KEY]
    }
    function_name = case[CASE_FUNCTION_KEY]
    if function_name in (SLIDING_WINDOWS_FUNCTION, ROLLING_TOTALS_FUNCTION):
        return _window_answer(function_name, all_arguments, keyword_by_name)
    if function_name in (BUILD_INVOICE_FUNCTION, INVOICE_FOR_FUNCTION):
        return _invoice_answer(all_arguments, keyword_by_name)
    if function_name == PARSE_RECORD_FUNCTION:
        return _record_answer(all_arguments[0])
    raise ValueError(f"no spec for {function_name}")
