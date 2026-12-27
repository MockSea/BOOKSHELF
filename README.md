# library

Cataloging the books on Mo's shelves from photographs.

```
library/
  catalog             CLI over the database
  schema.sql          the schema, with the reasoning in comments
  location.py         finds the catalog, which is not in this repo
  example/catalog.db  a small made-up catalog, for trying things and for tests
  photos/             shelf photos as sent (gitignored)
  exports/            generated JSON/CSV for whatever comes next
  enrich              Open Library: the work, then the printing on the shelf
  enrich-retry        re-runs the misses with looser matching
  records.py          subtitles, covers and checks against the matched records
  validate            compares every row with its record and its spine
  render              the catalog -> docs/       (the public site)
  render-swipe        the catalog -> swipe.html  (private verification)
  test_public.py      fails if docs/ has a column that isn't public, or git
                      has a file it doesn't know
  test_escaping.py    fails if text from the catalog becomes markup on the page
  page_harness.js     runs the page's script for test_escaping.py
  apply-verdicts      swipe verdicts -> the catalog
  docs/               what GitHub Pages serves; generated, committed
```

## Try it without Mo's catalog

```sh
./render --catalog example/catalog.db --out exports/example
open exports/example/index.html
python3 -m unittest          # needs node, to run the page's script
```

Every book in `example/catalog.db` is made up. It has the same tables as
`schema.sql`. Two of its books are full of quotes and markup on purpose, to test
that the page prints them as plain text.

## Where the catalog lives

The catalog is the source of truth, and it holds columns that aren't public
(notes, questions, photo names). This repo is public, so the catalog isn't in
it. It lives at `~/.local/share/bookshelf/catalog.db` on Mo's Mac, and every
script finds it through one line in a config file:

```sh
mkdir -p ~/.config/bookshelf
echo ~/.local/share/bookshelf/catalog.db > ~/.config/bookshelf/catalog.path
```

`--catalog PATH` on any script overrides that line for one run (for `catalog` it
goes before the command: `./catalog --catalog PATH list`). With neither, or when
the file isn't there, the script stops and says so.

To start a new, empty catalog:

```sh
mkdir -p ~/.local/share/bookshelf
sqlite3 ~/.local/share/bookshelf/catalog.db < schema.sql
```

### A working copy that still has `catalog.db` in it

Older versions of this repo tracked the catalog. **Pulling this version deletes
`catalog.db` from the working copy**, so move the data out first. From the
working copy:

```sh
mkdir -p ~/.local/share/bookshelf ~/.config/bookshelf
new=~/.local/share/bookshelf/catalog.db
[ -s catalog.db ] && [ ! -e "$new" ] &&
  sqlite3 catalog.db ".backup '$new'" &&
  sqlite3 "$new" "PRAGMA integrity_check; SELECT count(*) FROM books; SELECT count(*) FROM photos" &&
  sqlite3 catalog.db "SELECT count(*) FROM books; SELECT count(*) FROM photos" &&
  echo "$new" > ~/.config/bookshelf/catalog.path && echo moved
```

It prints `ok`, the copy's two counts, the same two counts from the old file, and
`moved`. If `moved` is missing or the counts differ, stop: nothing has been
deleted. It does nothing when there is already a catalog at the new place.

Only after that, pull:

```sh
git pull
```

If git refuses because `catalog.db` has local changes, the old file is still
there. Check the copy's counts once more, move the old file out of the working
copy, run `git checkout -- catalog.db`, and pull again.

### Backup

Git keeps no copy of the catalog, so it needs its own backup. The folder
`~/.local/share/bookshelf/` has to be in the Mac's regular backup. Before a batch
of changes, take a dated copy as well:

```sh
cd ~/.local/share/bookshelf
sqlite3 catalog.db ".backup 'catalog-$(date +%F).db'"
sqlite3 "catalog-$(date +%F).db" "SELECT count(*) FROM books"   # check it opens
```

Use `.backup`, not `cp`: recent changes can still be in `catalog.db-wal`, and a
plain copy of `catalog.db` misses them. To restore, move `catalog.db`,
`catalog.db-wal` and `catalog.db-shm` aside and put the copy in place as
`catalog.db`.

## The rule

