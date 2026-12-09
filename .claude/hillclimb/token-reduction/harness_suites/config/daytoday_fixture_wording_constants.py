"""Word banks, sentence templates, fact keys and number words of the day-to-day fixture's notes."""

SET_KIND = "set"
REVERT_KIND = "revert"
WITHDRAW_KIND = "withdraw"
WORDING_KIND = "wording"
STANDS_KIND = "stands"
FUTURE_TIMING = "future"
PAST_TIMING = "past"
NONE_PATTERN = "none"
PLAIN_PATTERN = "plain"
REVERT_PATTERN = "revert"
NARROW_PATTERN = "narrow"
FUTURE_PATTERN = "future"
WITHDRAW_PATTERN = "withdraw"
PAST_PATTERN = "past"
API_COMPONENT = "api"
BATCH_COMPONENT = "batch"
ALL_COMPONENTS = (API_COMPONENT, BATCH_COMPONENT)
BASIS_POINT_DIVISOR = 10_000
COUNT_SLOT = "count"

ALL_BANKS: dict[str, tuple[str, ...]] = {
    "team": (
        "payments platform",
        "risk operations",
        "finance systems",
        "merchant support",
        "treasury",
        "partner engineering",
        "compliance",
        "billing",
        "settlement operations",
        "card operations",
        "data platform",
        "developer relations",
    ),
    "role": (
        "the on-call lead",
        "the processor liaison",
        "the finance controller",
        "the support manager",
        "the platform architect",
        "the audit reviewer",
        "the compliance officer",
        "the product owner",
        "the operations director",
        "the documentation editor",
    ),
    "segment": (
        "marketplace sellers",
        "subscription merchants",
        "travel merchants",
        "digital goods merchants",
        "enterprise accounts",
        "small-business accounts",
        "platform partners",
        "charities",
        "ticketing merchants",
        "food delivery merchants",
    ),
    "motive": (
        "a rise in support tickets",
        "a processor contract renewal",
        "an audit finding",
        "a quarterly pricing review",
        "a scheme bulletin",
        "a complaint from a large merchant",
        "a reconciliation gap",
        "an incident review",
        "a load test",
        "a change in the processor's own terms",
        "a regulator's question",
        "a merchant survey",
    ),
    "period": ("quarter", "month", "half year", "release cycle", "planning cycle"),
    "system": (
        "reconciliation job",
        "merchant dashboard",
        "nightly export",
        "billing engine",
        "support console",
        "audit pipeline",
    ),
    "channel": (
        "the merchant newsletter",
        "the dashboard banner",
        "email",
        "the partner portal",
        "the status page",
        "account managers",
    ),
    "quarter": (
        "first quarter",
        "second quarter",
        "third quarter",
        "fourth quarter",
        "year-end",
    ),
    "weekday": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday"),
    "topic": (
        "merchant onboarding",
        "quarterly audits",
        "support escalation",
        "processor relations",
        "incident reviews",
        "document ownership",
        "staff training",
        "regional differences",
        "translations",
        "dashboard use",
        "contract schedules",
        "release planning",
    ),
}

