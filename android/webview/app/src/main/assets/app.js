const EMPTY = -1;
const GRAY = 0;
const YELLOW = 1;
const GREEN = 2;
const SUPPORTED_WORD_LENGTHS = [3, 4, 5, 6, 7, 8, 9, 10];

const stateClass = new Map([
  [EMPTY, ""],
  [GRAY, "gray"],
  [YELLOW, "yellow"],
  [GREEN, "green"],
]);

const stateText = new Map([
  [GRAY, "B"],
  [YELLOW, "Y"],
  [GREEN, "G"],
]);

const appTitle = document.querySelector("#appTitle");
const guessInput = document.querySelector("#guessInput");
const answerInput = document.querySelector("#answerInput");
const feedbackText = document.querySelector("#feedbackText");
const feedbackTiles = document.querySelector("#feedbackTiles");
const submitBtn = document.querySelector("#submitBtn");
const fillFeedbackBtn = document.querySelector("#fillFeedbackBtn");
const useTopBtn = document.querySelector("#useTopBtn");
const undoBtn = document.querySelector("#undoBtn");
const resetBtn = document.querySelector("#resetBtn");
const recommendBody = document.querySelector("#recommendBody");
const historyBoard = document.querySelector("#historyBoard");
const statusText = document.querySelector("#statusText");
const modeText = document.querySelector("#modeText");
const candidateText = document.querySelector("#candidateText");
const lengthSelect = document.querySelector("#lengthSelect");

let wordLength = 7;
let feedback = Array(wordLength).fill(EMPTY);
let feedbackCursor = 0;
let history = [];
let recommendations = [];
let workerReady = false;
let calculating = false;
let requestId = 0;

const worker = new Worker("./solver-worker.js", { type: "module" });

worker.addEventListener("message", (event) => {
  const { type, payload } = event.data;
  if (type === "ready") {
    workerReady = true;
    calculate();
  } else if (type === "result") {
    if (payload.requestId !== requestId || payload.wordLength !== wordLength) return;
    calculating = false;
    recommendations = payload.recommendations;
    renderRecommendations(payload);
    setButtonsEnabled(true);
  } else if (type === "error") {
    if (payload.requestId && payload.requestId !== requestId) return;
    calculating = false;
    statusText.textContent = payload.message;
    setButtonsEnabled(true);
  }
});

worker.postMessage({ type: "init" });

function setupLengthSelect() {
  lengthSelect.replaceChildren();
  for (const length of SUPPORTED_WORD_LENGTHS) {
    const option = document.createElement("option");
    option.value = String(length);
    option.textContent = `${length} 字母`;
    lengthSelect.append(option);
  }
  lengthSelect.value = String(wordLength);
}

function cleanWord(value) {
  return value.toLowerCase().replace(/[^a-z]/g, "").slice(0, wordLength);
}

function normalizeInputs() {
  guessInput.value = cleanWord(guessInput.value);
  answerInput.value = cleanWord(answerInput.value);
}

function applyWordLengthUi() {
  appTitle.textContent = `${wordLength} 字母 Wordle 解题器`;
  document.title = `${wordLength} 字母 Wordle 解题器`;
  document.documentElement.style.setProperty("--word-length", String(wordLength));
  guessInput.maxLength = wordLength;
  answerInput.maxLength = wordLength;
  feedbackText.maxLength = wordLength;
  lengthSelect.value = String(wordLength);
}

function renderFeedbackTiles() {
  feedbackTiles.replaceChildren();
  for (let index = 0; index < wordLength; index += 1) {
    const tile = document.createElement("button");
    tile.type = "button";
    tile.className = `tile ${stateClass.get(feedback[index]) || ""}`;
    if (index === feedbackCursor && feedbackCursor < wordLength) {
      tile.classList.add("active");
    }
    tile.textContent = feedback[index] === EMPTY ? "" : ["灰", "黄", "绿"][feedback[index]];
    tile.addEventListener("click", () => cycleTile(index));
    feedbackTiles.append(tile);
  }
  feedbackText.value = feedback.every(isFilled) ? feedback.map((item) => stateText.get(item)).join("") : "";
}

