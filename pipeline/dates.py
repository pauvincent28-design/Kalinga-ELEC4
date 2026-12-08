"""Date reading for messy input files."""
from datetime import datetime

# Formats staff commonly type. The first match wins.
FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%d-%m-%Y", "%B %d, %Y", "%b %d, %Y")


def parse_any_date(text):
    """Return a date for any known format, or None."""
    text = (text or "").strip()
    for pattern in FORMATS:
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue                    # try the next format
    return None