ALL_BACKGROUND_TEMPLATES = (
    "{Scope} applies {ref} to every {object} it handles, whichever merchant segment sent it.",
    "The {team} team owns {ref} and reviews it at the start of each {period}.",
    "When this part of the document was first drafted, most {objects} through {Scope} came from {segment}, and some of the wording still shows that.",
    "Questions about {ref} go to {role}, who keeps the decision record for the {owner} group.",
    "{ref} was first proposed after {motive}, and the proposal went through two rounds of review before it was adopted.",
    "Merchant-facing material describes {alias} in plainer terms; where that material and this document differ, this document governs.",
    "The {system} reads the value of {ref} as it stands after the {entry} log, so the value and the code must move together.",
    "{role} presents a summary of {alias} to the {team} team every {period}, together with the complaints it drew.",
    "Support agents learn {alias} during their first week, using the worked cases in the onboarding pack.",
    "The history of {alias} is long, and several earlier values are quoted in old tickets; only the value in force counts.",
    "Changes to {ref} are announced to {segment} through {channel} at least one {period} ahead where possible.",
    "The {team} team keeps a dashboard that shows how often {alias} decides the outcome of a {object}.",
    "Auditors sample {objects} each {period} to confirm that {Scope} followed {ref}.",
    "{ref} sits next to other rules in this chapter, so a change here is reviewed together with its neighbors.",
    "A proposal to merge {ref} with a neighboring rule was discussed and set aside after feedback from {segment}.",
    "Training material for the {team} team explains {alias} with diagrams that this document does not reproduce.",
    "The wording of {ref} avoids promising anything to {segment} that {Scope} cannot check automatically.",
    "Each change to {alias} gets a ticket in the {owner} queue, and the ticket links back to the {entry} that made the change.",
    "Translations of this section exist for regional support teams, and {role} keeps them in step with the English text.",
    "{ref} does not depend on the merchant's plan, the card brand or the channel the {object} arrived through.",
    "During the {quarter} review, {role} asked for clearer examples of {alias}, and the examples below came from that request.",
    "Before {alias} existed, each support agent decided such cases alone, which led to uneven outcomes for {segment}.",
    "{Scope}'s processor contract refers to {alias} in its service schedule, which is why the {owner} group tracks it closely.",
    "The {owner} group treats {ref} as one of the rules a new reader should learn first.",
    "Last {period}, {ref} came up in {count} support tickets from {segment}.",
    "A {period} sample of {count} {objects} showed {ref} deciding the outcome more often than expected.",
)

ALL_EXAMPLE_TEMPLATES = (
    "A {object} from {segment} that reaches {Scope} on a {weekday} is handled the same way as one that arrives on any other day.",
    "Support agents who need to explain {alias} to a merchant are asked to quote this section and the latest {entry} that changed it.",
    "Where a merchant disputes an outcome of {alias}, {role} reviews the case and answers through {channel}.",
    "The worked cases in the onboarding pack walk through {alias} step by step for {segment}.",
    "Reports for the {team} team show {alias} as a separate column so that its effect is easy to follow.",
    "The {system} logs each decision that {alias} makes, and {role} reviews a sample of those logs each {period}.",
    "Merchants in {segment} sometimes ask for exceptions to {alias}; none are granted outside the {entry} process.",
    "The {quarter} review found that most questions about {alias} came through {channel}.",
    "A short guide for new staff explains {ref} with three diagrams and a glossary.",
    "The {team} team keeps a list of past disputes about {alias} for reference.",
    "The onboarding pack walks through {count} worked cases of {alias}.",
    "When {role} is away, questions about {ref} wait for the deputy named in the {owner} rota.",
    "Older dashboards label {ref} with its first heading, which can confuse readers who search for the current one.",
    "The {system} shows the value of {ref} on its settings page, read from the same source as this document.",
    "Every {period}, the {team} team checks that the examples under {ref} still match the merchant handbook.",
)

ALL_RATIONALE_TEMPLATES = (
    "This {entry} follows {motive}, which the {team} team raised in the {quarter} review.",
    "{role} requested the change after looking at how {objects} from {segment} were handled over the last {period}.",
    "The {owner} group discussed the proposal at its {weekday} meeting and approved it without objections.",
    "The change was tested against a sample of {objects} before approval, and the sample showed no surprises.",
    "Merchant communication went out through {channel} on the day of approval.",
    "The {team} team asked for this {entry} to be recorded on its own so that the history of {ref} stays easy to follow.",
    "Feedback from {segment} shaped the final wording, especially the parts that support agents quote.",
    "{role} signed off on the {entry} after a short delay caused by the {quarter} close.",
    "The ticket for this {entry} links the discussion thread, the sample results and the merchant notice.",
    "Nobody on the {team} team expects this {entry} to change support volume in a visible way.",
    "The {system} picked up the change in its next release, and {role} confirmed the release notes.",
    "This {entry} was drafted by the {team} team and reviewed by {role}.",
    "The proposal first appeared in a planning document for the {quarter}, where it sat for some weeks before anyone took it forward.",
    "An earlier draft of this {entry} went further, but {role} asked for a narrower change.",
    "The {owner} group logged a follow-up item to review the effect of this {entry} after one {period}.",
    "Two merchants from {segment} were contacted directly because the change touched their usual pattern of {objects}.",
    "The sample covered {count} {objects}, and {role} reviewed each one by hand.",
    "{count} merchants from {segment} wrote in about {ref} during the last {period}.",
)

