#!/usr/bin/env python3
"""Password-based AES-GCM helpers shared by the Folio lock scripts.

The browser unlock path uses the same Web Crypto algorithms:
PBKDF2-HMAC-SHA-256 and AES-256-GCM. Ciphertext envelopes are JSON
objects with base64 iv and data fields.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KDF_NAME = "PBKDF2"
KDF_HASH = "SHA-256"
CIPHER_NAME = "AES-GCM"
ITERATIONS = 600_000
KEY_LEN = 32
SALT_LEN = 16
IV_LEN = 12
CHECK_PLAINTEXT = b"folio-lock-v1"


def b64encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def b64decode(value: str) -> bytes:
    return base64.b64decode(value.encode("ascii"))


def derive_key(password: str, salt: bytes, iterations: int = ITERATIONS) -> bytes:
    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
        dklen=KEY_LEN,
    )


def encrypt_bytes(key: bytes, plaintext: bytes) -> dict[str, Any]:
    iv = os.urandom(IV_LEN)
    data = AESGCM(key).encrypt(iv, plaintext, None)
    return {"enc": 1, "iv": b64encode(iv), "data": b64encode(data)}


def decrypt_bytes(key: bytes, envelope: dict[str, Any]) -> bytes:
    if not isinstance(envelope, dict) or envelope.get("enc") != 1:
        raise ValueError("That file is not a Folio ciphertext envelope.")
    return AESGCM(key).decrypt(b64decode(envelope["iv"]), b64decode(envelope["data"]), None)


def encrypt_json(key: bytes, payload: Any) -> dict[str, Any]:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return encrypt_bytes(key, raw)


def decrypt_json(key: bytes, envelope: dict[str, Any]) -> Any:
    return json.loads(decrypt_bytes(key, envelope).decode("utf-8"))


def make_lock(password: str) -> tuple[dict[str, Any], bytes]:
    salt = os.urandom(SALT_LEN)
    key = derive_key(password, salt, ITERATIONS)
    check = encrypt_bytes(key, CHECK_PLAINTEXT)
    lock = {
        "version": 1,
        "kdf": KDF_NAME,
        "hash": KDF_HASH,
        "iterations": ITERATIONS,
        "cipher": CIPHER_NAME,
        "salt": b64encode(salt),
        "check": check,
    }
    return lock, key


def unlock_key(password: str, lock: dict[str, Any]) -> bytes:
    salt = b64decode(lock["salt"])
    iterations = int(lock["iterations"])
    key = derive_key(password, salt, iterations)
    plain = decrypt_bytes(key, lock["check"])
    if plain != CHECK_PLAINTEXT:
        raise ValueError("The lock check value did not match.")
    return key
