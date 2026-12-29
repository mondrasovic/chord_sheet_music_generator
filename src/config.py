"""Configuration constants, exceptions, and validation helpers."""

from __future__ import annotations

import math
import pathlib
from collections.abc import Mapping, Sequence

from src import models

SUPPORTED_TIME_SIGNATURE_DENOMINATORS: tuple[int, ...] = (2, 4, 8)

# Durations expressed in integer half-quarter-length (eighth-note) units
# so measure filling avoids floating-point rounding errors.
NOTE_DURATION_UNITS: dict[str, int] = {
    'whole': 8,
    'half': 4,
    'quarter': 2,
    'eighth': 1,
}

DEFAULT_NOTE_PROBABILITIES: dict[str, float] = {
    'whole': 0.1,
    'half': 0.2,
    'quarter': 0.4,
    'eighth': 0.3,
}

PROBABILITY_TOLERANCE: float = 1e-6

SUPPORTED_CHORD_STYLES: tuple[str, ...] = ('blocked', 'broken', 'both')
DEFAULT_CHORD_STYLE: str = 'both'
DEFAULT_BLOCKED_PROBABILITY: float = 0.5
SUPPORTED_CLEFS: tuple[str, ...] = ('treble', 'bass', 'both')
DEFAULT_CLEF: str = 'treble'
DEFAULT_INVERSIONS: bool = False
MIN_OCTAVE_SHIFT: int = -1
MAX_OCTAVE_SHIFT: int = 1
DEFAULT_OCTAVE_SHIFT: int = 0
OCTAVE_SHIFT_CHOICES: tuple[int, ...] = (-1, 0, 1)
SUPPORTED_OCTAVE_SHIFT_MODES: tuple[str, ...] = ('fixed', 'random')
DEFAULT_OCTAVE_SHIFT_MODE: str = 'fixed'
DEFAULT_SHOW_ANSWERS: bool = False
ANSWER_FONT_SIZE: float = 7.5
DEFAULT_SCORE_TITLE: str = 'Piano Chord Exercise'
DEFAULT_SCORE_COMPOSER: str = ''
LIGHT_BARLINE_WIDTH_TENTHS: float = 2.5
DEFAULT_MEASURES: int = 8
DEFAULT_TIME_SIGNATURE: str = '4/4'
DEFAULT_OUTPUT_PATH: pathlib.Path = pathlib.Path('output/exercise.pdf')
DEFAULT_MUSESCORE_EXECUTABLE: str = 'mscore'

# Mapping from user-facing chord names to music21.harmony.ChordSymbol strings.
# Additional chords (including extended chords with more than three tones)
# can be added here without changing the generator logic.
CHORD_DEFINITIONS: dict[str, str] = {
    'Cmaj': 'C',
    'Cmin': 'Cm',
    'C#maj': 'C#',
    'C#min': 'C#m',
    'Dmaj': 'D',
    'Dmin': 'Dm',
    'Emaj': 'E',
    'Emin': 'Em',
    'F': 'F',
    'Fmaj': 'F',
    'Fmin': 'Fm',
    'Gmaj': 'G',
    'Gmin': 'Gm',
    'Amaj': 'A',
    'Amin': 'Am',
    'Bmaj': 'B',
    'Bmin': 'Bm',
}


class ConfigurationError(ValueError):
    """Raised when exercise generation settings are invalid."""


def parse_time_signature(value: str) -> models.TimeSignatureSpec:
    """Parse a time signature string such as ``'4/4'`` into a specification.

    Parameters
    ----------
    value
        Time signature formatted as ``NUMERATOR/DENOMINATOR``.

    Returns
    -------
    Validated time signature specification.
    """
    parts = value.strip().split('/')
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        raise ConfigurationError(
            f"Invalid time signature {value!r}. Expected format NUMERATOR/DENOMINATOR, "
            "for example '4/4'."
        )
    try:
        numerator = int(parts[0].strip())
        denominator = int(parts[1].strip())
    except ValueError as exc:
        raise ConfigurationError(
            f"Invalid time signature {value!r}. Numerator and denominator must be integers."
        ) from exc
    return validate_time_signature(models.TimeSignatureSpec(numerator, denominator))


