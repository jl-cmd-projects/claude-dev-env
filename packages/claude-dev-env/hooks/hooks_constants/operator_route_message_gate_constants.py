"""The marker name and deny reason for the operator route check on messages to the user."""

from __future__ import annotations

TOOL_INPUT_KEY = "tool_input"
MARKER_NAME = "operator_route_message"
MESSAGE_DIGEST_LENGTH = 24
MESSAGE_DIGEST_ENCODING = "utf-8"
DENY_REASON_TEMPLATE = (
    'This message sends work outside your environment ("{phrase}"): to the user\'s own computer, to a secret'
    " the user hands over, or to a service the user runs. It has not posted. Before that step reaches the user,"
    " check each route inside your environment: the connectors and their share, export, and download tools;"
    " the network allow-list, where one setting from the user opens a host; the skills and scripts already"
    " installed; and the browser. When a route works, take it, and ask the user only for the one setting or yes"
    " it needs. When no route works, send one short message that names each route you checked and what it"
    " returned. When the message sends no work to the user, send it again as it stands, and it goes through."
)
