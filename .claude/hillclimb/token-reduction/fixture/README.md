# ledgerflow

A small payment settlement project. It reads batch files of sales, refunds and
chargebacks, settles each record with retries, keeps a journal per merchant and
reports rolling totals.

Run it with `python -m ledgerflow run|summary|invoice <path>`.

Settings come in layers under `ledgerflow/config/`: baseline values, then a
named profile, then the installation's own values.

Run every check with `python -m unittest discover -s tests -p "check_*.py" -t .`
from this folder. Run one check with `python -m unittest tests.check_windows`.

The `logs/` folder keeps settlement attempt logs from earlier runs.
