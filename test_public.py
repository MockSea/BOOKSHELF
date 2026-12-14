#!/usr/bin/env python3
"""Nothing private reaches docs/ or any other file in this public repo.

    python3 -m unittest        this file and test_escaping.py

Checks the files in docs/ as they are now, a fresh render of the made-up
catalog, a fresh render of a book whose every column holds a marker of its own,
and the files git tracks or would add.
"""

import contextlib
import csv
import importlib.util
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE / "example" / "catalog.db"
_spec = importlib.util.spec_from_loader(
    "render", SourceFileLoader("render", str(HERE / "render")))
render = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render)

# Written out here, not read from `render`, so making a column public takes a
# change in both files.
PUBLIC = {
    "shelf", "position", "title", "subtitle", "authors", "publisher", "year",
    "edition", "format", "isbn13", "isbn10", "page_count", "series",
    "series_index", "language", "contributor", "status", "ol_first_year",
    "subjects", "summary", "cover_url", "ol_edition",
}
STATUSES = {"confirmed", "unverified"}
# Every file in this repo. A new one has to be added here, so nothing joins a
# public repo by accident.
REPO = set("""
    .gitignore README.md apply-verdicts bookshelf.template.html catalog
    docs/bookshelf.csv docs/bookshelf.json docs/index.html enrich enrich-retry
    example/catalog.db location.py page_harness.js records.py render render-swipe
    schema.sql swipe.template.html test_escaping.py test_public.py validate
""".split())
PHOTO_NAME = "img" + "_"  # in two parts, so this file doesn't contain one


def page_data(html):
    """The JSON embedded in the page's script."""
    start = html.index("const DATA = ") + len("const DATA = ")
    return json.JSONDecoder().raw_decode(html, start)[0]


def files(docs):
    return {p.relative_to(docs).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted(docs.rglob("*")) if p.is_file()}


