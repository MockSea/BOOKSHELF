#!/usr/bin/env python3
"""Text from the catalog reaches the page as text, never as markup.

Renders the made-up catalog, runs the page's script in node (page_harness.js)
and parses the HTML it writes. Books 4 and 5 in that catalog have markup and
quotes in every text column. Needs `node` on the PATH.
"""

import contextlib
import io
import json
import re
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

from test_public import HERE, PUBLIC, render

EXAMPLE = HERE / "example" / "catalog.db"
HOSTILE = (4, 5)

# Every tag and attribute the template's own markup uses.
TAGS = {"a", "b", "button", "cite", "dd", "div", "dl", "dt", "h3", "i", "img",
        "p", "small", "span"}
ATTRS = {"alt", "aria-hidden", "aria-pressed", "class", "data-fallback",
         "data-i", "data-s", "decoding", "height", "href", "loading", "rel",
         "role", "src", "tabindex", "target", "type", "width"}

# Calls that can't be handed markup, so removing one changes nothing: `next` is
# a fixed phrase, and initial() returns a single letter or digit.
HARMLESS = {"esc(next)", "esc(initial(b))"}


class Parse(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.strange, self.values, self.links = set(), [], []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag not in TAGS:
            self.strange.add(f"<{tag}>")
        for name, value in attrs:
            if name not in ATTRS:
                self.strange.add(f"{tag} {name}=")
            self.values.append(value or "")
            if name == "href":
                self.links.append(value or "")

    def handle_data(self, data):
        self.values.append(data)


def written(pages):
    """For each page, every piece of HTML its script writes."""
    r = subprocess.run([shutil.which("node"), str(HERE / "page_harness.js")],
                       input=json.dumps(pages), stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, encoding="utf-8")
    if r.returncode:
        raise AssertionError(f"the page's script failed:\n{r.stderr}")
    return json.loads(r.stdout)


class Escaping(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("node"):
            raise AssertionError("this test runs the page's script and needs node")
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        db, docs = Path(tmp.name) / "catalog.db", Path(tmp.name) / "docs"
        shutil.copy(EXAMPLE, db)
        con = sqlite3.connect(db)
        con.row_factory = sqlite3.Row
        pick = "SELECT * FROM books WHERE id IN (?, ?)"
        cls.original = [dict(r) for r in con.execute(pick, HOSTILE)]
        # SQLite keeps text in an INTEGER column, so those get it too.
        for c in ("position", "year", "page_count", "ol_first_year"):
            con.execute(f"UPDATE books SET {c} = id || ' \"q\" <x-{c} onclick=\"x\"> &lt {c}' "
                        "WHERE id IN (?, ?)", HOSTILE)
        con.commit()
        cls.rows = [dict(r) for r in con.execute(pick, HOSTILE)]
        cls.types = {r[1]: r[2] for r in con.execute("PRAGMA table_info(books)")}
        con.close()
        with contextlib.redirect_stdout(io.StringIO()):
            render.build(db, docs)
        cls.page = (docs / "index.html").read_text(encoding="utf-8")

    def problems(self, html):
        """What got through as markup, and which values didn't arrive whole."""
        parsed = [Parse(h) for h in html]
        out = set().union(*(p.strange for p in parsed))
        seen = [v for p in parsed for v in p.values]
        for row in self.rows:
            hidden = {"status", "language"}  # never printed as they are
            if row["isbn13"]:
                hidden.add("isbn10")         # printed only without an isbn13
            for c in PUBLIC - hidden:
                if row[c] is None:
                    continue
                if not any(str(row[c]) in v for v in seen):
                    out.add(f"book {row['id']}: {c} changed or missing")
        return out

    def test_the_hostile_books_cover_every_text_column(self):
        text = {c for c, t in self.types.items() if t == "TEXT"} - {"status"}
        for c in text:
            for ch in "<>\"'&":
                self.assertTrue(any(ch in (r[c] or "") for r in self.original),
                                f"no {ch} in {c}")

    def test_no_markup_in_the_file(self):
        self.assertNotIn("<x-", self.page)

    def test_no_markup_once_the_script_has_run(self):
        self.assertEqual(self.problems(written([self.page])[0]), set())

    def test_every_link_the_script_writes_goes_to_open_library(self):
        for key in (None, "/books/OL1M", ".example.invalid/x", "@example.invalid",
                    "//example.invalid/x"):
            page = self.page
            if key:
                data = json.dumps(key)
                page = re.sub(r'"ol_edition": "(?:[^"\\]|\\.)*"',
                              lambda m: f'"ol_edition": {data}', page)
                self.assertNotEqual(page, self.page)
            links = [u for h in written([page])[0] for u in Parse(h).links]
            self.assertTrue(links)
            for u in links:
                with self.subTest(key=key, link=u):
                    self.assertTrue(u.startswith("https://openlibrary.org/"))

    def test_removing_any_esc_call_is_caught(self):
        names, pages = [], []
        for m in re.finditer(r"\besc\(|\.map\(esc\)", self.page):
            here = self.page[m.start():m.start() + 60].split("\n")[0]
            if any(here.startswith(h) for h in HARMLESS):
                continue
            plain = m.group().replace("esc", "String")
            names.append(here)
            pages.append(self.page[:m.start()] + plain + self.page[m.end():])
        self.assertGreater(len(pages), 20)
        for here, html in zip(names, written(pages)):
            with self.subTest(call=here):
                self.assertTrue(self.problems(html), "nothing noticed")


if __name__ == "__main__":
    unittest.main()
