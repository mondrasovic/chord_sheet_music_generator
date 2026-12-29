# Piano Chord Recognition Exercise Generator

A minimal Python CLI proof of concept that generates printable sheet music containing randomized blocked and broken piano chords for recognition practice.

## Features

- Generates a single treble-clef staff with root-position chords derived via `music21.harmony.ChordSymbol` and shifted by whole octaves so the root starts in octave 4 for legibility.
- Never prints chord symbols or labels on the sheet music.
- Supports configurable measures, time signatures (denominators `2`, `4`, `8`), chord selections, note-type probability distributions, and chord style (`blocked`, `broken`, or `both`).
- Guarantees exact measure filling using integer half-quarter-length (eighth-note) units and dynamic-programming reachability checks.
- Supports reproducible exercises via `--seed` using a local `random.Random` instance.
- Exports an intermediate MusicXML file next to the target PDF and converts it using an external MuseScore executable.

## Prerequisites

- Python 3.12 (target version configured in `pyproject.toml`)
- [MuseScore](https://musescore.org/) installed separately as an external application
  - Its executable (`mscore` by default) must be available on `PATH`, or passed explicitly via `--musescore`.

## Setup

Create and activate a virtual environment, then install the Python dependencies:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

On macOS/Linux:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Install and run pre-commit hooks (requires `git`):

```bash
pre-commit install
pre-commit run --all-files
```

## Usage

Generate an exercise PDF:

```bash
python main.py \
    --output output/exercise.pdf \
    --seed 42 \
    --measures 12 \
    --time-signature 4/4 \
    --chords Cmaj Cmin F Gmaj \
    --note-probabilities whole=0.1,half=0.2,quarter=0.4,eighth=0.3 \
    --chord-style both \
    --blocked-probability 0.6 \
    --musescore mscore
```

On Windows with MuseScore 4 installed in the default location, you can pass the full executable path:

```powershell
python main.py --output output/exercise.pdf --seed 42 --chords Cmaj Cmin F Gmaj --musescore "C:\Program Files\MuseScore 4\bin\MuseScore4.exe"
```

View all options and defaults:

```bash
python main.py --help
```

### Defaults

| Option | Default |
|---|---|
| `--output`, `-o` | `output/exercise.pdf` |
| `--seed` | Random seed generated via `random.SystemRandom` and printed |
| `--measures`, `-n` | `8` |
| `--time-signature`, `-t` | `4/4` |
| `--chords`, `-c` | *(required)* |
| `--note-probabilities` | `whole=0.1,half=0.2,quarter=0.4,eighth=0.3` |
| `--chord-style` | `both` |
| `--blocked-probability` | `0.5` |
| `--musescore` | `mscore` |

### Reproducing an exercise

If `--seed` is omitted, the CLI prints:

```text
Generated seed: <number>
```

Re-running the same command with `--seed <number>` reproduces the exact musical content. PDF engraving may still vary across different versions of `music21` or MuseScore.

## Behavior Notes

### Note probabilities and measure filling

Every measure is filled exactly using integer half-quarter-length units (`whole=8`, `half=4`, `quarter=2`, `eighth=1`). At each step, candidate durations are filtered to those that fit in the remaining measure length and leave a reachable remainder. Therefore, effective selection probabilities are conditional on the remaining space, and observed frequencies may differ from the configured unconditional probabilities.

### Blocked and broken chords

- **Blocked chord**: Consumes one rhythmic slot and places all chord tones simultaneously as a `music21.chord.Chord`.
- **Broken chord**: Consumes one rhythmic slot per chord tone (ascending pitch order), placing one `music21.note.Note` in each slot. The number of required slots is derived from the actual chord tones, so chords with more than three tones are handled automatically.
- **Boundary fallback**: A broken chord must finish inside the current measure. If fewer slots remain than chord tones, a blocked chord is emitted for each remaining slot rather than creating an incomplete arpeggio. Even in `--chord-style broken` mode, trailing blocked chords can therefore appear at measure boundaries.
- **Mixed mode (`both`)**: `--blocked-probability` is applied once per chord group, not per note.

### Adding a new chord

Add an entry to `CHORD_DEFINITIONS` in `src/config.py`, mapping a user-facing name to a `music21.harmony.ChordSymbol` string:

```python
CHORD_DEFINITIONS: dict[str, str] = {
    ...
    'Cmaj7': 'Cmaj7',
}
```

No changes to the core generator logic are required.

## Verification

Run the automated checks from the project root:

```bash
pytest
black --check .
isort --check-only .
mypy --config-file=pyproject.toml .
python main.py --help
```

Unit tests mock external MuseScore invocation and do not require MuseScore to be installed.

## Limitations (Proof of Concept)

- Single treble-clef staff only (no grand staff or bass clef).
- Root-position chords only (no inversions or custom voicings).
- No rests, ties, dotted notes, or tuplets.
- No audio playback, MIDI export, or GUI.
