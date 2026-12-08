const SUPPORTED_WORD_LENGTHS = [3, 4, 5, 6, 7, 8, 9, 10];
const GRAY = 0;
const YELLOW = 1;
const GREEN = 2;
const DEFAULT_FIRST_GUESSES = new Map([
  [3, "sae"],
  [4, "sare"],
  [5, "tares"],
  [6, "caries"],
  [7, "tarlies"],
  [8, "ceratins"],
  [9, "contrails"],
  [10, "centralise"],
]);

const wordLists = new Map();
let firstGuessStats = new Map();

self.addEventListener("message", async (event) => {
  const { type, payload = {} } = event.data;
  try {
    if (type === "init") {
      await init();
      self.postMessage({ type: "ready" });
    } else if (type === "recommend") {
      const result = recommend(payload.history || [], payload.wordLength || 7);
      self.postMessage({ type: "result", payload: { ...result, requestId: payload.requestId } });
    }
  } catch (error) {
    self.postMessage({ type: "error", payload: { message: error.message || String(error), requestId: payload.requestId } });
  }
});

async function init() {
  const [firstGuessPayload] = await Promise.all([
    fetch("./data/first_guesses.json").then((res) => (res.ok ? res.json() : null)).catch(() => null),
    Promise.all(SUPPORTED_WORD_LENGTHS.map(async (wordLength) => {
      const extendedText = await fetch(`./data/words_${wordLength}.txt`).then((res) => res.text());
      const commonAnswers = [];
      const extendedWords = uniqueWords(extendedText.split(/\r?\n/), wordLength);
      const allowedGuesses = uniqueWords([...extendedWords, ...commonAnswers], wordLength);
      const allowedRank = new Map(allowedGuesses.map((word, index) => [word, index]));
      wordLists.set(wordLength, { commonAnswers, extendedWords, allowedGuesses, allowedRank });
    })),
  ]);
  firstGuessStats = loadFirstGuessStats(firstGuessPayload);
}

function loadFirstGuessStats(payload) {
  const stats = new Map();
  const guesses = payload?.guesses || {};
  for (const [rawLength, item] of Object.entries(guesses)) {
    const wordLength = Number(rawLength);
    if (!SUPPORTED_WORD_LENGTHS.includes(wordLength)) continue;
    stats.set(wordLength, {
      word: item.word,
      entropy: item.entropy,
      expectedRemaining: item.expectedRemaining,
      worstBucket: item.worstBucket,
      candidateCount: item.candidateCount,
      searchPoolSize: item.searchPoolSize,
      searchPolicy: item.searchPolicy,
    });
  }
  for (const [wordLength, word] of DEFAULT_FIRST_GUESSES.entries()) {
    if (!stats.has(wordLength)) {
      stats.set(wordLength, {
        word,
        entropy: 0,
        expectedRemaining: 0,
        worstBucket: 0,
        candidateCount: 0,
        searchPoolSize: 0,
        searchPolicy: "fallback_static_probe",
      });
    }
  }
  return stats;
}

function cleanWord(word, wordLength) {
  const value = String(word || "").trim().toLowerCase();
  const pattern = new RegExp(`^[a-z]{${wordLength}}$`);
  return pattern.test(value) ? value : null;
}

function uniqueWords(words, wordLength) {
  const seen = new Set();
  const out = [];
  for (const raw of words) {
    const word = cleanWord(raw, wordLength);
    if (word && !seen.has(word)) {
      seen.add(word);
      out.push(word);
    }
  }
  return out;
}

function scoreGuess(guess, answer) {
  const wordLength = guess.length;
  const result = Array(wordLength).fill(GRAY);
  const remaining = new Map();
  for (const char of answer) remaining.set(char, (remaining.get(char) || 0) + 1);

  for (let index = 0; index < wordLength; index += 1) {
    if (guess[index] === answer[index]) {
      result[index] = GREEN;
      remaining.set(guess[index], remaining.get(guess[index]) - 1);
    }
  }
  for (let index = 0; index < wordLength; index += 1) {
    if (result[index] === GREEN) continue;
    const count = remaining.get(guess[index]) || 0;
    if (count > 0) {
      result[index] = YELLOW;
      remaining.set(guess[index], count - 1);
    }
  }
  return result;
}

function feedbackKey(feedback) {
  let key = 0;
  let factor = 1;
  for (const value of feedback) {
    key += value * factor;
    factor *= 3;
  }
  return key;
}

function matchesHistory(word, history) {
  return history.every((record) => feedbackKey(scoreGuess(record.guess, word)) === feedbackKey(record.feedback));
}

function filterWords(words, history) {
  if (!history.length) return [...words];
  return words.filter((word) => matchesHistory(word, history));
}

