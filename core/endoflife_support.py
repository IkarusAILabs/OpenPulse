"""One reading of endoflife.date's v0 ``support`` field.

``support`` is the end of *active* support, and its booleans are not
symmetric with ``eol``: endoflife.date renamed the field to ``eoas`` and its
v0 generator emits ``support = eoas`` for a date and ``support = !eoas`` for
a boolean (``_plugins/generate-api-v0.rb``). So ``support: true`` means
active support is still ongoing, ``support: false`` means it has ended with
no published date, and a date is the day it ends. ``eol: true`` still means
end of life.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from core.leadtime import parse_day

ACTIVE = "active"
ENDED = "ended"
UNKNOWN = "unknown"


def support_state(value: Any, today: date) -> tuple[str, date | None]:
    """Return ``(state, day)`` for a v0 ``support`` value.

    ``state`` is ``active``, ``ended`` or ``unknown``; ``day`` is the
    published end date when there is one.
    """
    if value is True:
        return ACTIVE, None
    if value is False:
        return ENDED, None
    day = parse_day(value)
    if day is None:
        return UNKNOWN, None
    return (ENDED if day <= today else ACTIVE), day
