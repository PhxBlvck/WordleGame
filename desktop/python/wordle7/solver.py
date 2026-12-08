from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import product
from math import log2
from pathlib import Path
from random import Random
from typing import Iterable, Sequence

SUPPORTED_WORD_LENGTHS = tuple(range(3, 11))
DEFAULT_WORD_LENGTH = 7
GRAY = 0
YELLOW = 1
GREEN = 2
FALLBACK_FIRST_GUESSES = {
    3: "sae",
    4: "sare",
    5: "tares",
    6: "caries",
    7: "tarlies",
    8: "ceratins",
    9: "contrails",
    10: "centralise",
}
Feedback = tuple[int, ...]


@dataclass(frozen=True)
class GuessRecord:
    guess: str
    feedback: Feedback


@dataclass(frozen=True)
class GuessScore:
    word: str
    entropy: float
    expected_remaining: float
    worst_bucket: int
    is_possible_answer: bool
    source: str
    base_word: str | None = None


@dataclass(frozen=True)
class FirstGuessStats:
    word: str
    entropy: float
    expected_remaining: float
    worst_bucket: int
    candidate_count: int
    search_pool_size: int
    search_policy: str


def _load_first_guess_stats() -> dict[int, FirstGuessStats]:
    path = Path(__file__).resolve().parent.parent / "data" / "first_guesses.json"
    stats: dict[int, FirstGuessStats] = {}
    if path.exists():
        payload = json.loads(path.read_text(encoding="utf-8"))
        for raw_length, item in payload.get("guesses", {}).items():
            word_length = int(raw_length)
            if word_length not in SUPPORTED_WORD_LENGTHS:
                continue
            stats[word_length] = FirstGuessStats(
                word=str(item["word"]),
                entropy=float(item["entropy"]),
                expected_remaining=float(item["expectedRemaining"]),
                worst_bucket=int(item["worstBucket"]),
                candidate_count=int(item["candidateCount"]),
                search_pool_size=int(item["searchPoolSize"]),
                search_policy=str(item["searchPolicy"]),
            )

    for word_length, word in FALLBACK_FIRST_GUESSES.items():
        stats.setdefault(
            word_length,
            FirstGuessStats(
                word=word,
                entropy=0.0,
                expected_remaining=0.0,
                worst_bucket=0,
                candidate_count=0,
                search_pool_size=0,
                search_policy="fallback_static_probe",
            ),
        )
    return stats


FIRST_GUESS_STATS = _load_first_guess_stats()
DEFAULT_FIRST_GUESSES = {
    word_length: stats.word
    for word_length, stats in FIRST_GUESS_STATS.items()
}


def clean_word(word: str, word_length: int = DEFAULT_WORD_LENGTH) -> str | None:
    word = word.strip().lower()
    if len(word) == word_length and word.isalpha():
        return word
    return None


def unique_words(words: Iterable[str], word_length: int = DEFAULT_WORD_LENGTH) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in words:
        word = clean_word(raw, word_length)
        if word and word not in seen:
            seen.add(word)
            out.append(word)
    return out


def load_words(path: Path, word_length: int = DEFAULT_WORD_LENGTH) -> list[str]:
    if not path.exists():
        return []
    return unique_words(path.read_text(encoding="utf-8").splitlines(), word_length)


def score_guess(guess: str, answer: str) -> Feedback:
    guess = guess.lower()
    answer = answer.lower()
    word_length = len(guess)
    if word_length != len(answer) or not guess.isalpha() or not answer.isalpha():
        raise ValueError("guess and answer must have the same alphabetic length")

    result = [GRAY] * word_length
    remaining = Counter(answer)

    for index, char in enumerate(guess):
        if char == answer[index]:
            result[index] = GREEN
            remaining[char] -= 1

    for index, char in enumerate(guess):
        if result[index] == GREEN:
            continue
        if remaining[char] > 0:
            result[index] = YELLOW
            remaining[char] -= 1

    return tuple(result)


def feedback_to_text(feedback: Feedback) -> str:
    chars = {GRAY: "B", YELLOW: "Y", GREEN: "G"}
    return "".join(chars[item] for item in feedback)


