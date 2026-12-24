#!/usr/bin/env python3
"""Turn off the optional site-wide Folio lock and restore plaintext files."""

from __future__ import annotations

import getpass
import io
import json
import os
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from folio_crypto import decrypt_bytes, decrypt_json, unlock_key

ROOT = Path(__file__).resolve().parents[1]
BOOKS = ROOT / "books"
LOCK_PATH = BOOKS / "lock.json"
VAULT_PATH = BOOKS / "vault.json"
CATALOG_PATH = BOOKS / "catalog.json"
README_PATH = ROOT / "README.md"


def read_password() -> str:
    env = os.environ.get("FOLIO_LOCK_PASSWORD")
    if env:
        return env
    password = getpass.getpass("Library password: ")
    if not password:
        raise SystemExit("A password is required to unlock the library.")
    return password


def restore_vault(blob: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(blob), "r") as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            target = ROOT / info.filename
            if not str(target.resolve()).startswith(str(ROOT.resolve())):
                raise SystemExit("The vault contains an unsafe path.")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(info))


def main() -> None:
    if not LOCK_PATH.exists():
        raise SystemExit("The library is not locked.")

    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    password = read_password()
    try:
        key = unlock_key(password, lock)
        catalog = decrypt_json(key, json.loads(CATALOG_PATH.read_text(encoding="utf-8")))
        vault = decrypt_bytes(key, json.loads(VAULT_PATH.read_text(encoding="utf-8")))
        books = []
        for entry in catalog:
            opaque = entry["file"]
            envelope = json.loads((BOOKS / f"{opaque}.json").read_text(encoding="utf-8"))
            books.append((entry, decrypt_json(key, envelope)))
    except Exception:
        raise SystemExit("That password did not unlock the library.") from None

    restore_vault(vault)

    plaintext_catalog = []
    opaque_files = []
    for entry, book in books:
        opaque_files.append(BOOKS / f"{entry['file']}.json")
        restored = dict(entry)
        restored.pop("file", None)
        plaintext_catalog.append(restored)
        book_id = restored["id"]
        (BOOKS / f"{book_id}.json").write_text(
            json.dumps(book, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )

    CATALOG_PATH.write_text(json.dumps(plaintext_catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for path in opaque_files:
        if path.exists():
            path.unlink()
    if VAULT_PATH.exists():
        VAULT_PATH.unlink()
    LOCK_PATH.unlink()

    print("Library unlocked. Catalog and books are plaintext again.")


if __name__ == "__main__":
    main()