class Checks:
    """Run against self.docs; each subclass says which docs/ that is."""

    def test_only_the_three_known_files(self):
        self.assertEqual(set(files(self.docs)),
                         {"index.html", "bookshelf.csv", "bookshelf.json"})

    def test_page_has_only_public_fields(self):
        data = page_data((self.docs / "index.html").read_text(encoding="utf-8"))
        self.assertEqual(set(data), {"target", "books", "shelves", "counts"})
        self.assertTrue(data["books"])
        for book in data["books"]:
            self.assertEqual(set(book), PUBLIC)
            self.assertIn(book["status"], STATUSES)
        for shelf in data["shelves"]:
            self.assertEqual(set(shelf), {"shelf", "books", "confirmed",
                                          "stacks", "verified"})
        self.assertEqual(set(data["counts"]),
                         {"total", "confirmed", "unverified"})

    def test_json_has_only_public_fields(self):
        rows = json.loads((self.docs / "bookshelf.json").read_text(encoding="utf-8"))
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(set(row), PUBLIC)
            self.assertIn(row["status"], STATUSES)

    def test_csv_has_only_public_fields(self):
        with (self.docs / "bookshelf.csv").open(newline="", encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(rows[0], render.PUBLIC_FIELDS)
        self.assertGreater(len(rows), 1)
        for row in rows:
            self.assertEqual(len(row), len(render.PUBLIC_FIELDS))
        for row in rows[1:]:
            self.assertIn(row[rows[0].index("status")], STATUSES)

    def test_no_photo_filename(self):
        for name, text in files(self.docs).items():
            # assertFalse, so a failure doesn't print the whole page
            self.assertFalse(PHOTO_NAME in text.lower(), f"photo name in {name}")


class CommittedDocs(Checks, unittest.TestCase):
    docs = HERE / "docs"


class FreshRender(Checks, unittest.TestCase):
    """Renders one book whose every column holds a marker naming that column.

    The columns come from schema.sql, so a column added later is covered
    without touching this file.
    """

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        db = Path(tmp.name) / "catalog.db"
        cls.docs = Path(tmp.name) / "docs"

        con = sqlite3.connect(db)
        con.executescript((HERE / "schema.sql").read_text(encoding="utf-8"))
        con.execute("PRAGMA foreign_keys = OFF")
        cls.columns = [r[1] for r in con.execute("PRAGMA table_info(books)")]
        row = {c: f"marker-{c}-end" for c in cls.columns}
        row.update(id=987654321, shelf="1A", status="needs_input",
                   notes="marker-notes-end " + PHOTO_NAME.upper() + "0001")
        con.execute(f"INSERT INTO books ({', '.join(row)}) "
                    f"VALUES ({', '.join('?' * len(row))})", list(row.values()))
        con.commit()
        con.close()

        with contextlib.redirect_stdout(io.StringIO()):
            render.build(db, cls.docs)

    def test_no_private_value_anywhere(self):
        private = [c for c in self.columns if c not in PUBLIC]
        self.assertIn("notes", private)
        self.assertIn("question", private)
        for name, text in files(self.docs).items():
            self.assertFalse("987654321" in text, f"id in {name}")
            for c in private:
                self.assertFalse(f"marker-{c}-end" in text, f"{c} in {name}")

    def test_public_values_do_arrive(self):
        for name, text in files(self.docs).items():
            self.assertTrue("marker-title-end" in text, name)


class ExampleRender(Checks, unittest.TestCase):
    """The made-up catalog renders through the command line, as a stranger would."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.docs = Path(tmp.name) / "site"
        cls.run_render("--catalog", EXAMPLE, "--out", cls.docs, check=True)

    @staticmethod
    def run_render(*args, home=None, check=False):
        env = dict(os.environ, HOME=str(home)) if home else None
        return subprocess.run([sys.executable, str(HERE / "render"), *map(str, args)],
                              env=env, check=check, encoding="utf-8",
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def test_every_book_is_on_the_page(self):
        data = page_data((self.docs / "index.html").read_text(encoding="utf-8"))
        con = sqlite3.connect(EXAMPLE)
        self.addCleanup(con.close)
        titles = {r[0] for r in con.execute("SELECT title FROM books")}
        self.assertEqual({b["title"] for b in data["books"]}, titles)

    def test_same_tables_as_the_schema(self):
        def tables(con):
            return {t: [tuple(r[1:]) for r in con.execute(f"PRAGMA table_info({t})")]
                    for t, in con.execute("SELECT name FROM sqlite_master "
                                          "WHERE type = 'table'")}
        example, schema = sqlite3.connect(EXAMPLE), sqlite3.connect(":memory:")
        self.addCleanup(example.close)
        self.addCleanup(schema.close)
        schema.executescript((HERE / "schema.sql").read_text(encoding="utf-8"))
        self.assertEqual(tables(example), tables(schema))

    def test_path_from_the_config_file(self):
        with tempfile.TemporaryDirectory() as home:
            save_path(home, EXAMPLE)
            r = self.run_render("--out", Path(home) / "site", home=home)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_missing_catalog_says_what_to_do(self):
        with tempfile.TemporaryDirectory() as home:
            out, gone = Path(home) / "site", Path(home) / "gone.db"
            for args, says in (((), "No catalog path given"),
                               (("--catalog", gone), f"No catalog at {gone}")):
                r = self.run_render("--out", out, *args, home=home)
                self.assertEqual(r.returncode, 1)
                self.assertIn(says, r.stderr)
                self.assertIn("--catalog /path/to/catalog.db", r.stderr)
                self.assertNotIn("Traceback", r.stderr)
            self.assertFalse(out.exists())
            self.assertFalse(gone.exists())

    def test_the_example_never_lands_in_docs(self):
        r = self.run_render("--catalog", EXAMPLE)
        self.assertEqual(r.returncode, 1)
        self.assertIn("--out", r.stderr)

    def test_nor_when_the_config_file_names_it(self):
        with tempfile.TemporaryDirectory() as home:
            save_path(home, EXAMPLE)
            before = files(HERE / "docs")
            for args in ((), ("--out", HERE / "docs"), ("--out", HERE / "DOCS")):
                r = self.run_render(*args, home=home)
                if args and not args[1].exists():
                    continue  # a disk that tells DOCS from docs
                self.assertEqual(r.returncode, 1, args)
                self.assertIn("public site", r.stderr)
            self.assertEqual(files(HERE / "docs"), before)


def save_path(home, catalog):
    """Write the config file that names the catalog, under a made-up home."""
    config = Path(home) / ".config" / "bookshelf" / "catalog.path"
    config.parent.mkdir(parents=True)
    config.write_text(f"{catalog}\n", encoding="utf-8")


class CommandLines(unittest.TestCase):
    """A --catalog that is mistyped or empty stops every script. It never falls
    back to the saved catalog, which would read or change the wrong one."""

    SCRIPTS = {
        "apply-verdicts": ["{home}"], "catalog": ["confirm", "1"], "enrich": [],
        "enrich-retry": [], "render": ["--out", "{home}/site"],
        "render-swipe": [], "validate": [],
    }

    def test_every_script_is_here(self):
        using = {f.name for f in HERE.iterdir() if f.is_file() and not f.suffix
                 and f.read_bytes().startswith(b"#!/usr/bin/env python3")}
        self.assertEqual(using, set(self.SCRIPTS))

    def test_a_bad_flag_stops_every_script(self):
        for script, rest in self.SCRIPTS.items():
            for bad, says in ((["--catalgo", "other.db"], "unrecognized arguments"),
                              (["--cat", "other.db"], "unrecognized arguments"),
                              (["--catalog", ""], "empty path"),
                              (["--catalog", " "], "empty path")):
                with (self.subTest(script=script, bad=bad),
                      tempfile.TemporaryDirectory() as home):
                    mine = Path(home) / "mine.db"
                    mine.write_bytes(EXAMPLE.read_bytes())
                    save_path(home, mine)
                    args = [a.format(home=home) for a in rest]
                    # The subcommand takes everything after it, so `catalog`
                    # gets the flag first, as its help says.
                    r = subprocess.run(
                        [sys.executable, str(HERE / script), *bad, *args],
                        env=dict(os.environ, HOME=home), encoding="utf-8",
                        timeout=20, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    self.assertNotEqual(r.returncode, 0)
                    self.assertNotIn("Traceback", r.stderr)
                    if script != "catalog" or says == "empty path":
                        self.assertIn(says, r.stderr)
                    self.assertEqual(mine.read_bytes(), EXAMPLE.read_bytes())
                    self.assertFalse((Path(home) / "site").exists())


def repo_files():
    """{path: bytes} for what git tracks, plus what `git add -A` would add."""
    def git(*args):
        return subprocess.run(["git", "-C", str(HERE), *args], check=True,
                              stdout=subprocess.PIPE).stdout
    names = git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    out = {}
    for name in filter(None, names.decode("utf-8").split("\0")):
        f = HERE / name
        out[name] = f.read_bytes() if f.is_file() else git("show", f":{name}")
    return out


def is_catalog(name, data):
    return (data.startswith(b"SQLite format 3\0")
            or re.search(r"\.(db|sqlite3?)(-\w+)?$", name.lower()) is not None)


@unittest.skipUnless((HERE / ".git").exists(), "not a git checkout")
class RepoFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = repo_files()

    def test_only_the_files_we_know(self):
        self.assertEqual(set(self.files), REPO)

    def test_only_the_made_up_catalog(self):
        self.assertEqual([n for n, data in self.files.items() if is_catalog(n, data)],
                         ["example/catalog.db"])

    def test_no_photo_filename_in_any_file(self):
        needle = PHOTO_NAME.encode()
        self.assertEqual([n for n, data in self.files.items()
                          if needle in data.lower() or needle in n.lower().encode()], [])


if __name__ == "__main__":
    unittest.main()
