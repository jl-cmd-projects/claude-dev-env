"""Read a batch file, parse it and settle every record."""

from pathlib import Path

from ledgerflow.config.constants import FAILURE_EXIT_CODE, SUCCESS_EXIT_CODE
from ledgerflow.ingest.parser import parse_record
from ledgerflow.ingest.reader import read_lines
from ledgerflow.pipeline.settlement import settle_batch


def run_pipeline(batch_path: Path) -> int:
    """Settle every record of one batch file.

    Args:
        batch_path: The batch file to settle.

    Returns:
        0 when every record settled, otherwise 1.
    """
    all_records = [parse_record(each_line) for each_line in read_lines(batch_path)]
    unsettled_count = settle_batch(all_records)
    return SUCCESS_EXIT_CODE if unsettled_count == 0 else FAILURE_EXIT_CODE
