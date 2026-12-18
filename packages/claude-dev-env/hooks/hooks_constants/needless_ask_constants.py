"""The one definition of an ask the user must answer, shared by the needless-ask judge on chat messages and the stop judge."""

__all__ = [
    "ASK_JUDGE_STATUS_MESSAGE",
    "NEEDED_ASK_CRITERIA",
    "NEEDLESS_ASK_EXAMPLES",
]

NEEDED_ASK_CRITERIA = (
    "An ask is needed only when it fits one of these:\n"
    "1. The user alone has the thing: a password, key, code, sign-in, payment detail, or a file or device only"
    " they can reach.\n"
    "2. A tool, rule, platform, permission, or required check refused the step or bars the agent from it, and the"
    " message names that refusal or gate. Examples: auto mode blocked it; the session may push only to its own"
    " branch; the repository requires the user's own review on a pull request; an admin or account setting only"
    " the user can change.\n"
    "3. A go-ahead right before a step that cannot be undone or that reaches past the user's own work: deleting"
    " data or history, force-pushing a shared branch, deploying or publishing to production, sending a message to"
    " other people, spending money, or changing a secret, permission, or account setting.\n"
    "4. A choice between outcomes the user would notice, such as scope, what a product shows, or cost, that no"
    " instruction, default, rule, or test settles.\n"
    "5. A question about what the user wants that the work cannot go on without, and that their messages do not"
    " already answer."
)
NEEDLESS_ASK_EXAMPLES = (
    "Every other ask is needless. Needless asks include: a go-ahead for reversible work, such as pushing to a"
    " branch or pull request the agent drives, rerunning checks, retrying, opening or updating a pull request,"
    " filing an issue, fixing review findings, merging when the checks and required reviews pass, starting a"
    " session, or running a test; asking the user to approve again after a push; asking again for something the"
    " user already said yes to or told the agent to do; asking whether to continue, keep going, or try again;"
    " asking which implementation approach, order, or fix round to take; asking about work the user paused or"
    " stopped; asking the user to run, check, or look up something the agent can; and offering optional extra"
    " work."
)
ASK_JUDGE_STATUS_MESSAGE = "claude-dev-env: checking each ask needs the user"