def parse_feedback(text: str, word_length: int = DEFAULT_WORD_LENGTH) -> Feedback:
    mapping = {
        "b": GRAY,
        "x": GRAY,
        "0": GRAY,
        ".": GRAY,
        "1": GRAY,
        "y": YELLOW,
        "2": YELLOW,
        "?": YELLOW,
        "g": GREEN,
        "3": GREEN,
        "!": GREEN,
    }
    values = []
    for char in text.strip().lower():
        if char.isspace():
            continue
        if char not in mapping:
            raise ValueError("feedback must use B/Y/G, 1/2/3, or X/?/!")
        values.append(mapping[char])
    if len(values) != word_length:
        raise ValueError(f"feedback must contain exactly {word_length} cells")
    return tuple(values)


def matches_history(word: str, history: Sequence[GuessRecord]) -> bool:
    return all(score_guess(record.guess, word) == record.feedback for record in history)


def filter_words(words: Sequence[str], history: Sequence[GuessRecord]) -> list[str]:
    if not history:
        return list(words)
    return [word for word in words if matches_history(word, history)]


class WordleSolver:
    def __init__(
        self,
        common_answers: Sequence[str],
        extended_words: Sequence[str],
        *,
        word_length: int = DEFAULT_WORD_LENGTH,
        synthetic_limit: int = 30000,
    ) -> None:
        if word_length not in SUPPORTED_WORD_LENGTHS:
            raise ValueError(f"word_length must be one of {SUPPORTED_WORD_LENGTHS}")
        self.word_length = word_length
        self.common_answers = unique_words(common_answers, word_length)
        self.extended_words = unique_words(extended_words, word_length)
        merged_allowed = [*self.extended_words, *self.common_answers]
        self.allowed_guesses = unique_words(merged_allowed, word_length)
        self._allowed_rank = {word: index for index, word in enumerate(self.allowed_guesses)}
        self.synthetic_limit = synthetic_limit
        self.history: list[GuessRecord] = []
        self._synthetic_cache_key: tuple[GuessRecord, ...] | None = None
        self._synthetic_cache: list[str] = []

    def add_guess(self, guess: str, feedback: Feedback) -> None:
        guess = clean_word(guess, self.word_length) or ""
        if not guess:
            raise ValueError(f"guess must be exactly {self.word_length} alphabetic letters")
        if len(feedback) != self.word_length or any(item not in (GRAY, YELLOW, GREEN) for item in feedback):
            raise ValueError(f"feedback must contain {self.word_length} valid cell states")
        self.history.append(GuessRecord(guess, tuple(feedback)))
        self._synthetic_cache_key = None

    def undo(self) -> None:
        if self.history:
            self.history.pop()
            self._synthetic_cache_key = None

    def reset(self) -> None:
        self.history.clear()
        self._synthetic_cache_key = None

    def import_words(self, words: Iterable[str], *, as_common: bool = False) -> int:
        cleaned = unique_words(words, self.word_length)
        before = len(self.extended_words)
        self.extended_words = unique_words([*self.extended_words, *cleaned], self.word_length)
        self.allowed_guesses = unique_words([*self.allowed_guesses, *cleaned], self.word_length)
        self._allowed_rank = {word: index for index, word in enumerate(self.allowed_guesses)}
        if as_common:
            self.common_answers = unique_words([*self.common_answers, *cleaned], self.word_length)
        return len(self.extended_words) - before

    def candidates(self) -> tuple[list[str], str]:
        extended_answers = unique_words([*self.extended_words, *self.common_answers], self.word_length)
        extended = filter_words(extended_answers, self.history)
        if extended:
            return extended, "extended"

        return self.synthetic_candidates(), "synthetic"

    def synthetic_candidates(self) -> list[str]:
        key = tuple(self.history)
        if self._synthetic_cache_key == key:
            return list(self._synthetic_cache)

        constraints = _derive_constraints(self.history, self.word_length)
        per_position = _position_letter_options(constraints, self.word_length)
        total = 1
        for options in per_position:
            total *= len(options)
            if total > self.synthetic_limit:
                break

        if total <= self.synthetic_limit:
            candidates = [
                "".join(chars)
                for chars in product(*per_position)
                if _count_constraints_ok("".join(chars), constraints)
            ]
        else:
            candidates = _sample_synthetic(per_position, constraints, self.synthetic_limit)

        candidates = [word for word in candidates if matches_history(word, self.history)]
        self._synthetic_cache_key = key
        self._synthetic_cache = candidates[: self.synthetic_limit]
        return list(self._synthetic_cache)

    def recommendations(self, limit: int = 20) -> list[GuessScore]:
        candidates, source = self.candidates()
        if not candidates:
            return []

        first_guess_stats = FIRST_GUESS_STATS[self.word_length]
        first_guess = first_guess_stats.word
        if not self.history and first_guess in self.allowed_guesses:
            candidate_set = set(candidates)
            if source == "extended" and first_guess_stats.candidate_count == len(candidates):
                return [
                    GuessScore(
                        first_guess,
                        first_guess_stats.entropy,
                        first_guess_stats.expected_remaining,
                        first_guess_stats.worst_bucket,
                        first_guess in candidate_set,
                        source,
                    )
                ]
            return [self._score_word(first_guess, candidates, candidate_set, source)]

        if len(candidates) <= 3:
            return [
                GuessScore(word, 0.0, 1.0, 1, True, source)
                for word in candidates[:limit]
            ]

        candidate_set = set(candidates)
        if source == "synthetic":
            guess_pool = self._select_guess_pool(candidates, source, max_pool=900)
        else:
            guess_pool = self._select_guess_pool(candidates, source)

        scores = [self._score_word(word, candidates, candidate_set, source) for word in guess_pool]
        scores.sort(
            key=lambda item: (
                -item.entropy,
                item.expected_remaining,
                item.worst_bucket,
                not item.is_possible_answer,
                self._allowed_rank.get(item.word, 10**9),
                item.word,
            )
        )
        if source == "extended" and self.history:
            scores.extend(self._optimized_probe_scores(candidates, candidate_set, scores))
            scores.sort(
                key=lambda item: (
                    -item.entropy,
                    item.expected_remaining,
                    item.worst_bucket,
                    not item.is_possible_answer,
                    self._allowed_rank.get(item.word, 10**9),
                    item.word,
                )
            )
        return scores[:limit]

    def _select_guess_pool(
        self,
        candidates: Sequence[str],
        source: str,
        *,
        max_pool: int | None = None,
    ) -> list[str]:
        if max_pool is None:
            if len(candidates) <= 80:
                max_pool = 5000
            elif len(candidates) <= 500:
                max_pool = 5000
            else:
                max_pool = 2800

        already_guessed = {record.guess for record in self.history}
        candidate_set = set(candidates)
        positional, overall = self._candidate_letter_stats(candidates)

        answer_budget = max_pool if len(candidates) <= 500 else max(200, int(max_pool * 0.65))
        base = unique_words([*candidates, *self.common_answers], self.word_length)[:answer_budget]
        if len(base) >= max_pool:
            return base[:max_pool]

        scored: list[tuple[float, int, str]] = []
        for word in self.allowed_guesses:
            if word in candidate_set or word in already_guessed:
                continue
            scored.append((self._static_probe_score(word, positional, overall, len(candidates)), self._allowed_rank.get(word, 10**9), word))

        scored.sort(key=lambda item: (-item[0], item[1], item[2]))
        needed = max_pool - len(base)
        return unique_words([*base, *(word for _score, _rank, word in scored[:needed])], self.word_length)

    def _optimized_probe_scores(
        self,
        candidates: Sequence[str],
        candidate_set: set[str],
        real_scores: Sequence[GuessScore],
    ) -> list[GuessScore]:
        real_probes = [score for score in real_scores if not score.is_possible_answer]
        if not real_probes or len(candidates) <= 3:
            return []

        baseline = real_probes[0]
        optimized_words = self._optimized_probe_words(candidates, real_probes[:40], max_words=220)
        if not optimized_words:
            return []

        scored = [
            self._score_word(word, candidates, candidate_set, "optimized", base_word=base_word)
            for word, base_word in optimized_words
        ]
        filtered = [
            item
            for item in scored
            if (
                item.entropy >= baseline.entropy + 0.02
                or item.expected_remaining <= baseline.expected_remaining * 0.98
                or item.worst_bucket <= baseline.worst_bucket * 0.95
            )
        ]
        filtered.sort(key=lambda item: (-item.entropy, item.expected_remaining, item.worst_bucket, item.word))
        return filtered[:40]

    def _optimized_probe_words(
        self,
        candidates: Sequence[str],
        seed_scores: Sequence[GuessScore],
        *,
        max_words: int,
    ) -> list[tuple[str, str]]:
        constraints = _derive_constraints(self.history, self.word_length)
        positional, overall = self._candidate_letter_stats(candidates)
        already_guessed = {record.guess for record in self.history}
        allowed_set = set(self.allowed_guesses)
        out: list[tuple[str, str]] = []
        seen: set[str] = set()

        for seed_score in seed_scores:
            for word in self._mutated_probe_words(
                seed_score.word,
                constraints,
                positional,
                overall,
                len(candidates),
            ):
                if word in seen or word in allowed_set or word in already_guessed:
                    continue
                seen.add(word)
                out.append((word, seed_score.word))
                if len(out) >= max_words:
                    return out
        return out

    def _mutated_probe_words(
        self,
        seed: str,
        constraints: dict[str, object],
        positional: Sequence[Counter[str]],
        overall: Counter[str],
        candidate_count: int,
    ) -> list[str]:
        low_positions = _low_value_positions(seed, constraints, self.word_length)
        if not low_positions:
            return []

        beam: list[str] = [seed]
        for index in low_positions[: min(4, self.word_length)]:
            options = self._replacement_letters(seed, index, constraints, positional, overall)
            if not options:
                continue
            next_beam = list(beam)
            for word in beam:
                for char in options[:8]:
                    if word[index] == char:
                        continue
                    next_word = f"{word[:index]}{char}{word[index + 1:]}"
                    next_beam.append(next_word)
            next_beam = unique_words(next_beam, self.word_length)
            next_beam.sort(
                key=lambda word: -self._static_probe_score(word, positional, overall, candidate_count)
            )
            beam = next_beam[:24]

        return [word for word in beam if word != seed]

    def _replacement_letters(
        self,
        seed: str,
        index: int,
        constraints: dict[str, object],
        positional: Sequence[Counter[str]],
        overall: Counter[str],
    ) -> list[str]:
        max_counts = constraints["max_counts"]
        fixed = constraints["fixed"]
        forbidden_by_position = constraints["forbidden_by_position"]
        assert isinstance(max_counts, dict)
        assert isinstance(fixed, list)
        assert isinstance(forbidden_by_position, list)

        global_banned = {char for char, max_count in max_counts.items() if max_count == 0}
        existing = set(seed)
        scored: list[tuple[float, str]] = []
        total = max(1, sum(overall.values()) or len(seed))
        for code in range(ord("a"), ord("z") + 1):
            char = chr(code)
            if char in global_banned or char == seed[index]:
                continue
            duplicate_penalty = total * 0.35 if char in existing else 0.0
            fixed_penalty = total * 0.45 if fixed[index] == char else 0.0
            forbidden_penalty = total * 0.18 if char in forbidden_by_position[index] else 0.0
            score = positional[index][char] * 1.5 + overall[char] - duplicate_penalty - fixed_penalty - forbidden_penalty
            if score > 0:
                scored.append((score, char))

        scored.sort(key=lambda item: (-item[0], item[1]))
        return [char for _score, char in scored]

    def _candidate_letter_stats(self, candidates: Sequence[str]) -> tuple[list[Counter[str]], Counter[str]]:
        positional: list[Counter[str]] = [Counter() for _ in range(self.word_length)]
        overall: Counter[str] = Counter()
        for candidate in candidates:
            seen: set[str] = set()
            for index, char in enumerate(candidate):
                positional[index][char] += 1
                seen.add(char)
            overall.update(seen)
        return positional, overall

    def _static_probe_score(
        self,
        word: str,
        positional: Sequence[Counter[str]],
        overall: Counter[str],
        candidate_count: int,
    ) -> float:
        repeated_penalty = self.word_length - len(set(word))
        score = 0.0
        seen_letters: set[str] = set()
        for index, char in enumerate(word):
            score += positional[index][char] * 1.5
            if char not in seen_letters:
                score += overall[char]
                seen_letters.add(char)
        return score - repeated_penalty * max(1, candidate_count) * 0.6

    def _score_word(
        self,
        guess: str,
        candidates: Sequence[str],
        candidate_set: set[str],
        source: str,
        *,
        base_word: str | None = None,
    ) -> GuessScore:
        buckets: dict[Feedback, int] = defaultdict(int)
        for answer in candidates:
            buckets[score_guess(guess, answer)] += 1

        total = len(candidates)
        entropy = 0.0
        expected_remaining = 0.0
        worst_bucket = 0
        for count in buckets.values():
            probability = count / total
            entropy -= probability * log2(probability)
            expected_remaining += count * count / total
            worst_bucket = max(worst_bucket, count)

        return GuessScore(
            word=guess,
            entropy=entropy,
            expected_remaining=expected_remaining,
            worst_bucket=worst_bucket,
            is_possible_answer=guess in candidate_set,
            source=source,
            base_word=base_word,
        )


