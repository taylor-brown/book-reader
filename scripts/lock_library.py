#!/usr/bin/env python3
"""Turn on the optional site-wide Folio lock.

Encrypts the catalog and every book file with a password-based key, stores
only ciphertext, and packs sources plus rebuild scripts into an encrypted
vault. The password is read from the terminal (or FOLIO_LOCK_PASSWORD for
local setup) and is never written into the site.
"""

from __future__ import annotations

import getpass
import io
import json
import os
import secrets
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from folio_crypto import encrypt_bytes, encrypt_json, make_lock

ROOT = Path(__file__).resolve().parents[1]
BOOKS = ROOT / "books"
SOURCES = ROOT / "sources"
LOCK_PATH = BOOKS / "lock.json"
VAULT_PATH = BOOKS / "vault.json"
CATALOG_PATH = BOOKS / "catalog.json"
README_PATH = ROOT / "README.md"
BUILD_SCRIPTS = [
    ROOT / "scripts" / "build_books.py",
    ROOT / "scripts" / "build_tacitus.py",
]

LOCKED_README = """# Folio

This copy of Folio is locked. Book titles and book text are stored only as ciphertext.

Open the site in a browser and enter the library password. Decryption happens in the browser. The password is not sent to a server.

To restore the plaintext files, run:

```bash
python3 scripts/unlock_library.py
```

The lock scripts and the reader stay in this folder so the library can be unlocked. Sources and rebuild scripts are inside the encrypted vault until then.
"""


def read_password() -> str:
    env = os.environ.get("FOLIO_LOCK_PASSWORD")
    if env:
        password = env
        confirm = env
    else:
        password = getpass.getpass("Library password: ")
        confirm = getpass.getpass("Confirm password: ")
    if not password:
        raise SystemExit("A password is required to lock the library.")
    if password != confirm:
        raise SystemExit("The passwords did not match.")
    return password


def is_envelope(payload: object) -> bool:
    return isinstance(payload, dict) and payload.get("enc") == 1 and "iv" in payload and "data" in payload


def pack_vault() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        if README_PATH.exists():
            archive.write(README_PATH, "README.md")
        if SOURCES.exists():
            for path in sorted(SOURCES.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(ROOT).as_posix())
        for path in BUILD_SCRIPTS:
            if path.exists():
                archive.write(path, path.relative_to(ROOT).as_posix())
    return buffer.getvalue()


def main() -> None:
    if LOCK_PATH.exists():
        raise SystemExit("The library is already locked.")
    if not CATALOG_PATH.exists():
        raise SystemExit("books/catalog.json is missing.")

    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if is_envelope(catalog) or not isinstance(catalog, list):
        raise SystemExit("books/catalog.json is not a plaintext catalog.")

    password = read_password()
    lock, key = make_lock(password)
    vault = pack_vault()

    locked_catalog = []
    written = []
    try:
        for entry in catalog:
            book_id = entry["id"]
            source = BOOKS / f"{book_id}.json"
            if not source.exists():
                raise SystemExit(f"Missing book file: {source.relative_to(ROOT)}")
            book = json.loads(source.read_text(encoding="utf-8"))
            opaque = secrets.token_hex(16)
            target = BOOKS / f"{opaque}.json"
            target.write_text(json.dumps(encrypt_json(key, book), separators=(",", ":")), encoding="utf-8")
            written.append(target)
            locked_entry = dict(entry)
            locked_entry["file"] = opaque
            locked_catalog.append(locked_entry)

        CATALOG_PATH.write_text(json.dumps(encrypt_json(key, locked_catalog), separators=(",", ":")), encoding="utf-8")
        VAULT_PATH.write_text(json.dumps(encrypt_bytes(key, vault), separators=(",", ":")), encoding="utf-8")
        LOCK_PATH.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")

        for entry in catalog:
            (BOOKS / f"{entry['id']}.json").unlink()

        if SOURCES.exists():
            shutil.rmtree(SOURCES)
        for path in BUILD_SCRIPTS:
            if path.exists():
                path.unlink()
        README_PATH.write_text(LOCKED_README, encoding="utf-8")
    except Exception:
        for path in written:
            if path.exists():
                path.unlink()
        raise

    print("Library locked. Catalog and books are ciphertext.")
    print("Serve the folder and unlock in the browser with the same password.")
    print("To restore plaintext files: python3 scripts/unlock_library.py")


if __name__ == "__main__":
    main()
