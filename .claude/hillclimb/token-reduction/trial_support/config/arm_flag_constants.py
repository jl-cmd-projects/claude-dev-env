"""Claude Code flags an arm may not pass, beside the ones in ``config/constants.py``.

They change which agents, plugins, directories or slash commands a session
loads, so two arms that differ in them compare more than the treatment. This
module sits outside the grader's imports, so adding a flag leaves
``grader_digest`` as it was.
"""

ALL_SESSION_SURFACE_FLAGS = (
    "--agent",
    "--agents",
    "--plugin-dir",
    "--add-dir",
    "--disable-slash-commands",
)
