#!/usr/bin/env python3
"""Write catalog.toml from arena-7-lighting/plugin.toml: tools/catalog.py

Noctalia reads that file when somebody adds this repository by its link. Run it after changing plugin.toml.
"""

import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "catalog.toml"
KEYS = ("id", "name", "version", "author", "license", "icon", "description", "plugin_api", "dependencies", "tags")


def render():
    plugin = tomllib.loads((ROOT / "arena-7-lighting" / "plugin.toml").read_text(encoding="utf-8"))
    # Strings, numbers and lists of strings look the same in JSON and TOML.
    rows = "".join(f"{key} = {json.dumps(plugin[key], ensure_ascii=False)}\n" for key in KEYS)
    return f"# Written by tools/catalog.py. Noctalia reads it when this repository is added by its link.\n\n[[plugin]]\n{rows}"


if __name__ == "__main__":
    CATALOG.write_text(render(), encoding="utf-8")
