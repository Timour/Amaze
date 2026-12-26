"""The library version this Amaze writes; an older Amaze's updater reads this file from a release."""

LIBRARY_VERSION = 12    # 12: every row and version list in one form; 11: a version's texture list
LIBRARY_VERSION_SINCE = "2.24.0"    # the first released Amaze that reads it, quoted by Check for Updates
DATABASE_FORMAT = 7    # `branding.LIBRARY_FORMAT`, the `format` of each database; a test holds them equal
RECORD_FORMAT = 4    # the `format` of each `<id>.json`
FORMAT_3_0 = (5, 5, 1)    # the three numbers at format 3.0; each step above one of them adds one to 3.x
FORMAT_2_0_0 = (6, 6, 2)    # what Amaze 2.0.0 wrote: a library, database or record below it is refused


def format_label(version: int, database: int = 0, record: int = 0) -> str:
    """The format the user reads: `3.<steps above 3.0>`."""
    steps = sum(max(0, int(found or base) - base)
                for found, base in zip((version, database, record), FORMAT_3_0))
    return "3.%d" % steps
