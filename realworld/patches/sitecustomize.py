"""Apply one small source change to an installed package, in memory, for one run.

Python imports this file at start when its folder is on PYTHONPATH. ``APP_PATCH`` names a
TOML file next to it. Nothing on disk changes. A change that no longer matches the source
stops the run, so a patch cannot silently do nothing.
"""

import os
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path

import tomllib

if os.environ.get("APP_PATCH"):
    _file = Path(__file__).with_name(os.environ["APP_PATCH"] + ".toml")
    _changes = tomllib.loads(_file.read_text())["change"]
    _original = SourceFileLoader.get_code

    def _get_code(self, name):
        mine = [c for c in _changes if c["module"] == name]
        if not mine:
            return _original(self, name)
        path = self.get_filename(name)
        source = Path(path).read_text(encoding="utf-8")
        for change in mine:
            if source.count(change["old"]) != 1:
                sys.exit(f"patch for {name} does not match the installed source")
            source = source.replace(change["old"], change["new"])
        return self.source_to_code(source.encode(), path)

    SourceFileLoader.get_code = _get_code