function cycleTile(index) {
  feedback[index] = feedback[index] === EMPTY ? GRAY : (feedback[index] + 1) % 3;
  feedbackCursor = Math.min(index + 1, wordLength);
  renderFeedbackTiles();
}

function isFilled(value) {
  return value === GRAY || value === YELLOW || value === GREEN;
}

function scoreGuess(guess, answer) {
  const result = Array(wordLength).fill(GRAY);
  const remaining = new Map();
  for (const char of answer) {
    remaining.set(char, (remaining.get(char) || 0) + 1);
  }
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

function tryFillFeedbackFromAnswer() {
  const guess = cleanWord(guessInput.value);
  const answer = cleanWord(answerInput.value);
  if (guess.length !== wordLength || answer.length !== wordLength) return false;
  feedback = scoreGuess(guess, answer);
  feedbackCursor = wordLength;
  renderFeedbackTiles();
  return true;
}

function parseFeedbackText() {
  const mapping = new Map([
    ["b", GRAY],
    ["x", GRAY],
    ["0", GRAY],
    [".", GRAY],
    ["1", GRAY],
    ["y", YELLOW],
    ["2", YELLOW],
    ["?", YELLOW],
    ["g", GREEN],
    ["3", GREEN],
    ["!", GREEN],
  ]);
  const values = [...feedbackText.value.toLowerCase()].filter((char) => !/\s/.test(char));
  if (values.length !== wordLength) return false;
  const parsed = values.map((char) => mapping.get(char));
  if (parsed.some((item) => item === undefined)) return false;
  feedback = parsed;
  feedbackCursor = wordLength;
  renderFeedbackTiles();
  return true;
}

function fillTopGuess() {
  if (!recommendations.length || calculating) return false;
  guessInput.value = recommendations[0].word;
  return true;
}

function submitFeedback() {
  normalizeInputs();
  const guess = guessInput.value;
  if (guess.length !== wordLength) {
    statusText.textContent = `请输入恰好 ${wordLength} 个英文字母。`;
    return;
  }
  if (!feedback.every(isFilled)) {
    const filled = tryFillFeedbackFromAnswer();
    if (!filled) {
      statusText.textContent = `请先输入 ${wordLength} 个反馈格；如设置谜底则会自动填充。`;
      return;
    }
  }
  history.push({ guess, feedback: [...feedback] });
  guessInput.value = "";
  feedback = Array(wordLength).fill(EMPTY);
  feedbackCursor = 0;
  renderFeedbackTiles();
  renderHistory();
  calculate();
}

function calculate() {
  if (!workerReady) return;
  calculating = true;
  requestId += 1;
  setButtonsEnabled(false);
  statusText.textContent = "正在计算推荐...";
  worker.postMessage({ type: "recommend", payload: { history, wordLength, requestId } });
}

function setButtonsEnabled(enabled) {
  submitBtn.disabled = !enabled;
  fillFeedbackBtn.disabled = !enabled;
  useTopBtn.disabled = !enabled || recommendations.length === 0;
  undoBtn.disabled = !enabled || history.length === 0;
  resetBtn.disabled = !enabled;
}

function renderHistory() {
  historyBoard.replaceChildren();
  if (!history.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = `还没有提交过猜测。先按 Enter 填入首选推荐，或手动输入一个 ${wordLength} 字母单词。`;
    historyBoard.append(empty);
    return;
  }
  history.forEach((record, index) => {
    const row = document.createElement("div");
    row.className = "history-row";
    const round = document.createElement("div");
    round.className = "round-index";
    round.textContent = String(index + 1);
    row.append(round);
    [...record.guess.toUpperCase()].forEach((letter, letterIndex) => {
      const cell = document.createElement("div");
      cell.className = `letter-cell tile ${stateClass.get(record.feedback[letterIndex])}`;
      cell.textContent = letter;
      row.append(cell);
    });
    const code = document.createElement("div");
    code.className = "feedback-code";
    code.textContent = record.feedback.map((item) => stateText.get(item)).join("");
    row.append(code);
    historyBoard.append(row);
  });
}

function renderRecommendations(payload) {
  recommendBody.replaceChildren();
  const modeLabel = payload.mode === "synthetic" ? "非真词兜底" : "大词表真实词";
  modeText.textContent = `${wordLength} 字母：${modeLabel}`;
  candidateText.textContent = `候选数量：${payload.candidateCount}`;
  statusText.textContent = `已输入 ${history.length} 轮，剩余 ${payload.candidateCount} 个候选`;

  recommendations.forEach((item) => {
    const row = document.createElement("tr");
    const sourceText = recommendationSourceText(item);
    row.innerHTML = `
      <td>${item.word}</td>
      <td>${item.entropy.toFixed(3)}</td>
      <td>${item.expectedRemaining.toFixed(2)}</td>
      <td>${item.worstBucket}</td>
      <td>${item.isPossibleAnswer ? "是" : "试探"}</td>
      <td>${sourceText}</td>
    `;
    row.addEventListener("dblclick", () => {
      guessInput.value = item.word;
    });
    recommendBody.append(row);
  });
}

function recommendationSourceText(item) {
  if (item.source === "optimized") {
    return item.baseWord ? `优化试探：${item.baseWord}` : "优化试探";
  }
  if (item.source === "synthetic") return "兜底";
  return "大词表";
}

function undo() {
  if (!history.length || calculating) return;
  history.pop();
  renderHistory();
  calculate();
}

function reset() {
  if (calculating) return;
  history = [];
  guessInput.value = "";
  feedback = Array(wordLength).fill(EMPTY);
  feedbackCursor = 0;
  renderFeedbackTiles();
  renderHistory();
  calculate();
}

function changeWordLength(nextLength) {
  if (!SUPPORTED_WORD_LENGTHS.includes(nextLength) || nextLength === wordLength) return;
  wordLength = nextLength;
  history = [];
  recommendations = [];
  guessInput.value = "";
  answerInput.value = "";
  feedback = Array(wordLength).fill(EMPTY);
  feedbackCursor = 0;
  applyWordLengthUi();
  renderFeedbackTiles();
  renderHistory();
  calculate();
}

guessInput.addEventListener("input", normalizeInputs);
answerInput.addEventListener("input", normalizeInputs);
feedbackText.addEventListener("change", parseFeedbackText);
submitBtn.addEventListener("click", submitFeedback);
fillFeedbackBtn.addEventListener("click", () => {
  if (!tryFillFeedbackFromAnswer()) statusText.textContent = `需要同时填写 ${wordLength} 字母猜测和 ${wordLength} 字母谜底。`;
});
useTopBtn.addEventListener("click", fillTopGuess);
undoBtn.addEventListener("click", undo);
resetBtn.addEventListener("click", reset);
lengthSelect.addEventListener("change", () => changeWordLength(Number(lengthSelect.value)));

document.addEventListener("keydown", (event) => {
  if (event.ctrlKey || event.altKey || event.metaKey) return;
  const active = document.activeElement;
  if (active === lengthSelect) return;
  if (event.key === "Enter") {
    event.preventDefault();
    if (!cleanWord(guessInput.value)) {
      fillTopGuess();
    } else {
      submitFeedback();
    }
    return;
  }
  if (active === answerInput || active === feedbackText) return;
  if (event.key === "1") {
    event.preventDefault();
    shortcutFeedback(GRAY);
  } else if (event.key === "2") {
    event.preventDefault();
    shortcutFeedback(YELLOW);
  } else if (event.key === "3") {
    event.preventDefault();
    shortcutFeedback(GREEN);
  } else if (event.key === "0") {
    event.preventDefault();
    feedbackCursor = Math.max(0, feedbackCursor - 1);
    feedback[feedbackCursor] = EMPTY;
    renderFeedbackTiles();
  }
});

function shortcutFeedback(value) {
  if (feedbackCursor >= wordLength) return;
  feedback[feedbackCursor] = value;
  feedbackCursor += 1;
  renderFeedbackTiles();
}

setupLengthSelect();
applyWordLengthUi();
renderFeedbackTiles();
renderHistory();