function recommend(history, wordLength) {
  if (!wordLists.has(wordLength)) throw new Error(`不支持 ${wordLength} 字母模式。`);
  const listState = wordLists.get(wordLength);
  const normalizedHistory = history.map((record) => ({
    guess: cleanWord(record.guess, wordLength),
    feedback: record.feedback,
  })).filter((record) => record.guess && Array.isArray(record.feedback) && record.feedback.length === wordLength);

  let candidates = filterWords(uniqueWords([...listState.extendedWords, ...listState.commonAnswers], wordLength), normalizedHistory);
  let mode = "extended";
  if (!candidates.length) {
    candidates = syntheticCandidates(normalizedHistory, wordLength);
    mode = "synthetic";
  }

  const recommendations = recommendationsFor(candidates, normalizedHistory, mode, wordLength, listState, 30);
  return {
    wordLength,
    mode,
    candidateCount: candidates.length,
    recommendations,
  };
}

function recommendationsFor(candidates, history, mode, wordLength, listState, limit) {
  if (!candidates.length) return [];
  const firstStats = firstGuessStats.get(wordLength) || { word: DEFAULT_FIRST_GUESSES.get(wordLength) };
  const firstGuess = firstStats.word;
  if (!history.length && listState.allowedRank.has(firstGuess)) {
    const candidateSet = new Set(candidates);
    if (mode === "extended" && firstStats.candidateCount === candidates.length) {
      return [{
        word: firstGuess,
        entropy: firstStats.entropy,
        expectedRemaining: firstStats.expectedRemaining,
        worstBucket: firstStats.worstBucket,
        isPossibleAnswer: candidateSet.has(firstGuess),
        source: mode,
      }];
    }
    return [scoreWord(firstGuess, candidates, candidateSet, mode)];
  }
  if (candidates.length <= 3) {
    return candidates.slice(0, limit).map((word) => ({
      word,
      entropy: 0,
      expectedRemaining: 1,
      worstBucket: 1,
      isPossibleAnswer: true,
      source: mode,
    }));
  }

  const candidateSet = new Set(candidates);
  const guessPool = selectGuessPool(candidates, history, mode, wordLength, listState);
  const scores = guessPool.map((word) => scoreWord(word, candidates, candidateSet, mode));
  scores.sort((a, b) => {
    return (
      b.entropy - a.entropy ||
      a.expectedRemaining - b.expectedRemaining ||
      a.worstBucket - b.worstBucket ||
      Number(!a.isPossibleAnswer) - Number(!b.isPossibleAnswer) ||
      (listState.allowedRank.get(a.word) ?? 1e9) - (listState.allowedRank.get(b.word) ?? 1e9) ||
      a.word.localeCompare(b.word)
    );
  });
  if (mode === "extended" && history.length) {
    scores.push(...optimizedProbeScores(candidates, history, candidateSet, scores, wordLength, listState));
    scores.sort((a, b) => {
      return (
        b.entropy - a.entropy ||
        a.expectedRemaining - b.expectedRemaining ||
        a.worstBucket - b.worstBucket ||
        Number(!a.isPossibleAnswer) - Number(!b.isPossibleAnswer) ||
        (listState.allowedRank.get(a.word) ?? 1e9) - (listState.allowedRank.get(b.word) ?? 1e9) ||
        a.word.localeCompare(b.word)
      );
    });
  }
  return scores.slice(0, limit);
}

function selectGuessPool(candidates, history, mode, wordLength, listState) {
  let maxPool;
  if (mode === "synthetic") maxPool = 900;
  else if (candidates.length <= 500) maxPool = 5000;
  else maxPool = 2800;

  const alreadyGuessed = new Set(history.map((record) => record.guess));
  const candidateSet = new Set(candidates);
  const [positional, overall] = candidateLetterStats(candidates, wordLength);
  const answerBudget = candidates.length <= 500 ? maxPool : Math.max(200, Math.floor(maxPool * 0.65));
  const base = uniqueWords([...candidates, ...listState.commonAnswers], wordLength).slice(0, answerBudget);
  if (base.length >= maxPool) return base.slice(0, maxPool);

  const scored = [];
  for (const word of listState.allowedGuesses) {
    if (candidateSet.has(word) || alreadyGuessed.has(word)) continue;
    scored.push({
      word,
      score: staticProbeScore(word, positional, overall, candidates.length, wordLength),
      rank: listState.allowedRank.get(word) ?? 1e9,
    });
  }
  scored.sort((a, b) => b.score - a.score || a.rank - b.rank || a.word.localeCompare(b.word));
  return uniqueWords([...base, ...scored.slice(0, maxPool - base.length).map((item) => item.word)], wordLength);
}

