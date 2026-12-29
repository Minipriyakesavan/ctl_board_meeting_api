"""The app's "today": the real date. APP_TODAY=YYYY-MM-DD fixes it (tests use this)."""

import os
from datetime import date


def today() -> date:
    value = os.environ.get("APP_TODAY", "real")
    return date.today() if value == "real" else date.fromisoformat(value)
