"""Seed import helpers: deterministic ids, normalisation and media metadata."""

from __future__ import annotations

import hashlib
import struct

import pytest
from db.seed_core import display, normalize, png_size, sha256_file, uid


def test_uid_is_deterministic_and_scoped():
    assert uid("word", "hello") == uid("word", "hello")
    assert uid("word", "hello") != uid("word", "world")
    assert uid("word", "hello") != uid("speaker", "hello")


def test_normalize_strips_punctuation_and_case():
    assert normalize(" Hello,") == "hello"
    assert normalize("don't") == "don't"
    assert normalize("—word—") == "word"
    assert display(" Hello,") == "Hello"


def test_sha256_file(tmp_path):
    path = tmp_path / "sample.bin"
    path.write_bytes(b"langlab")
    assert sha256_file(path) == hashlib.sha256(b"langlab").hexdigest()


def test_png_size(tmp_path):
    path = tmp_path / "image.png"
    header = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + struct.pack(">II", 1440, 1000)
    path.write_bytes(header)
    assert png_size(path) == (1440, 1000)


def test_png_size_rejects_non_png(tmp_path):
    path = tmp_path / "not.png"
    path.write_bytes(b"not a png")
    with pytest.raises(ValueError, match="not a PNG"):
        png_size(path)