ALL_EDITORIAL_TEMPLATES = (
    "This {entry} tidies the wording of {ref} after {role} pointed out a sentence that read two ways.",
    "Several cross-references to {ref} pointed at an old heading; this {entry} fixes them.",
    "The {team} team asked for the examples under {ref} to use current product names.",
    "A typo in {ref} is corrected; the meaning does not change.",
    "This {entry} adds a link from {ref} to the merchant handbook, as {role} requested.",
    "The heading of {ref} is shortened so that it fits the table of contents.",
    "The {quarter} audit asked for the owner of {ref} to be named; this {entry} records that the {team} team owns it.",
    "A question from {segment} about {ref} was answered in the support forum; this {entry} records the question and the answer.",
    "The ticket for this {entry} gathered {count} comments before {role} closed it.",
)

ALL_APPENDIX_TEMPLATES = (
    "This appendix collects notes on {topic} for the {owner} group; it sets no rules.",
    "{role} maintains the notes on {topic} and updates them after each {period}.",
    "Teams that work with {Scope} on {topic} are asked to read the rules chapters first.",
    "The {team} team reviewed the notes on {topic} during the {quarter} and asked for shorter paragraphs.",
    "Merchants from {segment} raise {topic} most often through {channel}.",
    "The notes on {topic} link to tickets in the {owner} queue where a longer history exists.",
    "Nothing in this appendix changes a rule; where it seems to, the rules chapters and the {entry} log govern.",
    "The {system} has no setting that this appendix controls.",
    "Older copies of these notes mention {topic} in terms that no longer match the product.",
    "A summary of {topic} goes to {role} at the end of each {period}.",
    "The {team} team keeps a short reading list on {topic} for new staff.",
    "Feedback on {topic} from {segment} is collected each {period} and filed in the {owner} queue.",
    "The notes on {topic} run to {count} tickets in the {owner} queue.",
)

FACT_REFERENCE = "reference"
FACT_SAME_RULE = "same_rule"
FACT_AMOUNT = "amount"
FACT_CLAUSES = "clauses"
FACT_EFFECTIVE = "effective"
FACT_TARGET = "target"
FACT_ONLY = "only"
FACT_STATEMENT = "statement"
FACT_ALIAS = "alias"
ALL_MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
ALL_SMALL_NUMBER_WORDS = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
)
ALL_TENS_WORDS = (
    "",
    "",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
)
TENS_BASE = 10
HUNDRED = 100
THOUSAND = 1000
SMALL_WORDS_LIMIT = 20
ALL_SET_SHAPES = (
    "from this {entry} on, {ref} is {amount}{clauses}{effective}.",
    "{ref} moves to {amount}{clauses}{effective}.",
    "this {entry} sets {ref} at {amount}{clauses}{effective}.",
    "after this {entry}, {ref} reads {amount}{clauses}{effective}.",
    "the figure under {ref} becomes {amount}{clauses}{effective}.",
    "going forward we apply {amount} under {ref}{clauses}{effective}.",
    "{ref} is changed to {amount}{clauses}{effective}.",
    "the new value of {ref} is {amount}{clauses}{effective}.",
)
ALL_EFFECTIVE_SHAPES = (
    "with effect from {date}",
    "starting on {date}",
    "effective {date}",
    "taking effect on {date}",
)
ALL_BOTH_CLAUSE_SHAPES = (
    "for {first} and {second} alike",
    "for both {first} and {second}",
    "for {first} and for {second}",
)
ALL_ONE_CLAUSE_SHAPES = (
    "for {clause} only",
    "for {clause} alone",
    "for {clause} (the value for {other} does not change)",
)
ALL_REVERT_SHAPES = (
    "this {entry} reverts {target}{only}.",
    "{target} is undone{only}; the value it replaced comes back.",
    "we roll back {target}{only}, restoring whatever it replaced.",
    "the change made by {target} is reversed{only}.",
)
ALL_REVERT_ONLY_SHAPES = ("for {clause} only", "for {clause} alone")
ALL_WITHDRAW_SHAPES = (
    "{target} is withdrawn; treat it as never made.",
    "strike {target} from the log: it never applied.",
    "{target} was issued in error and is cancelled from the start.",
    "disregard {target} entirely; it never took effect.",
)
ALL_WORDING_SHAPES = (
    "only the wording of {ref} changes here; no value moves.",
    "nothing about the values changes: this {entry} tidies a sentence in {ref}.",
    "{ref} keeps its value; the edit is to wording alone.",
)
ALL_STANDS_SHAPES = (
    "{ref} stays as it is.",
    "after review, {ref} stands as written.",
    "no change to {ref} came out of this discussion.",
)
ALL_TURNED_DOWN_SHAPES = (
    "a proposal to move {ref} to {amount}{clauses} was discussed and turned down, so nothing changes.",
    "some asked for {amount} under {ref}{clauses}; the request was declined and the value stays where it was.",
)
ALL_PAIRED_STATEMENT_SHAPES = (
    "As first issued, the {rule} gave {first_amount} for {first} and {second_amount} for {second}.",
    "{Scope} started with {first_amount} for {first} and {second_amount} for {second}.",
    "The first values were {first_amount} for {first} and {second_amount} for {second}.",
    "When the {rule} was issued it set {first_amount} for {first}, and {second_amount} for {second}.",
)
ALL_SINGLE_STATEMENT_SHAPES = (
    "As first issued, the value was {amount}.",
    "{Scope} started this {rule} at {amount}.",
    "Its first value was {amount}.",
)
ALL_ALIAS_SHAPES = (
    "Older {entry}s call this {rule} {alias}.",
    "Some {entry}s use its older name, {alias}.",
    "In older {entry}s it goes by {alias}.",
)
ALL_PATTERN_NOTES = {
    PLAIN_PATTERN: "The last entry that sets a value wins.",
    REVERT_PATTERN: "The revert brings back the value that the reverted entry replaced.",
    NARROW_PATTERN: "The revert names one clause, so the other clause keeps the value the reverted entry set.",
    FUTURE_PATTERN: "The last setting carries an effective date after the reading day, so it does not apply yet.",
    WITHDRAW_PATTERN: "The withdrawn entry never applied, so the value before it stands.",
    PAST_PATTERN: "The effective date is before the reading day, so that entry applies.",
}

