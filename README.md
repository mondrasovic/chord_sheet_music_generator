# Piano Chord Recognition Exercise Generator

A minimal Python CLI proof of concept that generates printable sheet music containing randomized blocked and broken piano chords for recognition practice.

## Features

- Generates treble-clef, bass-clef, or braced grand-staff (`both`) sheet music with chords derived via `music21.harmony.ChordSymbol` (default root octave `4` in treble clef, `3` in bass clef).
- Optionally applies random close-position chord inversions (`--inversions`, off by default) and fixed or random `8va`/`8vb` octave shifts (`--octave-shift` in `-1..1`, `--octave-shift-mode fixed|random`).
- Hides chord labels by default; optionally prints plain chord-name annotations above each measure via `--show-answers` so students can verify exercises generated with the same `--seed`.
- Supports configurable measures, time signatures (denominators `2`, `4`, `8`), chord selections, note-type probability distributions, and chord style (`blocked`, `broken`, or `both`).
- Guarantees exact measure filling using integer half-quarter-length (eighth-note) units, dynamic-programming reachability checks, and greedy standard filler rests when active note durations cannot fill a remaining gap.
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
    --clef both \
    --inversions \
    --octave-shift -1 \
    --octave-shift-mode fixed \
    --show-answers \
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
| `--clef` | `treble` |
| `--inversions` | `False` (flag omitted) |
| `--octave-shift` | `0` |
| `--octave-shift-mode` | `fixed` |
| `--show-answers` | `False` (flag omitted) |
| `--musescore` | `mscore` |

### Reproducing an exercise

If `--seed` is omitted, the CLI prints:

```text
Generated seed: <number>
```

Re-running the same command with `--seed <number>` reproduces the exact musical content. PDF engraving may still vary across different versions of `music21` or MuseScore.

## Behavior Notes

### Note probabilities, measure filling, and filler rests

Every measure is filled exactly using integer half-quarter-length units (`whole=8`, `half=4`, `quarter=2`, `eighth=1`). At each step, candidate durations are filtered to those that fit in the remaining measure length and leave a reachable remainder. Therefore, effective selection probabilities are conditional on the remaining space, and observed frequencies may differ from the configured unconditional probabilities.

When active note durations cannot reach zero exactly (for example, `half=1.0` in `3/4` or `half=1.0` in `7/8`), any fitting active note duration may be chosen, and any leftover duration where no active note fits is padded greedily with the largest standard rests (`whole`, `half`, `quarter`, `eighth`). Fillable configurations never emit rests. Configurations where no active note fits inside an empty measure (for example, `whole=1.0` in `3/4`) are still rejected.

### Clefs, inversions, octave shift, and correct answers

- **Clef (`--clef`)**: `treble` (default root octave `4`), `bass` (default root octave `3`), or `both` (a braced piano grand staff). In `both` mode, treble and bass chords and rhythms are generated independently.
- **Inversions (`--inversions`)**: Off by default. When enabled, each chord group uniformly samples a close-position inversion from `0` (root position) up to `len(pitches) - 1`. Broken chords emit tones in the inverted ascending pitch order.
- **Octave shift (`--octave-shift`, `--octave-shift-mode`)**: Keeps written notes in the staff's natural register and applies whole-octave shifts using non-transposing `8va` (above) and `8vb` (below) ottava markings so chords stay readable and preserve root position when `--inversions` is off. In `fixed` mode (default), `--octave-shift` accepts `-1`, `0`, or `1`. In `random` mode, omit `--octave-shift` (must be `0`); shifts are sampled uniformly from `-1`, `0`, and `1` per chord group. Contiguous non-rest events sharing the same non-zero shift are merged into a single ottava line.
- **Correct answers (`--show-answers`)**: Off by default. When enabled, prints one compact text annotation above each measure containing chords (`TextExpression` at offset `0.0`, font size `ANSWER_FONT_SIZE`) using short chord-symbol values from `CHORD_DEFINITIONS` (`C`, `Cm`, `F`) joined by `, `. Generating with the same `--seed` once without `--show-answers` and once with it produces identical musical content.

### Code-level presentation settings

Document appearance can be adjusted directly via constants in `src/config.py`:

- `DEFAULT_SCORE_TITLE` (default `'Piano Chord Exercise'`) and `DEFAULT_SCORE_COMPOSER` (default `''`, suppressing the default `Music21` label).
- `ANSWER_FONT_SIZE` (default `7.5`).
- `LIGHT_BARLINE_WIDTH_TENTHS` (default `2.5`, emitted via `<appearance><line-width type="light barline">`).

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

- In `--clef both` mode, treble and bass chords are theoretically independent (no voice leading or harmonic progression constraints).
- No ties, dotted notes, or tuplets.
- No audio playback, MIDI export, or GUI.
