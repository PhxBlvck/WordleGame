import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = dirname(dirname(fileURLToPath(import.meta.url)));
const WORD_LENGTHS = [3, 4, 5, 6, 7, 8, 9, 10];
const EXACT_ALL_LIMIT = 8000;
const SEARCH_POOL_LIMIT = 5000;

function readWords(wordLength) {
  const path = join(ROOT, "desktop", "python", "data", `words_${wordLength}.txt`);
  return readFileSync(path, "utf8")
    .split(/\r?\n/)
    .map((word) => word.trim().toLowerCase())
    .filter((word) => new RegExp(`^[a-z]{${wordLength}}$`).test(word));
}

function uniqueWords(words) {
  const seen = new Set();
  const out = [];
  for (const word of words) {
    if (!seen.has(word)) {
      seen.add(word);
      out.push(word);
    }
  }
  return out;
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
    for (const char of seen) {
      overall.set(char, (overall.get(char) || 0) + 1);
    }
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

function selectSearchPool(words, wordLength) {
  if (words.length <= EXACT_ALL_LIMIT) {
    return {
      words,
      policy: "all_allowed_words",
    };
  }

  const [positional, overall] = candidateLetterStats(words, wordLength);
  const scored = words.map((word, rank) => ({
    word,
    rank,
    score: staticProbeScore(word, positional, overall, words.length, wordLength),
  }));
  scored.sort((a, b) => b.score - a.score || a.rank - b.rank || a.word.localeCompare(b.word));
  return {
    words: scored.slice(0, SEARCH_POOL_LIMIT).map((item) => item.word),
    policy: `static_probe_top_${SEARCH_POOL_LIMIT}`,
  };
}

function feedbackKey(guess, answer) {
  const wordLength = guess.length;
  const result = new Uint8Array(wordLength);
  const remaining = new Int8Array(26);

  for (let index = 0; index < wordLength; index += 1) {
    remaining[answer.charCodeAt(index) - 97] += 1;
  }

  for (let index = 0; index < wordLength; index += 1) {
    const code = guess.charCodeAt(index) - 97;
    if (code === answer.charCodeAt(index) - 97) {
      result[index] = 2;
      remaining[code] -= 1;
    }
  }

  let key = 0;
  let factor = 1;
  for (let index = 0; index < wordLength; index += 1) {
    let value = result[index];
    const code = guess.charCodeAt(index) - 97;
    if (value !== 2 && remaining[code] > 0) {
      value = 1;
      remaining[code] -= 1;
    }
    key += value * factor;
    factor *= 3;
  }
  return key;
}

function scoreWord(guess, candidates, bucketSize) {
  const buckets = new Uint32Array(bucketSize);
  const touched = [];

  for (const answer of candidates) {
    const key = feedbackKey(guess, answer);
    if (buckets[key] === 0) {
      touched.push(key);
    }
    buckets[key] += 1;
  }

  const total = candidates.length;
  let entropy = 0;
  let expectedRemaining = 0;
  let worstBucket = 0;

  for (const key of touched) {
    const count = buckets[key];
    const probability = count / total;
    entropy -= probability * Math.log2(probability);
    expectedRemaining += (count * count) / total;
    worstBucket = Math.max(worstBucket, count);
  }

  return { entropy, expectedRemaining, worstBucket };
}

function bestFirstGuess(wordLength) {
  const words = uniqueWords(readWords(wordLength));
  const searchPool = selectSearchPool(words, wordLength);
  const bucketSize = 3 ** wordLength;
  let best = null;

  for (let index = 0; index < searchPool.words.length; index += 1) {
    const word = searchPool.words[index];
    const score = scoreWord(word, words, bucketSize);
    const item = {
      word,
      ...score,
      candidateCount: words.length,
      searchPoolSize: searchPool.words.length,
      searchPolicy: searchPool.policy,
    };
    if (
      !best ||
      item.entropy > best.entropy ||
      (item.entropy === best.entropy && item.expectedRemaining < best.expectedRemaining) ||
      (item.entropy === best.entropy &&
        item.expectedRemaining === best.expectedRemaining &&
        item.worstBucket < best.worstBucket)
    ) {
      best = item;
    }

    if ((index + 1) % 500 === 0 || index + 1 === searchPool.words.length) {
      console.log(`${wordLength}: ${index + 1}/${searchPool.words.length}`);
    }
  }

  return best;
}

function roundScore(value) {
  return Number(value.toFixed(6));
}

const output = {
  version: 1,
  generatedBy: "tools/precompute-first-guesses.mjs",
  method:
    "Exact Wordle feedback entropy over all candidate answers. For word lists above 8000 words, guesses are searched within the top 5000 static letter/position probe words.",
  wordLengths: WORD_LENGTHS,
  guesses: {},
};

for (const wordLength of WORD_LENGTHS) {
  const started = Date.now();
  const best = bestFirstGuess(wordLength);
  output.guesses[String(wordLength)] = {
    word: best.word,
    entropy: roundScore(best.entropy),
    expectedRemaining: roundScore(best.expectedRemaining),
    worstBucket: best.worstBucket,
    candidateCount: best.candidateCount,
    searchPoolSize: best.searchPoolSize,
    searchPolicy: best.searchPolicy,
  };
  console.log(`${wordLength}: best=${best.word} entropy=${best.entropy.toFixed(6)} seconds=${((Date.now() - started) / 1000).toFixed(1)}`);
}

const json = `${JSON.stringify(output, null, 2)}\n`;
const targets = [
  join(ROOT, "desktop", "python", "data", "first_guesses.json"),
  join(ROOT, "web", "data", "first_guesses.json"),
  join(ROOT, "android", "webview", "app", "src", "main", "assets", "data", "first_guesses.json"),
];

for (const target of targets) {
  mkdirSync(dirname(target), { recursive: true });
  writeFileSync(target, json, "utf8");
}