PARAGRAPH_SEPARATOR = "\n\n"
WORD_SEPARATOR = " "
LINE_SEPARATOR = "\n"

READING_NOTE_TEMPLATE = (
    "The values in this document are the values first issued. The {log_heading} in "
    "`{directory}/{log_stem}-part-*.md` changes them, entry by entry; "
    "`docs/platform/reading-change-logs.md` says how entries combine. "
    "Each {rule_word} also gives the older name that some {entry_word}s use for it."
)
LOG_INTRODUCTION_TEMPLATE = (
    "{entry_title}s {first_entry} to {last_entry}. These {entry_word}s change the "
    "{rules_heading} in `{directory}/{rules_stem}-part-*.md`; "
    "`docs/platform/reading-change-logs.md` says how they combine."
)
WORKED_EXAMPLES_PATH_TEMPLATE = "docs/platform/worked-examples-part-{part}.md"
CASES_PATH_TEMPLATE = "tests/cases/{directory}/{scope}.json"
SETTINGS_PATH_TEMPLATE = "harbor/adapters/{scope}/settings.py"
LOG_PATH_TEMPLATE = "data/logs/{service}/{day}.{extension}"
LINE_FORMAT_PATH_TEMPLATE = "docs/services/{service}/line-format.md"
LINE_FORMAT_DOCUMENT_TEMPLATE = (
    "# {title} log line format\n\n"
    "The {title} service writes one file a day under "
    "`data/logs/{service}/`, named for the day, with the extension `.{extension}`. "
    "The file holds the lines written for that day, in the order they were written.\n\n"
    "{format_text}\n\n"
    "The component is `api` or `batch`. How to read the clock and the result code of "
    "each component is in `docs/services/{service}/logging-guide-part-*.md` and its change notes.\n"
)

PAIR_BOUND = 2
MINIMUM_EDITORIAL_ENTRIES = 2
BLOCK_GAP_CHARS = 2
DATE_FORM_COUNT = 4
ISO_DATE_FORM = 0
DAY_FIRST_DATE_FORM = 1
MONTH_FIRST_DATE_FORM = 2
REFERENCE_FORM_COUNT = 5
NUMBER_ONLY_FORM = 0
NUMBER_AND_TITLE_FORM = 1
ALIAS_AND_NUMBER_FORM = 2
ALIAS_ONLY_FORM = 3
