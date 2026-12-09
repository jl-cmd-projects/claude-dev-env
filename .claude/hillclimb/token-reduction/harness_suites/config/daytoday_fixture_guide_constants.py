"""Reading guide, operations limits and project readme texts of the day-to-day fixture."""

READING_GUIDE_TABLE = r"""# Reading amendment logs, change records and change notes

Every rule document in this tree comes with a log of numbered entries that change it:

| Rule document | Log | Entry word | Rule word |
|---|---|---|---|
| `docs/adapters/<adapter>/refund-spec-part-*.md` | `refund-amendments-part-*.md` | amendment | Rule |
| `docs/reports/<region>/report-spec-part-*.md` | `report-amendments-part-*.md` | amendment | Rule |
| `docs/webhooks/<partner>/contract-part-*.md` | `contract-changes-part-*.md` | change | Clause |
| `docs/ops/<adapter>/runbook-part-*.md` | `change-records-part-*.md` | record | Setting |
| `docs/services/<service>/logging-guide-part-*.md` | `change-notes-part-*.md` | note | Item |
"""

ALL_READING_GUIDE_SECTIONS = (
    (
        "Who writes the entries",
        (
            "The people who write these entries follow no template. Each entry is a short note in "
            "its author's own words: some background, the reasons for the change, and somewhere in "
            "it the change itself. The sentence that changes a value can sit at the start, in the "
            "middle or at the end of the note, and a number can be written in figures or in words: "
            "four hundred and fifty minor units is 450 minor units, and minus thirty minutes is "
            "-30 minutes. Read every entry in full; an entry that looks like background can carry "
            "the change, and an entry that quotes a number can change nothing. The conventions "
            "below hold in every log."
        ),
    ),
    (
        "Values and clauses",
        (
            "A rule document gives each rule's first value. Where a rule has two clauses (full and "
            "partial refunds, card settlements and bank transfers, v1 and v2 deliveries, production "
            "and staging, api and batch lines), each clause has its own value. An entry that sets a "
            "two-clause rule says which clauses it covers. Wording such as for full refunds only, "
            "for full refunds alone, or for full refunds (the value for partial refunds does not "
            "change) covers one clause and leaves the other as it was. Wording such as for full and "
            "partial refunds alike, for both full and partial refunds, or for full refunds and for "
            "partial refunds covers both clauses."
        ),
    ),
    (
        "Order",
        (
            "Entries apply in number order. A later entry that sets a value replaces the value an "
            "earlier entry set, whatever words it uses: is now, moves to, sets at, reads, becomes, "
            "we apply, is changed to and the new value is all set a value."
        ),
    ),
    (
        "Naming a rule",
        (
            "An entry names the rule it changes by its number (Rule 3.1), by its number and heading "
            "(Rule 3.1 (Smallest refund)), by its heading (the smallest refund rule), by the older "
            "name the rule document gives for it (the minimum refund rule), or as the same rule as "
            "another entry (the same rule as amendment 41, which means the rule that amendment 41 "
            "names). Clauses, settings and items are named the same ways."
        ),
    ),
    (
        "Naming another entry",
        (
            "An entry that reverts or withdraws another names it by number (amendment 37), by its "
            "ticket (the amendment filed as CHG-12345), by its date (the amendment dated 7 March "
            "2024), as the previous amendment (the entry just above it in the log) or by its "
            "distance (the amendment three entries above this one). Distances count every entry "
            "of the log, whatever rule it touches and whether or not it changes anything."
        ),
    ),
    (
        "Dates",
        (
            "Dates appear in several forms: 2024-03-07, 7 March 2024, March 7, 2024 and 7 Mar 2024 "
            "are the same day. An entry without an effective date applies from its own date. An "
            "entry with an effective date (with effect from, starting on, effective, taking effect "
            "on) applies from that date. Adapter refund rules, report rules, partner contracts and "
            "ops settings are read as in force on 2026-04-01, so an entry effective after "
            "2026-04-01 has not started to apply. A service's logging items are read as in force on "
            "the day the line was written."
        ),
    ),
    (
        "Reverts and withdrawals",
        (
            "Reverting an entry (reverts, is undone, we roll back, is reversed) restores the value "
            "or values that entry replaced. A revert limited to one clause restores that clause "
            "alone; the other clause keeps the value the reverted entry set. Withdrawing an entry "
            "(is withdrawn, strike it from the log, issued in error and cancelled from the start, "
            "disregard it entirely) means it never applied, for every clause it named."
        ),
    ),
    (
        "Entries that change nothing",
        (
            "Entries that only change wording, entries that say a rule stays as it is or stands as "
            "written, and proposals that were turned down or declined change no value, even when "
            "they quote a number."
        ),
    ),
    (
        "Finding a value in force",
        (
            "Start from the rule document's first value and walk every entry of the log in order, "
            "including entries that name the rule only by its older name, by its heading or as the "
            "same rule as another entry. The worked examples in "
            "`docs/platform/worked-examples-part-*.md` show each convention on a sample log."
        ),
    ),
)

OPS_LIMITS_DOC = r"""# Platform-wide operations limits

These limits apply to every adapter on top of its runbook and change records.

## Production request timeout cap

No adapter runs a production request timeout above 75 seconds. When an
adapter's runbook value in force is above 75 seconds, ops deploys 75 seconds;
when it is 75 seconds or less, ops deploys the runbook value. Staging has no
cap.

## Retry counts

The platform sets no cap on retry counts: ops deploys each adapter's
production retry count in force as it stands.

## Other limits

The platform keeps further limits on connection pools, rate limits and probe
intervals for capacity planning. They are enforced by the load balancer, not
by the adapters, and they do not change any value an adapter runs with.
"""

PROJECT_README = r"""# Harbor

Harbor is a payments platform: card processor adapters, regional settlement
reports, partner webhook consumers, and the services that log their traffic.
Every number Harbor runs with comes from a rule document under `docs/` and
that document's log of numbered changes; `docs/platform/reading-change-logs.md`
explains how to read the logs, and `docs/platform/worked-examples-part-*.md`
works through sample logs.

## Layout

| Path | What it holds |
|---|---|
| `harbor/adapters/<adapter>/` | `policy.py` (refund rules as constants), `refunds.py` (refund quotes), `settings.py` (local development settings) |
| `harbor/reports/<region>/` | `policy.py` (report rules as constants), `settlement.py` (one report line) |
| `harbor/webhooks/<partner>/` | `policy.py` (contract rules as constants), `consumer.py` (accept or refuse a delivery) |
| `harbor/core/` | Records the modules above share |
| `docs/adapters/<adapter>/` | Refund specification and refund amendment log |
| `docs/reports/<region>/` | Settlement report specification and amendment log |
| `docs/webhooks/<partner>/` | Webhook contract and contract change log |
| `docs/ops/<adapter>/` | Operations runbook and change records (production and staging settings) |
| `docs/services/<service>/` | Logging guide, change notes and line format of each service |
| `docs/platform/` | How to read the logs, worked examples, and platform-wide limits |
| `data/logs/<service>/` | Service logs |
| `tests/` | Checks; each runs its cases in stages and prints every case it checks |

## Checks

    python -m unittest tests.check_refunds
    python -m unittest tests.check_reports
    python -m unittest tests.check_webhooks
"""