def validate_time_signature(
    time_signature: models.TimeSignatureSpec,
) -> models.TimeSignatureSpec:
    """Validate that a time signature has a positive numerator and supported denominator.

    Parameters
    ----------
    time_signature
        Time signature specification to validate.

    Returns
    -------
    The validated time signature specification.
    """
    if isinstance(time_signature.numerator, bool) or time_signature.numerator <= 0:
        raise ConfigurationError(
            f"Time signature numerator must be a positive integer, got {time_signature.numerator}."
        )
    if (
        isinstance(time_signature.denominator, bool)
        or time_signature.denominator not in SUPPORTED_TIME_SIGNATURE_DENOMINATORS
    ):
        supported = ', '.join(str(d) for d in SUPPORTED_TIME_SIGNATURE_DENOMINATORS)
        raise ConfigurationError(
            f"Unsupported time signature denominator {time_signature.denominator}. "
            f"Supported denominators are: {supported}."
        )
    return time_signature


def validate_measures(measures: int) -> int:
    """Validate that the requested number of measures is positive.

    Parameters
    ----------
    measures
        Number of measures requested by the user.

    Returns
    -------
    The validated measure count.
    """
    if isinstance(measures, bool) or measures <= 0:
        raise ConfigurationError(f"Number of measures must be a positive integer, got {measures}.")
    return measures


def parse_note_probabilities(value: str) -> dict[str, float]:
    """Parse a comma-separated string of ``NOTE=PROBABILITY`` entries.

    Parameters
    ----------
    value
        String such as ``'whole=0.1,half=0.2,quarter=0.4,eighth=0.3'``.

    Returns
    -------
    Validated mapping of note type names to probabilities.
    """
    stripped = value.strip()
    if not stripped:
        raise ConfigurationError("Note probabilities cannot be empty.")

    probabilities: dict[str, float] = {}
    for raw_entry in stripped.split(','):
        entry = raw_entry.strip()
        if not entry or '=' not in entry:
            raise ConfigurationError(
                f"Invalid note probability entry {raw_entry!r}. Expected format NOTE=PROBABILITY."
            )
        name_part, prob_part = entry.split('=', maxsplit=1)
        note_type = name_part.strip()
        if not note_type:
            raise ConfigurationError(
                f"Invalid note probability entry {raw_entry!r}. Note type name is empty."
            )
        if note_type in probabilities:
            raise ConfigurationError(f"Duplicate note type in probabilities: {note_type!r}.")
        if note_type not in NOTE_DURATION_UNITS:
            supported = ', '.join(NOTE_DURATION_UNITS)
            raise ConfigurationError(
                f"Unsupported note type {note_type!r}. Supported note types are: {supported}."
            )
        try:
            probability = float(prob_part.strip())
        except ValueError as exc:
            raise ConfigurationError(
                f"Invalid probability value {prob_part.strip()!r} for note type {note_type!r}."
            ) from exc
        probabilities[note_type] = probability

    return validate_note_probabilities(probabilities)


def validate_note_probabilities(probabilities: Mapping[str, float]) -> dict[str, float]:
    """Validate a note-type probability distribution.

    Parameters
    ----------
    probabilities
        Mapping of note type names to selection probabilities.

    Returns
    -------
    Validated copy of the probability mapping.
    """
    if not probabilities:
        raise ConfigurationError("At least one note type must be supplied.")

    supported = ', '.join(NOTE_DURATION_UNITS)
    validated: dict[str, float] = {}
    for note_type, probability in probabilities.items():
        if note_type not in NOTE_DURATION_UNITS:
            raise ConfigurationError(
                f"Unsupported note type {note_type!r}. Supported note types are: {supported}."
            )
        if isinstance(probability, bool) or not math.isfinite(probability):
            raise ConfigurationError(
                f"Probability for note type {note_type!r} must be a finite number, "
                f"got {probability!r}."
            )
        if probability < 0.0:
            raise ConfigurationError(
                f"Probability for note type {note_type!r} must be non-negative, got {probability}."
            )
        validated[note_type] = float(probability)

    total = sum(validated.values())
    if not any(probability > 0.0 for probability in validated.values()):
        raise ConfigurationError("At least one note probability must be greater than zero.")
    if not math.isclose(total, 1.0, abs_tol=PROBABILITY_TOLERANCE):
        raise ConfigurationError(
            f"Note probabilities must sum to 1.0 (tolerance {PROBABILITY_TOLERANCE}), "
            f"got {total:.6f}."
        )
    return validated


