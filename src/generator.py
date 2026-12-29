"""Score generation logic for random piano chord recognition exercises."""

from __future__ import annotations

import copy
import random
from collections.abc import Mapping, Sequence

import music21

from src import config, models

# Target octave for the lowest chord tone so root-position chords sit
# legibly on the treble-clef staff (music21.harmony.ChordSymbol defaults
# to octave 2/3 bass voicings).
DEFAULT_TREBLE_ROOT_OCTAVE: int = 4


def resolve_chord_pitches(
    chord_name: str,
    chord_definitions: Mapping[str, str] | None = None,
) -> tuple[music21.pitch.Pitch, ...]:
    """Derive ascending chord-tone pitches for a configured chord name.

    Parameters
    ----------
    chord_name
        User-facing chord name defined in ``chord_definitions``.
    chord_definitions
        Optional override mapping chord names to ``music21`` chord symbols.
        Defaults to :data:`src.config.CHORD_DEFINITIONS`.

    Returns
    -------
    Tuple of chord pitches ordered from lowest to highest.
    """
    definitions = config.CHORD_DEFINITIONS if chord_definitions is None else chord_definitions
    if chord_name not in definitions:
        supported = ', '.join(definitions)
        raise config.ConfigurationError(
            f"Unsupported chord {chord_name!r}. Available chords are: {supported}."
        )

    symbol_text = definitions[chord_name]
    try:
        chord_symbol = music21.harmony.ChordSymbol(symbol_text)
        pitches = tuple(sorted(chord_symbol.pitches, key=lambda pitch: pitch.ps))
    except (music21.exceptions21.Music21Exception, ValueError) as exc:
        raise config.ConfigurationError(
            f"Invalid chord definition for {chord_name!r} ({symbol_text!r}): {exc}"
        ) from exc

    if not pitches:
        raise config.ConfigurationError(
            f"Chord definition for {chord_name!r} ({symbol_text!r}) produced no pitches."
        )

    octave_shift = DEFAULT_TREBLE_ROOT_OCTAVE - (pitches[0].octave or DEFAULT_TREBLE_ROOT_OCTAVE)
    normalized: list[music21.pitch.Pitch] = []
    for pitch in pitches:
        shifted = copy.deepcopy(pitch)
        if shifted.octave is not None:
            shifted.octave += octave_shift
        normalized.append(shifted)
    return tuple(normalized)


def generate_measure_slots(
    time_signature: models.TimeSignatureSpec,
    note_probabilities: Mapping[str, float],
    rng: random.Random,
) -> list[int]:
    """Generate rhythmic slot durations that exactly fill one measure.

    Selection probabilities at each step are conditional on the note durations
    that fit within the remaining measure length and leave a reachable remainder.
    Consequently, observed note frequencies may differ from the configured
    unconditional probabilities.

    Parameters
    ----------
    time_signature
        Target time signature for the measure.
    note_probabilities
        Validated note-type probability mapping.
    rng
        Local random number generator instance.

    Returns
    -------
    List of slot durations in integer half-quarter-length units.
    """
    target_units = time_signature.duration_units
    active_entries = [
        (note_type, config.NOTE_DURATION_UNITS[note_type], probability)
        for note_type, probability in note_probabilities.items()
        if probability > 0.0
    ]
    reachable = config.compute_reachable_durations(
        target_units,
        [duration for _, duration, _ in active_entries],
    )
    if not reachable[target_units]:
        active_names = ', '.join(note_type for note_type, _, _ in active_entries)
        raise config.ConfigurationError(
            f"Selected note types ({active_names}) cannot exactly fill a "
            f"{time_signature} measure ({time_signature.quarter_length} quarter lengths)."
        )

    slots: list[int] = []
    remaining = target_units
    while remaining > 0:
        candidates = [
            (duration, probability)
            for _, duration, probability in active_entries
            if duration <= remaining and reachable[remaining - duration]
        ]
        durations = [duration for duration, _ in candidates]
        weights = [probability for _, probability in candidates]
        selected_duration = rng.choices(durations, weights=weights, k=1)[0]
        slots.append(selected_duration)
        remaining -= selected_duration

    return slots


def _select_group_style(
    chord_style: str,
    blocked_probability: float,
    rng: random.Random,
) -> str:
    """Choose whether the next chord group is blocked or broken."""
    if chord_style != 'both':
        return chord_style
    if rng.random() < blocked_probability:
        return 'blocked'
    return 'broken'