No title gets entered as a guess. If a spine is blurred, cropped, angled past
reading, or two editions are equally plausible, the row goes in as
`status=needs_input` with a `question` written on it, and Mo gets asked.

`./catalog open` prints every one of those with the question attached, so the
questions arrive in a batch rather than one text at a time.

## Status values

| status        | means |
|---------------|-------|
| `unverified`  | read cleanly off the spine, nothing has checked it since |
| `needs_input` | I can't resolve it; `question` says what I need |
| `confirmed`   | Mo confirmed it, or it was checked against a catalog record |

`spine` holds what the photo actually shows, verbatim. Every other field is
inference from that, which is why the two are separate columns.

## Enrichment

```sh
./enrich              # match each book to an Open Library work, then to an edition
./enrich --editions   # only the edition pass, for books already matched to a work
./enrich --summaries  # only the blurbs, from Google Books; needs a key
./enrich-retry        # re-run the misses with looser matching
./enrich --subtitles  # subtitles, and titles a record shows were cut short
./enrich --covers     # covers from the matched edition, each one checked
./validate            # report where a row disagrees with its record or spine
./validate --apply    # ...and turn the doubts into needs_input questions
```

Two lookups, because a shelf holds an *edition* and the obvious lookup answers
about the *work*. Year, ISBN, binding and page count are properties of a
printing, and Open Library's work search carries none of them - which is why
`year` and `isbn13` sat empty on every row while subjects and covers filled in.

An edition is only tied to a book when its imprint agrees with what the spine
says: "Custom House" picks one of Davos Man's three editions and leaves the two
HarperCollins ebook records alone. Where nothing agrees, the pass writes
nothing and the record view says why. A year taken off the wrong printing is
exactly the guess the `status` column exists to prevent, and the three times a
looser rule was tried it produced a dissertation microfilm, a large-print
reprint, and a hardcover ISBN on a paperback.

Every write is `COALESCE`d against what is already there, so a reading off the
photograph and a verdict from Mo both outrank a catalogue.

Summaries are the one real gap. They come from the work record's `description`,
and most Open Library work records have none. Google Books has them and rejects
every unauthenticated request with a 429, so it needs a key:

```sh
mkdir -p ~/.config/bookshelf && pbpaste > ~/.config/bookshelf/googlebooks.key
./enrich --summaries
```

`GOOGLE_BOOKS_KEY` in the environment works too. The key never goes in the repo,
which is public. Get one at
<https://console.cloud.google.com/apis/library/books.googleapis.com> (enable the
API) then <https://console.cloud.google.com/apis/credentials> (create an API key,
restricted to the Books API).

`--summaries` writes only `summary`, and only where there isn't one. Subjects and
page count already came from an edition tied to this printing; Google's are about
some edition of the work, which would be a downgrade.

### Subtitles, covers and validation

These three read the record a book is already tied to (`ol_edition`, else
`ol_work`) and never search for a new one, so they can only be as right as the
match. Responses are cached in `work/records-cache.json` (gitignored), which
makes a re-run free; delete it to fetch fresh.