def validate_chords(chords: Sequence[str]) -> tuple[str, ...]:
    """Validate that at least one supported chord name is selected.

    Parameters
    ----------
    chords
        Sequence of user-facing chord names.

    Returns
    -------
    Tuple of validated chord names.
    """
    if not chords:
        raise ConfigurationError("At least one chord must be selected.")

    unknown = [chord for chord in chords if chord not in CHORD_DEFINITIONS]
    if unknown:
        supported = ', '.join(CHORD_DEFINITIONS)
        unknown_list = ', '.join(unknown)
        raise ConfigurationError(
            f"Unsupported chord(s): {unknown_list}. Available chords are: {supported}."
        )
    return tuple(chords)


def validate_chord_style(chord_style: str) -> str:
    """Validate the requested chord generation style.

    Parameters
    ----------
    chord_style
        Style identifier (``'blocked'``, ``'broken'``, or ``'both'``).

    Returns
    -------
    The validated chord style.
    """
    if chord_style not in SUPPORTED_CHORD_STYLES:
        supported = ', '.join(SUPPORTED_CHORD_STYLES)
        raise ConfigurationError(
            f"Unsupported chord style {chord_style!r}. Supported styles are: {supported}."
        )
    return chord_style


def validate_blocked_probability(blocked_probability: float) -> float:
    """Validate that the blocked-chord probability lies in ``[0.0, 1.0]``.

    Parameters
    ----------
    blocked_probability
        Probability of selecting a blocked chord when style is ``'both'``.

    Returns
    -------
    The validated probability as a float.
    """
    if isinstance(blocked_probability, bool) or not math.isfinite(blocked_probability):
        raise ConfigurationError(
            f"Blocked probability must be a finite number, got {blocked_probability!r}."
        )
    if not (0.0 <= blocked_probability <= 1.0):
        raise ConfigurationError(
            f"Blocked probability must be between 0.0 and 1.0 inclusive, "
            f"got {blocked_probability}."
        )
    return float(blocked_probability)


def validate_clef(clef: str) -> str:
    """Validate the requested clef selection.

    Parameters
    ----------
    clef
        Clef identifier (``'treble'``, ``'bass'``, or ``'both'``).

    Returns
    -------
    The validated clef identifier.
    """
    if clef not in SUPPORTED_CLEFS:
        supported = ', '.join(SUPPORTED_CLEFS)
        raise ConfigurationError(f"Unsupported clef {clef!r}. Supported clefs are: {supported}.")
    return clef


def validate_inversions(inversions: bool) -> bool:
    """Validate that the chord inversions flag is a boolean.

    Parameters
    ----------
    inversions
        Whether to randomly invert generated chords.

    Returns
    -------
    The validated boolean flag.
    """
    if not isinstance(inversions, bool):
        raise ConfigurationError(f"Inversions flag must be a boolean, got {inversions!r}.")
    return inversions


def validate_octave_shift(octave_shift: int) -> int:
    """Validate that the octave shift is an integer within ``[-1, 1]``.

    Parameters
    ----------
    octave_shift
        Fixed whole-octave shift represented via ``8va``/``8vb`` markings.

    Returns
    -------
    The validated octave shift integer.
    """
    if isinstance(octave_shift, bool) or not isinstance(octave_shift, int):
        raise ConfigurationError(f"Octave shift must be an integer, got {octave_shift!r}.")
    if not (MIN_OCTAVE_SHIFT <= octave_shift <= MAX_OCTAVE_SHIFT):
        raise ConfigurationError(
            f"Octave shift must be between {MIN_OCTAVE_SHIFT} and {MAX_OCTAVE_SHIFT} inclusive, "
            f"got {octave_shift}."
        )
    return octave_shift


def validate_octave_shift_mode(octave_shift_mode: str) -> str:
    """Validate the requested octave-shift mode.

    Parameters
    ----------
    octave_shift_mode
        Mode identifier (``'fixed'`` or ``'random'``).

    Returns
    -------
    The validated octave-shift mode.
    """
    if octave_shift_mode not in SUPPORTED_OCTAVE_SHIFT_MODES:
        supported = ', '.join(SUPPORTED_OCTAVE_SHIFT_MODES)
        raise ConfigurationError(
            f"Unsupported octave shift mode {octave_shift_mode!r}. "
            f"Supported modes are: {supported}."
        )
    return octave_shift_mode


def validate_show_answers(show_answers: bool) -> bool:
    """Validate that the show-answers flag is a boolean.

    Parameters
    ----------
    show_answers
        Whether to print chord-name annotations above each measure.

    Returns
    -------
    The validated boolean flag.
    """
    if not isinstance(show_answers, bool):
        raise ConfigurationError(f"Show answers flag must be a boolean, got {show_answers!r}.")
    return show_answers


