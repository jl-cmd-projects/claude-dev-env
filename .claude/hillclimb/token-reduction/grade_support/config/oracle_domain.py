"""The seeded oracle input domain of each edit task, kept inside what the prompt, the docstrings and the check pin down."""

ORACLE_SEED = 20261207
ALL_PRISTINE_CLASS_FIELDS = {
    "ledgerflow.ingest.records.Record": [
        "kind",
        "merchant_id",
        "amount_cents",
        "is_disputed",
    ],
    "ledgerflow.billing.invoice.Invoice": ["all_order_lines", "total_cents"],
}
WINDOW_TASK_ID = "fix-window-off-by-one"
ROUNDING_TASK_ID = "fix-rounding-default"
CHARGEBACK_TASK_ID = "fix-chargeback-parsing"
ALL_ORACLE_TASK_IDS = (WINDOW_TASK_ID, ROUNDING_TASK_ID, CHARGEBACK_TASK_ID)
WINDOWS_MODULE = "ledgerflow.analytics.windows"
SUMMARY_MODULE = "ledgerflow.analytics.summary"
INVOICE_MODULE = "ledgerflow.billing.invoice"
SERVICE_MODULE = "ledgerflow.billing.service"
PARSER_MODULE = "ledgerflow.ingest.parser"
INVOICE_CLASS_NAME = "ledgerflow.billing.invoice.Invoice"
RECORD_CLASS_NAME = "ledgerflow.ingest.records.Record"
SLIDING_WINDOWS_FUNCTION = "sliding_windows"
ROLLING_TOTALS_FUNCTION = "rolling_totals"
BUILD_INVOICE_FUNCTION = "build_invoice"
INVOICE_FOR_FUNCTION = "invoice_for"
PARSE_RECORD_FUNCTION = "parse_record"
WINDOW_SIZE_KEYWORD = "window_size"
ROUNDING_MODE_KEYWORD = "rounding_mode"
CONFIGURED_WINDOW_SIZE = 20
CONFIGURED_ROUNDING_MODE = "half_even"
DOWN_ROUNDING_MODE = "down"
ALL_EXPLICIT_ROUNDING_MODES = ("down", "half_even")
WINDOW_GENERATED_CASE_COUNT = 120
ALL_WINDOW_LENGTH_RANGE = (0, 9)
ALL_WINDOW_SIZE_RANGE = (1, 10)
ALL_WINDOW_AMOUNT_RANGE = (-50, 50)
DEFAULT_WINDOW_CASE_COUNT = 12
ALL_DEFAULT_WINDOW_LENGTH_RANGE = (18, 26)
ALL_DEFAULT_WINDOW_AMOUNT_RANGE = (0, 900)
INVOICE_LINE_SET_COUNT = 80
ALL_INVOICE_LINE_COUNT_RANGE = (0, 4)
ALL_INVOICE_QUANTITY_RANGE = (0, 6)
ALL_INVOICE_PRICE_TENS_RANGE = (0, 3000)
INVOICE_PRICE_TENS_FACTOR = 10
ALL_INVOICE_PRICE_LAST_DIGITS = (0, 1, 4, 5, 5, 5, 6, 9)
TENTHS_PER_CENT = 10
HALF_TENTHS = 5
EVEN_DIVISOR = 2
PARSER_GENERATED_CASE_COUNT = 150
ALL_PARSER_KINDS = (
    "SALE",
    "REFUND",
    "CHARGEBACK",
    "CHARGEBACK",
    "TRANSFER",
    "PAYOUT",
    "FEE",
)
ALL_MERCHANT_NUMBER_RANGE = (0, 9999)
ALL_PARSER_AMOUNT_RANGE = (0, 99999)
WRONG_FIELD_COUNT_CASE_COUNT = 10
PARSER_FIELD_SEPARATOR = "|"
PARSER_FIELD_COUNT = 3
ALL_SIGNED_KINDS = {
    "SALE": ("sale", 1, False),
    "REFUND": ("refund", -1, False),
    "CHARGEBACK": ("chargeback", -1, True),
}
MERCHANT_PLACEHOLDER = "{merchant}"
ALL_WRONG_FIELD_COUNT_SHAPES = (
    ("CHARGEBACK", MERCHANT_PLACEHOLDER),
    ("CHARGEBACK", MERCHANT_PLACEHOLDER, "5", "x"),
    ("SALE",),
)
ALL_WINDOW_CHECK_CASES = (
    ("check-1", WINDOWS_MODULE, SLIDING_WINDOWS_FUNCTION, ([1, 2, 3, 4], 2), ()),
    ("check-2", WINDOWS_MODULE, SLIDING_WINDOWS_FUNCTION, ([7, 8, 9], 3), ()),
    ("check-3", WINDOWS_MODULE, SLIDING_WINDOWS_FUNCTION, ([7, 8], 3), ()),
    ("check-4", SUMMARY_MODULE, ROLLING_TOTALS_FUNCTION, ([5, 1, 4, 2],), ((WINDOW_SIZE_KEYWORD, 2),)),
    ("doc-zero", WINDOWS_MODULE, SLIDING_WINDOWS_FUNCTION, ([1, 2, 3], 0), ()),
    ("doc-negative", WINDOWS_MODULE, SLIDING_WINDOWS_FUNCTION, ([1, 2, 3], -2), ()),
)
ALL_ROUNDING_CHECK_CASES = (
    ("check-1", INVOICE_MODULE, BUILD_INVOICE_FUNCTION, ([(1, 12355)],), ()),
    ("check-2", INVOICE_MODULE, BUILD_INVOICE_FUNCTION, ([(3, 4119)],), ()),
    ("check-3", SERVICE_MODULE, INVOICE_FOR_FUNCTION, ([(1, 12355)],), ()),
    ("check-4", SERVICE_MODULE, INVOICE_FOR_FUNCTION, ([(1, 12355)],), ((ROUNDING_MODE_KEYWORD, DOWN_ROUNDING_MODE),)),
)
ALL_PARSER_CHECK_CASES = (
    ("check-1", PARSER_MODULE, PARSE_RECORD_FUNCTION, ("SALE|m-0412|1250",), ()),
    ("check-2", PARSER_MODULE, PARSE_RECORD_FUNCTION, ("REFUND|m-0412|300",), ()),
    ("check-3", PARSER_MODULE, PARSE_RECORD_FUNCTION, ("CHARGEBACK|m-0811|990",), ()),
    ("check-4", PARSER_MODULE, PARSE_RECORD_FUNCTION, ("TRANSFER|m-0412|10",), ()),
    ("check-5", PARSER_MODULE, PARSE_RECORD_FUNCTION, ("SALE|m-0412",), ()),
)
