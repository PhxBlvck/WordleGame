# Desktop Wordle Solver

Python/Tkinter desktop version for 3 to 10-letter Wordle games.

## Run

From the repository root, with the project Conda environment located at `.conda`.

```powershell
conda activate ./.conda
cd desktop/python
python run_gui.py
```

## Test

```powershell
python -m pytest
```

## First Guess Cache

`data/first_guesses.json` stores precomputed first guesses and entropy metrics
for every supported word length. Regenerate it from the repository root with:

```powershell
node tools/precompute-first-guesses.mjs
```

## Package

```powershell
python -m PyInstaller --clean --noconfirm wordle7_solver.spec
```