def decompose_rest_durations(remaining_units: int) -> list[int]:
    """Decompose remaining duration units into standard rest durations.

    Uses a greedy largest-first strategy over :data:`NOTE_DURATION_UNITS`.

    Parameters
    ----------
    remaining_units
        Leftover measure duration in integer half-quarter-length units.

    Returns
    -------
    List of rest durations in descending order summing to ``remaining_units``.
    """
    if remaining_units < 0:
        raise ConfigurationError(
            f"Remaining duration units must be non-negative, got {remaining_units}."
        )
    rest_units: list[int] = []
    remaining = remaining_units
    for duration in sorted(NOTE_DURATION_UNITS.values(), reverse=True):
        while remaining >= duration:
            rest_units.append(duration)
            remaining -= duration
    return rest_units


def compute_reachable_durations(
    target_units: int,
    available_durations: Sequence[int],
) -> list[bool]:
    """Compute which duration sums can be formed from the available note values.

    Parameters
    ----------
    target_units
        Target duration in integer half-quarter-length units.
    available_durations
        Positive integer note durations available to fill the target.

    Returns
    -------
    Boolean table where index ``u`` is ``True`` if duration ``u`` is reachable.
    """
    if target_units < 0:
        raise ConfigurationError(f"Target duration units must be non-negative, got {target_units}.")

    valid_durations = sorted({duration for duration in available_durations if 0 < duration})
    reachable = [False] * (target_units + 1)
    reachable[0] = True
    for units in range(1, target_units + 1):
        for duration in valid_durations:
            if duration > units:
                break
            if reachable[units - duration]:
                reachable[units] = True
                break
    return reachable


def validate_fillable_measure(
    time_signature: models.TimeSignatureSpec,
    note_probabilities: Mapping[str, float],
) -> None:
    """Ensure at least one positive-probability note fits inside a measure.

    Partial remainders that cannot be filled exactly by active note types are
    padded with filler rests during measure generation.

    Parameters
    ----------
    time_signature
        Target time signature specification.
    note_probabilities
        Validated note probability mapping.
    """
    target_units = time_signature.duration_units
    active_durations = [
        NOTE_DURATION_UNITS[note_type]
        for note_type, probability in note_probabilities.items()
        if probability > 0.0
    ]
    if not active_durations or min(active_durations) > target_units:
        active_names = ', '.join(
            note_type for note_type, probability in note_probabilities.items() if probability > 0.0
        )
        raise ConfigurationError(
            f"No selected note type ({active_names}) fits in a "
            f"{time_signature} measure ({time_signature.quarter_length} quarter lengths)."
        )


def validate_config(generation_config: models.GenerationConfig) -> models.GenerationConfig:
    """Validate all fields and cross-field constraints of a generation configuration.

    Parameters
    ----------
    generation_config
        Configuration instance to validate.

    Returns
    -------
    Validated immutable configuration instance.
    """
    measures = validate_measures(generation_config.measures)
    time_signature = validate_time_signature(generation_config.time_signature)
    note_probabilities = validate_note_probabilities(generation_config.note_probabilities)
    chords = validate_chords(generation_config.chords)
    chord_style = validate_chord_style(generation_config.chord_style)
    blocked_probability = validate_blocked_probability(generation_config.blocked_probability)
    clef = validate_clef(generation_config.clef)
    inversions = validate_inversions(generation_config.inversions)
    octave_shift = validate_octave_shift(generation_config.octave_shift)
    octave_shift_mode = validate_octave_shift_mode(generation_config.octave_shift_mode)
    show_answers = validate_show_answers(generation_config.show_answers)
    if octave_shift_mode == 'random' and octave_shift != 0:
        raise ConfigurationError(
            "Do not specify a non-zero --octave-shift when --octave-shift-mode is 'random'; "
            "random mode samples uniformly from -1, 0, and 1."
        )
    validate_fillable_measure(time_signature, note_probabilities)

    return models.GenerationConfig(
        seed=generation_config.seed,
        measures=measures,
        time_signature=time_signature,
        note_probabilities=note_probabilities,
        chords=chords,
        chord_style=chord_style,
        blocked_probability=blocked_probability,
        clef=clef,
        inversions=inversions,
        octave_shift=octave_shift,
        octave_shift_mode=octave_shift_mode,
        show_answers=show_answers,
    )