function optimizedProbeScores(candidates, history, candidateSet, realScores, wordLength, listState) {
  const realProbes = realScores.filter((score) => !score.isPossibleAnswer);
  if (!realProbes.length || candidates.length <= 3) return [];

  const baseline = realProbes[0];
  const optimizedWords = optimizedProbeWords(candidates, history, realProbes.slice(0, 40), wordLength, listState, 220);
  const scored = optimizedWords.map(({ word, baseWord }) => scoreWord(word, candidates, candidateSet, "optimized", baseWord));
  return scored.filter((item) => (
    item.entropy >= baseline.entropy + 0.02 ||
    item.expectedRemaining <= baseline.expectedRemaining * 0.98 ||
    item.worstBucket <= baseline.worstBucket * 0.95
  )).sort((a, b) => (
    b.entropy - a.entropy ||
    a.expectedRemaining - b.expectedRemaining ||
    a.worstBucket - b.worstBucket ||
    a.word.localeCompare(b.word)
  )).slice(0, 40);
}

function optimizedProbeWords(candidates, history, seedScores, wordLength, listState, maxWords) {
  const constraints = deriveConstraints(history, wordLength);
  const [positional, overall] = candidateLetterStats(candidates, wordLength);
  const alreadyGuessed = new Set(history.map((record) => record.guess));
  const allowedSet = new Set(listState.allowedGuesses);
  const out = [];
  const seen = new Set();

  for (const seedScore of seedScores) {
    const words = mutatedProbeWords(seedScore.word, constraints, positional, overall, candidates.length, wordLength);
    for (const word of words) {
      if (seen.has(word) || allowedSet.has(word) || alreadyGuessed.has(word)) continue;
      seen.add(word);
      out.push({ word, baseWord: seedScore.word });
      if (out.length >= maxWords) return out;
    }
  }
  return out;
}

function mutatedProbeWords(seed, constraints, positional, overall, candidateCount, wordLength) {
  const lowPositions = lowValuePositions(seed, constraints, wordLength);
  if (!lowPositions.length) return [];

  let beam = [seed];
  for (const index of lowPositions.slice(0, Math.min(4, wordLength))) {
    const options = replacementLetters(seed, index, constraints, positional, overall);
    if (!options.length) continue;
    const nextBeam = [...beam];
    for (const word of beam) {
      for (const char of options.slice(0, 8)) {
        if (word[index] === char) continue;
        nextBeam.push(`${word.slice(0, index)}${char}${word.slice(index + 1)}`);
      }
    }
    beam = uniqueWords(nextBeam, wordLength)
      .sort((a, b) => staticProbeScore(b, positional, overall, candidateCount, wordLength) - staticProbeScore(a, positional, overall, candidateCount, wordLength))
      .slice(0, 24);
  }
  return beam.filter((word) => word !== seed);
}

function replacementLetters(seed, index, constraints, positional, overall) {
  const globalBanned = new Set([...constraints.maxCounts.entries()].filter(([, count]) => count === 0).map(([char]) => char));
  const existing = new Set(seed);
  const total = Math.max(1, [...overall.values()].reduce((sum, count) => sum + count, 0) || seed.length);
  const scored = [];

  for (let code = 97; code <= 122; code += 1) {
    const char = String.fromCharCode(code);
    if (globalBanned.has(char) || char === seed[index]) continue;
    const duplicatePenalty = existing.has(char) ? total * 0.35 : 0;
    const fixedPenalty = constraints.fixed[index] === char ? total * 0.45 : 0;
    const forbiddenPenalty = constraints.forbiddenByPosition[index].has(char) ? total * 0.18 : 0;
    const score = (positional[index].get(char) || 0) * 1.5 + (overall.get(char) || 0) - duplicatePenalty - fixedPenalty - forbiddenPenalty;
    if (score > 0) scored.push({ char, score });
  }

  scored.sort((a, b) => b.score - a.score || a.char.localeCompare(b.char));
  return scored.map((item) => item.char);
}

function lowValuePositions(word, constraints, wordLength) {
  const counts = new Map();
  for (const char of word) counts.set(char, (counts.get(char) || 0) + 1);
  const globalBanned = new Set([...constraints.maxCounts.entries()].filter(([, count]) => count === 0).map(([char]) => char));
  const scored = [];

  for (let index = 0; index < wordLength; index += 1) {
    const char = word[index];
    let penalty = 0;
    if (globalBanned.has(char)) penalty += 5;
    if (constraints.fixed[index] === char) penalty += 4;
    if (constraints.forbiddenByPosition[index].has(char)) penalty += 2;
    if ((counts.get(char) || 0) > 1) penalty += (counts.get(char) || 0) - 1;
    if (constraints.maxCounts.has(char) && (counts.get(char) || 0) > constraints.maxCounts.get(char)) penalty += 4;
    if (penalty) scored.push({ index, penalty });
  }

  scored.sort((a, b) => b.penalty - a.penalty || a.index - b.index);
  return scored.slice(0, wordLength).map((item) => item.index);
}

