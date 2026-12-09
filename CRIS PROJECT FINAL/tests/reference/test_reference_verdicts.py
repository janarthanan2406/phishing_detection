"""The installed models must reproduce the verdicts recorded when the CRIS v3.1 models were built."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from check_models import run  # noqa: E402


def test_all_39_reference_verdicts_identical():
    same, total = run(verbose=False)
    assert total == 39
    assert same == total
