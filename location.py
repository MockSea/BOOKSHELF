"""Where the catalog is, for every script that opens it.

The catalog holds private columns and this repo is public, so the file lives
outside the repo. Its path comes from `--catalog PATH`, or from the one line in
CONFIG, in that order. There is no other fallback: a script that guessed could
publish, or write to, the wrong catalog.
"""

import argparse
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = Path.home() / ".config" / "bookshelf" / "catalog.path"
EXAMPLE = HERE / "example" / "catalog.db"

HELP = f"""\
Do one of these:
  pass the path each time:   --catalog /path/to/catalog.db
  save it once:              mkdir -p "{CONFIG.parent}"
                             echo /path/to/catalog.db > "{CONFIG}"
  try the made-up catalog:   ./render --catalog example/catalog.db --out exports/example
README.md, "Where the catalog lives", says how to make a new one or restore a backup."""


def add_flag(parser):
    parser.add_argument("--catalog", metavar="PATH",
                        help=f"the catalog to use (default: the path in {CONFIG})")


def parser(description):
    """A parser with --catalog on it. It takes no shortened flags, so a mistyped
    --catalog stops the script and never falls back to the saved path."""
    p = argparse.ArgumentParser(
        description=description, allow_abbrev=False,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    add_flag(p)
    return p


def path(given=None):
    """The catalog file, or exit saying what to do about it."""
    if given is not None:
        if not str(given).strip():
            sys.exit(f"--catalog was given an empty path.\n{HELP}")
        found, source = Path(given).expanduser().absolute(), "--catalog"
    else:
        try:
            line = CONFIG.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            line = ""
        except OSError as e:
            sys.exit(f"Can't read {CONFIG}: {e.strerror}.\n{HELP}")
        if not line:
            sys.exit(f"No catalog path given, and none saved in {CONFIG}.\n{HELP}")
        found, source = Path(line).expanduser(), str(CONFIG)
        if not found.is_absolute():
            sys.exit(f"{CONFIG} says {line!r}. It has to be a full path.\n{HELP}")
    if not found.is_file():
        sys.exit(f"No catalog at {found} (from {source}).\n{HELP}")
    return found


def connect(given=None):
    """Open the catalog. sqlite3 would create a missing file; path() won't."""
    db = path(given)
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        con.execute("SELECT 1 FROM books LIMIT 1")
    except sqlite3.Error as e:
        con.close()
        sys.exit(f"{db} doesn't open as a catalog: {e}.\n{HELP}")
    return con
