"""Score generation logic for random piano chord recognition exercises."""

from __future__ import annotations

import copy
import random
from collections.abc import Mapping, Sequence
from typing import Literal

import music21

from src import config, models

# Target octaves for the lowest chord tone so root-position chords sit
# legibly on treble and bass staves (music21.harmony.ChordSymbol defaults
# to octave 2/3 bass voicings).
DEFAULT_TREBLE_ROOT_OCTAVE: int = 4
DEFAULT_BASS_ROOT_OCTAVE: int = 3
CLEF_ROOT_OCTAVES: dict[str, int] = {
    'treble': DEFAULT_TREBLE_ROOT_OCTAVE,
    'bass': DEFAULT_BASS_ROOT_OCTAVE,
}
OTTAVA_BY_SHIFT: dict[int, tuple[str, Literal['above', 'below']]] = {
    1: ('8va', 'above'),
    -1: ('8vb', 'below'),
}

OttavaRun = tuple[int, list[music21.note.NotRest]]


def resolve_chord_pitches(
    chord_name: str,
    chord_definitions: Mapping[str, str] | None = None,
    *,
    root_octave: int = DEFAULT_TREBLE_ROOT_OCTAVE,
) -> tuple[music21.pitch.Pitch, ...]:
    """Derive ascending chord-tone pitches for a configured chord name.

    Parameters
    ----------
    chord_name
        User-facing chord name defined in ``chord_definitions``.
    chord_definitions
        Optional override mapping chord names to ``music21`` chord symbols.
        Defaults to :data:`src.config.CHORD_DEFINITIONS`.
    root_octave
        Target octave for the lowest written chord tone on the staff.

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

    total_octave_shift = root_octave - (pitches[0].octave or root_octave)
    normalized: list[music21.pitch.Pitch] = []
    for pitch in pitches:
        shifted = copy.deepcopy(pitch)
        if shifted.octave is not None:
            shifted.octave += total_octave_shift
        normalized.append(shifted)
    return tuple(normalized)


def invert_pitches(
    pitches: Sequence[music21.pitch.Pitch],
    inversion: int,
) -> tuple[music21.pitch.Pitch, ...]:
    """Return a close-position inversion of ascending chord pitches.

    Parameters
    ----------
    pitches
        Sequence of chord pitches ordered from lowest to highest.
    inversion
        Inversion index in ``[0, len(pitches) - 1]`` (``0`` is root position).

    Returns
    -------
    New tuple of deep-copied inverted pitches ordered from lowest to highest.
    """
    if not pitches:
        raise ValueError("Cannot invert an empty pitch sequence.")
    if isinstance(inversion, bool) or not (0 <= inversion < len(pitches)):
        raise ValueError(
            f"Inversion index must be between 0 and {len(pitches) - 1} inclusive, got {inversion}."
        )

    result = [copy.deepcopy(pitch) for pitch in pitches]
    for _ in range(inversion):
        lowest = result.pop(0)
        if lowest.octave is not None:
            lowest.octave += 1
        result.append(lowest)
        result.sort(key=lambda pitch: pitch.ps)
    return tuple(result)


def generate_measure_slots(
    time_signature: models.TimeSignatureSpec,
    note_probabilities: Mapping[str, float],
    rng: random.Random,
) -> list[models.MeasureSlot]:
    """Generate rhythmic slots that exactly fill one measure.

    Selection probabilities at each step are conditional on the note durations
    that fit within the remaining measure length and leave a reachable remainder.
    When no reachable remainder exists, any fitting active note duration may be
    chosen, and any leftover duration where no active note fits is decomposed
    greedily into standard filler rests.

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
    List of :class:`src.models.MeasureSlot` entries summing to the measure duration.
    """
    target_units = time_signature.duration_units
    active_entries = [
        (note_type, config.NOTE_DURATION_UNITS[note_type], probability)
        for note_type, probability in note_probabilities.items()
        if probability > 0.0
    ]
    if not active_entries or min(duration for _, duration, _ in active_entries) > target_units:
        active_names = ', '.join(note_type for note_type, _, _ in active_entries)
        raise config.ConfigurationError(
            f"No selected note type ({active_names}) fits in a "
            f"{time_signature} measure ({time_signature.quarter_length} quarter lengths)."
        )

    reachable = config.compute_reachable_durations(
        target_units,
        [duration for _, duration, _ in active_entries],
    )

    slots: list[models.MeasureSlot] = []
    remaining = target_units
    while remaining > 0:
        reachable_candidates = [
            (duration, probability)
            for _, duration, probability in active_entries
            if duration <= remaining and reachable[remaining - duration]
        ]
        if reachable_candidates:
            candidates = reachable_candidates
        else:
            candidates = [
                (duration, probability)
                for _, duration, probability in active_entries
                if duration <= remaining
            ]

        if not candidates:
            for rest_duration in config.decompose_rest_durations(remaining):
                slots.append(models.MeasureSlot(duration_units=rest_duration, is_rest=True))
            break

        durations = [duration for duration, _ in candidates]
        weights = [probability for _, probability in candidates]
        selected_duration = rng.choices(durations, weights=weights, k=1)[0]
        slots.append(models.MeasureSlot(duration_units=selected_duration, is_rest=False))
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


def _attach_ottava_spanners(
    part: music21.stream.Part,
    shifted_runs: Sequence[OttavaRun],
) -> None:
    """Attach non-transposing ``8va``/``8vb`` ottava spanners for shifted runs."""
    for shift, elements in shifted_runs:
        if shift == 0 or not elements:
            continue
        ottava_type, placement = OTTAVA_BY_SHIFT[shift]
        ottava = music21.spanner.Ottava(
            *elements,
            type=ottava_type,
            transposing=False,
            placement=placement,
        )
        part.insert(0, ottava)


def _annotate_measure_answers(
    measure: music21.stream.Measure,
    chord_labels: Sequence[str],
) -> None:
    """Insert a compact chord-symbol annotation above the start of a measure."""
    if not chord_labels:
        return
    expression = music21.expressions.TextExpression(', '.join(chord_labels))
    expression.placement = 'above'
    if isinstance(expression.style, music21.style.TextStyle):
        expression.style.fontSize = config.ANSWER_FONT_SIZE
    measure.insert(0.0, expression)


def _apply_score_presentation(score: music21.stream.Score) -> None:
    """Configure document metadata and barline engraving defaults."""
    score.metadata = music21.metadata.Metadata(
        title=config.DEFAULT_SCORE_TITLE,
        composer=config.DEFAULT_SCORE_COMPOSER,
    )
    if isinstance(score.style, music21.style.StreamStyle):
        score.style.lineWidths = [('light barline', config.LIGHT_BARLINE_WIDTH_TENTHS)]


def populate_measure(
    measure: music21.stream.Measure,
    slots: Sequence[models.MeasureSlot],
    chord_pitches: Mapping[str, tuple[music21.pitch.Pitch, ...]],
    chord_names: Sequence[str],
    chord_style: str,
    blocked_probability: float,
    rng: random.Random,
    *,
    inversions: bool = False,
    octave_shift: int = 0,
    octave_shift_mode: str = config.DEFAULT_OCTAVE_SHIFT_MODE,
    show_answers: bool = False,
    chord_symbols: Mapping[str, str] | None = None,
) -> list[OttavaRun]:
    """Fill a measure with blocked/broken chord events, filler rests, and optional labels.

    Each rest slot emits a :class:`music21.note.Rest`. Each blocked chord
    consumes one note slot. Each broken chord consumes one note slot per chord
    tone in ascending order without crossing into a rest slot. If fewer
    contiguous note slots remain than chord tones, a blocked chord is placed in
    the current slot instead of emitting an incomplete arpeggio. In ``'broken'``
    mode, this boundary fallback can therefore produce trailing blocked chords.

    Parameters
    ----------
    measure
        Target ``music21`` measure to populate.
    slots
        Rhythmic slot sequence including any filler rest slots.
    chord_pitches
        Mapping from selected chord names to their ascending base chord pitches.
    chord_names
        Ordered sequence of chord names to sample uniformly from.
    chord_style
        Generation mode: ``'blocked'``, ``'broken'``, or ``'both'``.
    blocked_probability
        Probability of selecting a blocked chord when ``chord_style`` is ``'both'``.
    rng
        Local random number generator instance.
    inversions
        When ``True``, randomly select a close-position inversion per chord group.
    octave_shift
        Fixed octave shift (``-1``, ``0``, or ``1``) used when
        ``octave_shift_mode`` is ``'fixed'``.
    octave_shift_mode
        Octave-shift regime: ``'fixed'`` or ``'random'``.
    show_answers
        When ``True``, insert a single ``TextExpression`` above the measure
        listing compact chord symbols in playback order without touching ``rng``.
    chord_symbols
        Optional mapping from user-facing chord names to compact display symbols.
        Defaults to :data:`src.config.CHORD_DEFINITIONS`.

    Returns
    -------
    Contiguous runs of ``(shift, elements)`` emitted in this measure for
    attaching ``8va``/``8vb`` spanners.
    """
    symbol_map = config.CHORD_DEFINITIONS if chord_symbols is None else chord_symbols
    shifted_runs: list[OttavaRun] = []
    chord_labels: list[str] = []
    active_run_open = False
    index = 0
    total_slots = len(slots)
    while index < total_slots:
        current_slot = slots[index]
        if current_slot.is_rest:
            measure.append(music21.note.Rest(quarterLength=current_slot.duration_units / 2))
            active_run_open = False
            index += 1
            continue

        available_note_slots = 0
        while (
            index + available_note_slots < total_slots
            and not slots[index + available_note_slots].is_rest
        ):
            available_note_slots += 1

        chord_name = rng.choice(chord_names)
        base_pitches = chord_pitches[chord_name]
        if inversions:
            inversion = rng.randrange(len(base_pitches))
            pitches = invert_pitches(base_pitches, inversion)
        else:
            pitches = base_pitches

        group_style = _select_group_style(chord_style, blocked_probability, rng)
        group_shift = (
            rng.choice(config.OCTAVE_SHIFT_CHOICES)
            if octave_shift_mode == 'random'
            else octave_shift
        )

        emitted_events: list[music21.note.NotRest]
        if group_style == 'broken' and available_note_slots >= len(pitches):
            group_durations = [slot.duration_units for slot in slots[index : index + len(pitches)]]
            broken_notes = _create_broken_chord_notes(pitches, group_durations)
            for note_event in broken_notes:
                measure.append(note_event)
            emitted_events = list(broken_notes)
            index += len(pitches)
        else:
            blocked_chord = _create_blocked_chord(pitches, current_slot.duration_units)
            measure.append(blocked_chord)
            emitted_events = [blocked_chord]
            index += 1

        chord_labels.append(symbol_map.get(chord_name, chord_name))
        if active_run_open and shifted_runs[-1][0] == group_shift:
            shifted_runs[-1][1].extend(emitted_events)
        else:
            shifted_runs.append((group_shift, emitted_events))
            active_run_open = True

    if show_answers:
        _annotate_measure_answers(measure, chord_labels)

    return shifted_runs


def _build_staff_part(
    clef_name: str,
    generation_config: models.GenerationConfig,
    rng: random.Random,
    chord_definitions: Mapping[str, str] | None = None,
) -> music21.stream.Part:
    """Build a single-staff part for either the treble or bass clef."""
    root_octave = CLEF_ROOT_OCTAVES[clef_name]
    definitions = config.CHORD_DEFINITIONS if chord_definitions is None else chord_definitions
    chord_pitches = {
        chord_name: resolve_chord_pitches(
            chord_name,
            chord_definitions=definitions,
            root_octave=root_octave,
        )
        for chord_name in dict.fromkeys(generation_config.chords)
    }

    part = music21.stream.Part(id=clef_name)
    time_signature = generation_config.time_signature
    part_runs: list[OttavaRun] = []
    previous_measure_ended_with_rest = True

    for measure_number in range(1, generation_config.measures + 1):
        measure = music21.stream.Measure(number=measure_number)
        if measure_number == 1:
            clef_obj: music21.clef.Clef = (
                music21.clef.TrebleClef() if clef_name == 'treble' else music21.clef.BassClef()
            )
            measure.append(clef_obj)
            measure.append(music21.meter.TimeSignature(str(time_signature)))

        slots = generate_measure_slots(
            time_signature=time_signature,
            note_probabilities=generation_config.note_probabilities,
            rng=rng,
        )
        measure_runs = populate_measure(
            measure=measure,
            slots=slots,
            chord_pitches=chord_pitches,
            chord_names=generation_config.chords,
            chord_style=generation_config.chord_style,
            blocked_probability=generation_config.blocked_probability,
            rng=rng,
            inversions=generation_config.inversions,
            octave_shift=generation_config.octave_shift,
            octave_shift_mode=generation_config.octave_shift_mode,
            show_answers=generation_config.show_answers,
            chord_symbols=definitions,
        )
        starts_with_rest = bool(slots and slots[0].is_rest)
        if (
            measure_runs
            and part_runs
            and not previous_measure_ended_with_rest
            and not starts_with_rest
            and part_runs[-1][0] == measure_runs[0][0]
        ):
            part_runs[-1][1].extend(measure_runs[0][1])
            part_runs.extend(measure_runs[1:])
        else:
            part_runs.extend(measure_runs)

        previous_measure_ended_with_rest = bool(slots and slots[-1].is_rest)
        part.append(measure)

    _attach_ottava_spanners(part, part_runs)
    return part


def generate_score(
    generation_config: models.GenerationConfig,
    chord_definitions: Mapping[str, str] | None = None,
) -> music21.stream.Score:
    """Generate a randomized piano chord recognition score.

    Depending on ``generation_config.clef``, the score contains a single
    treble-clef part, a single bass-clef part, or both joined as a grand staff.
    Chord-name annotations are omitted unless ``generation_config.show_answers``
    is ``True``.

    Parameters
    ----------
    generation_config
        Generation configuration specifying seed, meter, clef, chords, and rhythm rules.
    chord_definitions
        Optional override mapping chord names to ``music21`` chord symbols.
        Defaults to :data:`src.config.CHORD_DEFINITIONS`.

    Returns
    -------
    Generated ``music21`` score populated with exactly filled measures.
    """
    validated_config = config.validate_config(generation_config)
    rng = random.Random(validated_config.seed)

    score = music21.stream.Score()
    _apply_score_presentation(score)
    if validated_config.clef == 'both':
        treble_part = _build_staff_part('treble', validated_config, rng, chord_definitions)
        bass_part = _build_staff_part('bass', validated_config, rng, chord_definitions)
        score.insert(0, treble_part)
        score.insert(0, bass_part)
        staff_group = music21.layout.StaffGroup(
            [treble_part, bass_part],
            symbol='brace',
            barTogether=True,
        )
        score.insert(0, staff_group)
    else:
        part = _build_staff_part(validated_config.clef, validated_config, rng, chord_definitions)
        score.append(part)

    return score
