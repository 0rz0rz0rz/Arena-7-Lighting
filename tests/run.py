#!/usr/bin/env python3
"""Run the whole suite from the repo root: python3 tests/run.py

Offscreen (QT_QPA_PLATFORM=offscreen) and fully sandboxed: no window on the desktop, no
touch of the real daemon, config or presets. Prints passed/failed/skipped counts; a skipped
test is not a pass.
"""

import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
PLUGIN_TESTS = os.path.join(os.path.dirname(TESTS), "noctalia-plugin", "arena-7-lighting", "tests")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, TESTS)  # the test modules import host_support flatly, like Umbriel's tests


def main():
    suite = unittest.TestSuite()
    for folder in (TESTS, PLUGIN_TESTS):
        suite.addTests(unittest.TestLoader().discover(folder, pattern="test_*.py", top_level_dir=folder))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    failed = len(result.failures) + len(result.errors)
    skipped = len(result.skipped)
    passed = result.testsRun - failed - skipped
    print("\npassed %d, failed %d, skipped %d (of %d)" % (passed, failed, skipped, result.testsRun))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