function candidateLetterStats(candidates, wordLength) {
  const positional = Array.from({ length: wordLength }, () => new Map());
  const overall = new Map();
  for (const candidate of candidates) {
    const seen = new Set();
    for (let index = 0; index < wordLength; index += 1) {
      const char = candidate[index];
      positional[index].set(char, (positional[index].get(char) || 0) + 1);
      seen.add(char);
    }
    for (const char of seen) overall.set(char, (overall.get(char) || 0) + 1);
  }
  return [positional, overall];
}

function staticProbeScore(word, positional, overall, candidateCount, wordLength) {
  const repeatedPenalty = wordLength - new Set(word).size;
  const seen = new Set();
  let score = 0;
  for (let index = 0; index < wordLength; index += 1) {
    const char = word[index];
    score += (positional[index].get(char) || 0) * 1.5;
    if (!seen.has(char)) {
      score += overall.get(char) || 0;
      seen.add(char);
    }
  }
  return score - repeatedPenalty * Math.max(1, candidateCount) * 0.6;
}

function scoreWord(guess, candidates, candidateSet, source, baseWord = null) {
  const buckets = new Map();
  for (const answer of candidates) {
    const key = feedbackKey(scoreGuess(guess, answer));
    buckets.set(key, (buckets.get(key) || 0) + 1);
  }
  const total = candidates.length;
  let entropy = 0;
  let expectedRemaining = 0;
  let worstBucket = 0;
  for (const count of buckets.values()) {
    const probability = count / total;
    entropy -= probability * Math.log2(probability);
    expectedRemaining += (count * count) / total;
    worstBucket = Math.max(worstBucket, count);
  }
  return {
    word: guess,
    entropy,
    expectedRemaining,
    worstBucket,
    isPossibleAnswer: candidateSet.has(guess),
    source,
    baseWord,
  };
}

function syntheticCandidates(history, wordLength) {
  const constraints = deriveConstraints(history, wordLength);
  const perPosition = positionLetterOptions(constraints, wordLength);
  const limit = 5000;
  const out = [];
  const seen = new Set();
  let attempts = limit * 80;
  while (attempts > 0 && out.length < limit) {
    attempts -= 1;
    let word = "";
    for (const options of perPosition) {
      word += options[Math.floor(Math.random() * options.length)];
    }
    if (seen.has(word)) continue;
    seen.add(word);
    if (countConstraintsOk(word, constraints) && matchesHistory(word, history)) out.push(word);
  }
  return out;
}

function deriveConstraints(history, wordLength) {
  const fixed = Array(wordLength).fill(null);
  const forbiddenByPosition = Array.from({ length: wordLength }, () => new Set());
  const minCounts = new Map();
  const maxCounts = new Map();

  for (const record of history) {
    const presentCounts = new Map();
    const rowCounts = new Map();
    for (const char of record.guess) rowCounts.set(char, (rowCounts.get(char) || 0) + 1);

    for (let index = 0; index < wordLength; index += 1) {
      const char = record.guess[index];
      const feedback = record.feedback[index];
      if (feedback === GREEN) {
        fixed[index] = char;
        presentCounts.set(char, (presentCounts.get(char) || 0) + 1);
      } else if (feedback === YELLOW) {
        forbiddenByPosition[index].add(char);
        presentCounts.set(char, (presentCounts.get(char) || 0) + 1);
      } else {
        forbiddenByPosition[index].add(char);
      }
    }
    for (const [char, count] of presentCounts.entries()) {
      minCounts.set(char, Math.max(minCounts.get(char) || 0, count));
    }
    for (const [char, guessedCount] of rowCounts.entries()) {
      const present = presentCounts.get(char) || 0;
      if (present < guessedCount) {
        maxCounts.set(char, Math.min(maxCounts.get(char) ?? wordLength, present));
      }
    }
  }
  return { fixed, forbiddenByPosition, minCounts, maxCounts };
}

function positionLetterOptions(constraints, wordLength) {
  const alphabet = [..."etaoinshrdlcumwfgypbvkjxqz"];
  const globalBanned = new Set([...constraints.maxCounts.entries()].filter(([, count]) => count === 0).map(([char]) => char));
  return Array.from({ length: wordLength }, (_, index) => {
    if (constraints.fixed[index]) return [constraints.fixed[index]];
    return alphabet.filter((char) => !constraints.forbiddenByPosition[index].has(char) && !globalBanned.has(char));
  });
}

function countConstraintsOk(word, constraints) {
  const counts = new Map();
  for (const char of word) counts.set(char, (counts.get(char) || 0) + 1);
  for (const [char, count] of constraints.minCounts.entries()) {
    if ((counts.get(char) || 0) < count) return false;
  }
  for (const [char, count] of constraints.maxCounts.entries()) {
    if ((counts.get(char) || 0) > count) return false;
  }
  return true;
}
