from wordle7.solver import (
    FIRST_GUESS_STATS,
    GRAY,
    GREEN,
    YELLOW,
    WordleSolver,
    parse_feedback,
    score_guess,
)
from wordle7.wordlists import load_default_word_lists


def test_score_guess_handles_duplicates() -> None:
    assert score_guess("alleeet", "planetx") == (
        YELLOW,
        GREEN,
        GRAY,
        GRAY,
        GREEN,
        GRAY,
        YELLOW,
    )


def test_duplicate_gray_when_answer_has_fewer_copies() -> None:
    assert score_guess("letters", "tellers") == (
        YELLOW,
        GREEN,
        YELLOW,
        GRAY,
        GREEN,
        GREEN,
        GREEN,
    )


def test_parse_feedback() -> None:
    assert parse_feedback("BYG123!") == (GRAY, YELLOW, GREEN, GRAY, YELLOW, GREEN, GREEN)


def test_solver_filters_by_replayed_feedback() -> None:
    solver = WordleSolver(
        common_answers=["planetx", "tellers", "cabinet", "orchard"],
        extended_words=["planetx", "tellers", "cabinet", "orchard", "letters"],
        word_length=7,
    )
    feedback = score_guess("letters", "tellers")
    solver.add_guess("letters", feedback)
    candidates, mode = solver.candidates()
    assert mode == "extended"
    assert candidates == ["tellers"]


def test_solver_falls_back_to_extended_words() -> None:
    solver = WordleSolver(
        common_answers=["planetx"],
        extended_words=["planetx", "zephyrs"],
        word_length=7,
    )
    solver.add_guess("planetx", score_guess("planetx", "zephyrs"))
    candidates, mode = solver.candidates()
    assert mode == "extended"
    assert candidates == ["zephyrs"]


def test_solver_rejects_incomplete_feedback_values() -> None:
    solver = WordleSolver(common_answers=["planetx"], extended_words=["planetx"], word_length=7)
    try:
        solver.add_guess("planetx", (GRAY, GREEN, YELLOW, GRAY, GREEN, YELLOW, -1))
    except ValueError:
        return
    raise AssertionError("incomplete feedback should be rejected")


def test_solver_supports_five_letter_games() -> None:
    solver = WordleSolver(
        common_answers=[],
        extended_words=["stare", "crane", "slate"],
        word_length=5,
    )
    solver.add_guess("stare", score_guess("stare", "slate"))
    candidates, mode = solver.candidates()
    assert mode == "extended"
    assert candidates == ["slate"]


def test_solver_supports_six_letter_games() -> None:
    solver = WordleSolver(
        common_answers=[],
        extended_words=["saline", "retina", "retain"],
        word_length=6,
    )
    assert solver.recommendations(limit=1)[0].word in {"saline", "retina", "retain"}


def test_solver_supports_three_letter_games() -> None:
    solver = WordleSolver(
        common_answers=[],
        extended_words=["sae", "ate", "are"],
        word_length=3,
    )
    assert solver.recommendations(limit=1)[0].word == "sae"


def test_solver_supports_ten_letter_games() -> None:
    solver = WordleSolver(
        common_answers=[],
        extended_words=["centralise", "stearoline", "heartlines"],
        word_length=10,
    )
    assert solver.recommendations(limit=1)[0].word == "centralise"


def test_precomputed_first_guess_stats_are_used_for_full_word_list() -> None:
    stats = FIRST_GUESS_STATS[7]
    common, extended = load_default_word_lists(7)
    solver = WordleSolver(
        common_answers=common,
        extended_words=extended,
        word_length=7,
    )
    recommendation = solver.recommendations(limit=1)[0]
    assert recommendation.word == stats.word
    assert recommendation.entropy == stats.entropy


def test_optimized_probe_keeps_real_word_provenance() -> None:
    common, extended = load_default_word_lists(5)
    solver = WordleSolver(common, extended, word_length=5)
    solver.add_guess("tares", score_guess("tares", "bound"))
    recommendations = solver.recommendations(limit=10)
    optimized = [item for item in recommendations if item.source == "optimized"]
    assert optimized
    assert optimized[0].base_word
    assert optimized[0].word not in solver.allowed_guesses