def _derive_constraints(history: Sequence[GuessRecord], word_length: int) -> dict[str, object]:
    fixed: list[str | None] = [None] * word_length
    forbidden_by_position: list[set[str]] = [set() for _ in range(word_length)]
    min_counts: Counter[str] = Counter()
    max_counts: dict[str, int] = {}

    for record in history:
        present_counts: Counter[str] = Counter()
        row_counts: Counter[str] = Counter(record.guess)

        for index, (char, feedback) in enumerate(zip(record.guess, record.feedback)):
            if feedback == GREEN:
                fixed[index] = char
                present_counts[char] += 1
            elif feedback == YELLOW:
                forbidden_by_position[index].add(char)
                present_counts[char] += 1
            else:
                forbidden_by_position[index].add(char)

        for char, count in present_counts.items():
            min_counts[char] = max(min_counts[char], count)

        for char, guessed_count in row_counts.items():
            if present_counts[char] < guessed_count:
                max_counts[char] = min(max_counts.get(char, word_length), present_counts[char])

    return {
        "fixed": fixed,
        "forbidden_by_position": forbidden_by_position,
        "min_counts": min_counts,
        "max_counts": max_counts,
    }


def _position_letter_options(constraints: dict[str, object], word_length: int) -> list[list[str]]:
    alphabet = list("etaoinshrdlcumwfgypbvkjxqz")
    fixed = constraints["fixed"]
    forbidden_by_position = constraints["forbidden_by_position"]
    max_counts = constraints["max_counts"]
    assert isinstance(fixed, list)
    assert isinstance(forbidden_by_position, list)
    assert isinstance(max_counts, dict)

    global_banned = {char for char, max_count in max_counts.items() if max_count == 0}
    options: list[list[str]] = []
    for index in range(word_length):
        fixed_char = fixed[index]
        if fixed_char:
            options.append([fixed_char])
            continue
        forbidden = forbidden_by_position[index] | global_banned
        options.append([char for char in alphabet if char not in forbidden])
    return options