`--subtitles` takes the subtitle from the edition when the book is tied to one,
otherwise from the work. Where the two disagree the spine decides, and where
the spine can't, the row gets a question instead of a subtitle. A work with
several editions that disagree (some printings carry the subtitle and some
don't) also gets a question. Genre labels like "A Novel" are not subtitles and
are skipped. When both records give a longer title that contains ours, the
title is completed and the old one goes into `notes`.

`--covers` prefers the tied edition's own cover, then the ISBN cover, then a
Google Books thumbnail for that exact ISBN, then the work's. Each candidate is
fetched: it has to be a 200, an image, at least 40px a side, and not one of the
"No image available" graphics in `PLACEHOLDER_MD5`. A cover that already works
is kept unless the tied edition has its own. Covers are hotlinked from
covers.openlibrary.org; the page falls back to a blank card when one fails.

`validate` checks title, subtitle, authors, year, publisher, ISBN (including the
checksum) and volume number against the records and the spine text. `info` is a
difference worth knowing (an abbreviated imprint, a spine subtitle that differs
from the catalogue's), `doubt` is one that needs a person, and `error` is one
the data proves. `--apply` writes a question for every doubt and error.

Google Books is only consulted by exact ISBN. Its search endpoints returned
nothing useful for these books on 2026-10-01, keyed or not.

## Commands

```sh
./catalog photo ~/path/to/shelf.heic --shelf "living room, top"
./catalog add title="Dune" authors="Herbert, Frank" photo_id=1 shelf="living room, top" position=3
./catalog set 12 year=1965 publisher="Ace" status=confirmed
./catalog confirm 12 13 14
./catalog list --status needs_input
./catalog open
./catalog stats
./catalog export --format json
```

## Where the photos come from

A Google Drive folder, `BOOKSHELF`, shared privately with me - the folder ids
are not in this repo. Mo uploads into `NEW/`; once a photo's books are in the database the image moves
to `SORTED/`, so the two folders are the work queue. The working log is kept locally and is not
part of this repo.

## The page

Live at <https://mocksea.github.io/BOOKSHELF/>.

GitHub Pages serves the `docs/` folder off `main`, so the published site is
exactly what was last pushed. To add books and publish:

```sh
./catalog photo ~/path/to/shelf.heic --shelf 5A     # prints the photo's id
./catalog add title="Dune" authors="Herbert, Frank" photo_id=17 shelf=5A position=1
./catalog open            # what still needs an answer from Mo
./render && python3 -m unittest && git add docs && git commit -m "catalog: <what changed>" && git push
```

The last line builds `docs/`, then checks it. If a check fails, nothing is
committed or pushed.

`./enrich` and the passes after it are optional, between adding and rendering.
A rendered page is a snapshot, so a change to the catalog shows up on the site
only after `./render` and a push.

Commit messages are public too: leave out notes and photo filenames.

`PUBLIC_FIELDS` in `render` is the one list of columns that reach `docs/`. The
page's embedded data, the CSV and the JSON are all built from it. `notes`,
`question`, `spine`, `confidence` and the photo ids are not on it: they stay in
the catalog, and `./catalog open` and `./catalog export` still show them. To
publish another column, add it there and then use it in the template.

`TARGET` in `render` is the denominator on the progress meter. Mo set it to 60.

The photos themselves stay out of the repo (`photos/` is ignored). The
catalogue is public; pictures of someone's living room are not.

`bookshelf.template.html` is a fragment with no `<html>` or `<head>`, because
that is the shape the artifact runtime wanted - it supplied the skeleton. Pages
supplies nothing, so `render` prepends its own: charset, viewport, and the
three reset rules the artifact wrapper used to give us. Without the viewport
meta a phone lays the page out at 980px and the 720px media query never fires,
which is exactly what happened on the first push.

That makes `docs/index.html` a complete document and therefore the wrong shape
to publish as an artifact. The old artifact at
<https://claude.ai/code/artifact/e377db7d-9cb4-426d-bb2c-c689f30e2c02> is
frozen at its last version and is no longer the live page.

## Verification

Verification does not happen on the public page. It happens on a second,
private artifact, **Shelf Check**
(<https://claude.ai/code/artifact/deaf3649-298b-459a-b7a6-47716c623213>), built
by `./render-swipe` from `swipe.template.html` the same way `render` builds
BOOKSHELF. One book per card: swipe right if the record is good, left if
something is off, with an optional note. Arrow keys and an undo do the same
job from a keyboard.

Verification stays an artifact and does not move to Pages. Pages is static
hosting - there is no server to write a verdict to, and the swipe portal needs
somewhere to put one. The artifact runtime's `db` capability is that
somewhere.

Two pages rather than one because of a second constraint: an artifact declaring
`db` (or `assets`, or full `comments`) is organization-internal and cannot be
shared publicly. BOOKSHELF is public and therefore declares no capabilities at
all — it is embedded JSON and nothing else. Shelf Check declares
`capabilities: {db: {}}` and stays private.

The loop back:

```sh
# Artifact tool: read_db, db_op=list, collection=verdicts, out_dir=<dir>
./apply-verdicts <dir>/verdicts
./render
# republish bookshelf.html to the same URL
```

`ok` sets `status=confirmed`. `off` sets `status=needs_input` and parks the note
in `question` — it never rewrites a field, because the note says something is
wrong, not what the right answer is. That still comes from asking Mo.

## Contributor

`contributor` records who owns the physical copy, not who wrote it. Everything
on shelf 1 is TNK's.
