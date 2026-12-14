#!/usr/bin/env python3
"""Nothing private reaches docs/, which is what the public site serves.

    python3 test_public.py

Two halves: the files in docs/ as they are now, and a fresh render of a
made-up catalog in which every column holds a marker of its own.
"""

import contextlib
import csv
import importlib.util
import io
import json
import sqlite3
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

HERE = Path(__file__).resolve().parent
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
PHOTO_NAME = "img_"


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
                   notes="marker-notes-end IMG_0001")
        con.execute(f"INSERT INTO books ({', '.join(row)}) "
                    f"VALUES ({', '.join('?' * len(row))})", list(row.values()))
        con.commit()
        con.close()

        saved = render.DB, render.OUT
        render.DB, render.OUT = db, cls.docs / "index.html"
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                render.main()
        finally:
            render.DB, render.OUT = saved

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


if __name__ == "__main__":
    unittest.main()
