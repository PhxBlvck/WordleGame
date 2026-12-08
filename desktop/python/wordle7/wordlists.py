from __future__ import annotations

from pathlib import Path

from .solver import DEFAULT_WORD_LENGTH, SUPPORTED_WORD_LENGTHS, load_words

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
EXTENDED_PATHS = {
    word_length: DATA_DIR / f"words_{word_length}.txt"
    for word_length in SUPPORTED_WORD_LENGTHS
}


def load_default_word_lists(word_length: int = DEFAULT_WORD_LENGTH) -> tuple[list[str], list[str]]:
    if word_length not in SUPPORTED_WORD_LENGTHS:
        raise ValueError(f"word_length must be one of {SUPPORTED_WORD_LENGTHS}")

    extended_path = EXTENDED_PATHS[word_length]
    extended = load_words(extended_path, word_length)
    if not extended:
        raise RuntimeError(f"No {word_length}-letter words found at {extended_path}")
    return [], extended
