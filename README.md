# Folio

A static bookshelf and reader. There is no server and no build step. The pages are HTML, CSS, and JavaScript, so the same folder can be served by GitHub Pages.

The shelf holds the epics:

- *The Iliad*, Homer, translated by Samuel Butler
- *The Odyssey*, Homer, translated by Samuel Butler
- *The Aeneid*, Virgil, translated by John Dryden
- *Beowulf*, translated by J. Lesslie Hall
- *Paradise Lost*, John Milton
- *The Song of Roland*, translated by C. K. Scott Moncrieff

And the works of Tacitus. The Church and Brodribb translations, 1864–1877, are the complete surviving set:

- *Agricola*
- *Germania*
- *Dialogue on Orators*
- *The Histories*
- *The Annals*

Older public-domain editions are on the shelf as well:

- *Tacitus on Germany*, translated by Thomas Gordon
- *The Reign of Tiberius*, translated by Thomas Gordon
- *A Dialogue Concerning Oratory*, translated by Arthur Murphy
- *Germany and Agricola*, Oxford translation revised, with an introduction by Edward Brooks, Jr.
- *The Histories*, translated by W. Hamilton Fyfe

The Annals survive as Books I–VI and XI–XVI. The Histories survive as Books I–IV and part of Book V. The source EPUBs are in `sources/tacitus/`.

## What it remembers

Reading place, type size, line spacing, theme, and word swaps are stored in this browser under the `localStorage` key `folio:v1`. Nothing is sent anywhere. The place is per browser and per device. Places saved under the earlier `epic-shelf:v1` key are picked up once and moved to the new key.

- Open a book again and the shelf offers **Resume**.
- The shelf search box filters books by title. Press `/` on the shelf to focus it.
- Each chapter has an address such as `#/read/tacitus-annals/1`.
- **Places** on the shelf can download a backup file and restore it on another browser.
- **Words** on the shelf edits site-wide swaps that apply in every book. The starter list maps ordinary swear words to milder replacements. **Words** in a book saves swaps for that book only. A per-book swap overrides a site-wide swap for the same word. Replacements appear when the book is displayed; the stored book files stay unchanged.
- Contents, search inside a book, previous/next, and the arrow keys make it easy to move around a long work.

## GitHub Pages

The site is meant to be served from the root of this repository.

1. Open **Settings → Pages**.
2. Set **Source** to **Deploy from a branch**, branch `main`, folder `/ (root)`.
3. The site appears at `https://taylor-brown.github.io/book-reader/`.

Relative links are used throughout, so a project site in a subdirectory works. `.nojekyll` keeps GitHub from treating the folder as a Jekyll site.

## Run locally

Serve the folder. Opening `index.html` directly will not load the book files.

```bash
python3 -m http.server 8741 --bind 127.0.0.1
```

Then open `http://127.0.0.1:8741/`.

## Rebuild the book files

The checked-in JSON is enough to read. To regenerate the epics from Project Gutenberg, or the Tacitus books from the EPUBs in `sources/tacitus/`:

```bash
python3 scripts/build_books.py
python3 scripts/build_tacitus.py
```

## Optional library lock

The shelf can stay open, as it is by default, or be locked with one password for the whole library.

When the lock is off, there is no password and the catalog and books stay readable.

When the lock is on:

- Book titles and book text are encrypted locally with PBKDF2 and AES-GCM.
- `books/catalog.json` and the book files hold only ciphertext.
- Book files use opaque names, and the Tacitus sources plus the rebuild scripts are packed into an encrypted vault.
- A visitor who fetches those files sees ciphertext, not titles or passages.
- The browser asks for the password and decrypts after it is entered. The password and the plaintext are not sent to a server.

Turn the lock on from this folder:

```bash
python3 scripts/lock_library.py
```

The script asks for the password, or reads `FOLIO_LOCK_PASSWORD` for a local setup. Then serve the folder as usual. Unlock in the browser with the same password. The unlock lasts for that browser tab.

Turn the lock off and restore the plaintext files:

```bash
python3 scripts/unlock_library.py
```

Leave the lock off by not running the lock script. Do not commit the password. If this repository is public, earlier commits can still contain plaintext; the lock covers the files the running site serves after it is turned on.
