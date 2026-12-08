from __future__ import annotations

import sys


def smoke_test() -> None:
    import tkinter  # noqa: F401

    from wordle7.gui import WordleApp  # noqa: F401
    from wordle7.wordlists import load_default_word_lists

    for word_length in range(3, 11):
        load_default_word_lists(word_length)


if __name__ == "__main__":
    if "--smoke-test" in sys.argv:
        smoke_test()
        raise SystemExit(0)

    from wordle7.gui import main

    main()
