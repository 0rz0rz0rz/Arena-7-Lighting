#!/usr/bin/env python3
"""Copy the daemon into the Noctalia plugin, which must be complete when installed.

Usage: tools/sync_plugin_core.py [--check]
--check exits 1 (and changes nothing) when a copy differs. tests/test_plugin_package.py runs it.
"""
import filecmp
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "arena-7-lighting"
PLUGIN = ROOT / "noctalia-plugin" / "arena-7-lighting"
MODULES = ("ambient.py", "arena_rgb.py", "sampler.py", "sessionwatch.py", "wlcapture.py")
COPIES = {
    **{PLUGIN / "arena_core" / name: CORE / name for name in MODULES},
    PLUGIN / "70-arena-7-lighting.rules": CORE / "70-arena-7-lighting.rules",
    PLUGIN / "LICENSE": ROOT / "LICENSE",
}


def main(argv):
    stale = [target for target, source in COPIES.items()
             if not target.is_file() or not filecmp.cmp(source, target, shallow=False)]
    names = ", ".join(str(target.relative_to(PLUGIN)) for target in stale)
    if "--check" in argv:
        if stale:
            print("Out of date in the plugin: " + names, file=sys.stderr)
        return 1 if stale else 0
    for target in stale:
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(COPIES[target], target)
    if stale:
        print("Synced: " + names)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
