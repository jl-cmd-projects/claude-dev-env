"""Command line commands: run a batch, summarize totals, price an order."""

import sys
from pathlib import Path

from ledgerflow.analytics.summary import format_summary, rolling_totals
from ledgerflow.billing.service import invoice_for
from ledgerflow.config.constants import (
    COMMAND_ARGUMENT_COUNT,
    ORDER_LINE_SEPARATOR,
    SUCCESS_EXIT_CODE,
    USAGE_EXIT_CODE,
    USAGE_TEXT,
)
from ledgerflow.ingest.reader import read_lines
from ledgerflow.pipeline.runner import run_pipeline


def main(all_arguments: list[str] | None = None) -> int:
    """Run one command.

    Args:
        all_arguments: Command name and input path, or None to read them from the process.

    Returns:
        The process exit code.
    """
    all_command_arguments = list(sys.argv[1:] if all_arguments is None else all_arguments)
    if len(all_command_arguments) != COMMAND_ARGUMENT_COUNT:
        print(USAGE_TEXT)
        return USAGE_EXIT_CODE
    command_name, input_path_text = all_command_arguments
    input_path = Path(input_path_text)
    if command_name == "run":
        return run_pipeline(input_path)
    if command_name == "summary":
        all_amounts = [int(each_line) for each_line in read_lines(input_path)]
        print(format_summary(rolling_totals(all_amounts)))
        return SUCCESS_EXIT_CODE
    if command_name == "invoice":
        all_order_lines = [
            (int(quantity_text), int(price_text))
            for quantity_text, price_text in (
                each_line.split(ORDER_LINE_SEPARATOR) for each_line in read_lines(input_path)
            )
        ]
        print(invoice_for(all_order_lines).total_cents)
        return SUCCESS_EXIT_CODE
    print(USAGE_TEXT)
    return USAGE_EXIT_CODE
