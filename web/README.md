# Web Wordle Solver

Static browser version for GitHub Pages. It supports 3 to 10-letter games
with length-specific real-word dictionaries.

Deployment is handled by the repository GitHub Pages workflow.

## Local Run

Because the app loads word lists with `fetch()` and uses a Web Worker, open it through a local HTTP server:

```powershell
cd web
python -m http.server 8080
```

Then open <http://localhost:8080/>.

## Architecture

- `app.js`: UI state, keyboard handling, history board, feedback helpers.
- `solver-worker.js`: local compute backend running in a Web Worker.
- `data/`: committed word lists plus `first_guesses.json` used by the browser app.