def _low_value_positions(
    word: str,
    constraints: dict[str, object],
    word_length: int,
) -> list[int]:
    fixed = constraints["fixed"]
    forbidden_by_position = constraints["forbidden_by_position"]
    max_counts = constraints["max_counts"]
    assert isinstance(fixed, list)
    assert isinstance(forbidden_by_position, list)
    assert isinstance(max_counts, dict)

    counts = Counter(word)
    global_banned = {char for char, max_count in max_counts.items() if max_count == 0}
    scored: list[tuple[int, int]] = []

    for index, char in enumerate(word):
        penalty = 0
        if char in global_banned:
            penalty += 5
        if fixed[index] == char:
            penalty += 4
        if char in forbidden_by_position[index]:
            penalty += 2
        if counts[char] > 1:
            penalty += counts[char] - 1
        if char in max_counts and counts[char] > max_counts[char]:
            penalty += 4
        if penalty:
            scored.append((-penalty, index))

    scored.sort()
    return [index for _score, index in scored[:word_length]]


def _count_constraints_ok(word: str, constraints: dict[str, object]) -> bool:
    counts = Counter(word)
    min_counts = constraints["min_counts"]
    max_counts = constraints["max_counts"]
    assert isinstance(min_counts, Counter)
    assert isinstance(max_counts, dict)

    for char, count in min_counts.items():
        if counts[char] < count:
            return False
    for char, count in max_counts.items():
        if counts[char] > count:
            return False
    return True


def _sample_synthetic(
    per_position: Sequence[Sequence[str]],
    constraints: dict[str, object],
    limit: int,
) -> list[str]:
    rng = Random(20260527)
    candidates: list[str] = []
    seen: set[str] = set()
    attempts = limit * 80
    for _ in range(attempts):
        word = "".join(rng.choice(options) for options in per_position)
        if word in seen:
            continue
        seen.add(word)
        if _count_constraints_ok(word, constraints):
            candidates.append(word)
            if len(candidates) >= limit:
                break
    return candidates