def _create_blocked_chord(
    pitches: Sequence[music21.pitch.Pitch],
    duration_units: int,
) -> music21.chord.Chord:
    """Create a simultaneous chord event occupying one rhythmic slot."""
    return music21.chord.Chord(
        [pitch.nameWithOctave for pitch in pitches],
        quarterLength=duration_units / 2,
    )


def _create_broken_chord_notes(
    pitches: Sequence[music21.pitch.Pitch],
    slot_durations: Sequence[int],
) -> list[music21.note.Note]:
    """Create sequential chord-tone notes, one pitch per rhythmic slot."""
    return [
        music21.note.Note(
            pitch.nameWithOctave,
            quarterLength=duration_units / 2,
        )
        for pitch, duration_units in zip(pitches, slot_durations, strict=True)
    ]


def populate_measure(
    measure: music21.stream.Measure,
    slot_durations: Sequence[int],
    chord_pitches: Mapping[str, tuple[music21.pitch.Pitch, ...]],
    chord_names: Sequence[str],
    chord_style: str,
    blocked_probability: float,
    rng: random.Random,
) -> None:
    """Fill a measure with blocked and/or broken chord events.

    Each blocked chord consumes one slot. Each broken chord consumes one slot
    per chord tone in ascending order. If fewer slots remain than chord tones,
    a blocked chord is placed in the current slot instead of emitting an
    incomplete arpeggio. In ``'broken'`` mode, this boundary fallback can
    therefore produce trailing blocked chords.

    Parameters
    ----------
    measure
        Target ``music21`` measure to populate.
    slot_durations
        Rhythmic slot durations in integer half-quarter-length units.
    chord_pitches
        Mapping from selected chord names to their ascending chord pitches.
    chord_names
        Ordered sequence of chord names to sample uniformly from.
    chord_style
        Generation mode: ``'blocked'``, ``'broken'``, or ``'both'``.
    blocked_probability
        Probability of selecting a blocked chord when ``chord_style`` is ``'both'``.
    rng
        Local random number generator instance.
    """
    index = 0
    total_slots = len(slot_durations)
    while index < total_slots:
        chord_name = rng.choice(chord_names)
        pitches = chord_pitches[chord_name]
        group_style = _select_group_style(chord_style, blocked_probability, rng)
        remaining_slots = total_slots - index

        if group_style == 'broken' and remaining_slots >= len(pitches):
            group_durations = slot_durations[index : index + len(pitches)]
            for note_event in _create_broken_chord_notes(pitches, group_durations):
                measure.append(note_event)
            index += len(pitches)
        else:
            measure.append(_create_blocked_chord(pitches, slot_durations[index]))
            index += 1


def generate_score(
    generation_config: models.GenerationConfig,
    chord_definitions: Mapping[str, str] | None = None,
) -> music21.stream.Score:
    """Generate a randomized single-staff piano chord recognition score.

    The score contains a single treble-clef part with no chord labels or
    symbols that would reveal the identity of the generated chords.

    Parameters
    ----------
    generation_config
        Generation configuration specifying seed, meter, chords, and rhythm rules.
    chord_definitions
        Optional override mapping chord names to ``music21`` chord symbols.
        Defaults to :data:`src.config.CHORD_DEFINITIONS`.

    Returns
    -------
    Generated ``music21`` score populated with exactly filled measures.
    """
    validated_config = config.validate_config(generation_config)
    rng = random.Random(validated_config.seed)

    chord_pitches = {
        chord_name: resolve_chord_pitches(chord_name, chord_definitions=chord_definitions)
        for chord_name in dict.fromkeys(validated_config.chords)
    }

    score = music21.stream.Score()
    part = music21.stream.Part()
    time_signature = validated_config.time_signature

    for measure_number in range(1, validated_config.measures + 1):
        measure = music21.stream.Measure(number=measure_number)
        if measure_number == 1:
            measure.append(music21.clef.TrebleClef())
            measure.append(music21.meter.TimeSignature(str(time_signature)))

        slot_durations = generate_measure_slots(
            time_signature=time_signature,
            note_probabilities=validated_config.note_probabilities,
            rng=rng,
        )
        populate_measure(
            measure=measure,
            slot_durations=slot_durations,
            chord_pitches=chord_pitches,
            chord_names=validated_config.chords,
            chord_style=validated_config.chord_style,
            blocked_probability=validated_config.blocked_probability,
            rng=rng,
        )
        part.append(measure)

    score.append(part)
    return score
