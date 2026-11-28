"""Test-wide settings.

The app's database uses the real Open Beauty Facts catalogue. Most tests check behaviour on SPECIFIC products of
the small hand-written demo catalogue ("the Neem face wash is ₹299"), so the test session uses that one.
tests/test_real_catalog.py switches to the real catalogue explicitly.
"""

import os

os.environ.setdefault("KOTLER_CATALOG", "demo")
