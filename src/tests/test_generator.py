"""Tests for musical score generation."""

from __future__ import annotations

import random

import music21
import pytest

from src import config, generator, models


def _make_config(
    *,
    seed: int = 42,
    measures: int = 6,
    time_signature: models.TimeSignatureSpec | None = None,
    note_probabilities: dict[str, float] | None = None,
    chords: tuple[str, ...] = ('Cmaj', 'Cmin', 'F', 'Gmaj'),
    chord_style: str = 'both',
    blocked_probability: float = 0.5,
) -> models.GenerationConfig:
    """Build a GenerationConfig with convenient test defaults."""
    return models.GenerationConfig(
        seed=seed,
        measures=measures,
        time_signature=(
            models.TimeSignatureSpec(4, 4) if time_signature is None else time_signature
        ),
        note_probabilities=(
            dict(config.DEFAULT_NOTE_PROBABILITIES)
            if note_probabilities is None
            else note_probabilities
        ),
        chords=chords,
        chord_style=chord_style,
        blocked_probability=blocked_probability,
    )


def _score_signature(score: music21.stream.Score) -> list[list[tuple[str, tuple[str, ...], float]]]:
    """Extract a comparable structural representation of every measure in a score."""
    signature: list[list[tuple[str, tuple[str, ...], float]]] = []
    for measure in score.parts[0].getElementsByClass(music21.stream.Measure):
        events: list[tuple[str, tuple[str, ...], float]] = []
        for element in measure.notesAndRests:
            pitches = tuple(pitch.nameWithOctave for pitch in element.pitches)
            events.append((type(element).__name__, pitches, float(element.quarterLength)))
        signature.append(events)
    return signature


def test_all_default_chord_definitions_resolve_to_ascending_pitches() -> None:
    """Verify every built-in chord dictionary entry parses into non-empty ascending pitches."""
    for chord_name in config.CHORD_DEFINITIONS:
        pitches = generator.resolve_chord_pitches(chord_name)
        assert len(pitches) >= 3
        midi_values = [pitch.ps for pitch in pitches]
        assert midi_values == sorted(midi_values)


def test_resolve_chord_pitches_rejects_invalid_music21_symbol() -> None:
    """Raise ConfigurationError when a chord dictionary entry cannot be parsed."""
    with pytest.raises(config.ConfigurationError, match='Invalid chord definition'):
        generator.resolve_chord_pitches('BadChord', chord_definitions={'BadChord': 'NOT_A_CHORD'})


@pytest.mark.parametrize(
    ('measures', 'time_signature'),
    [
        pytest.param(1, models.TimeSignatureSpec(4, 4), id='single_four_four'),
        pytest.param(4, models.TimeSignatureSpec(3, 4), id='four_three_four'),
        pytest.param(6, models.TimeSignatureSpec(6, 8), id='six_six_eight'),
        pytest.param(5, models.TimeSignatureSpec(2, 2), id='five_two_two'),
    ],
)
def test_generate_score_preserves_measure_count_meter_and_exact_duration(
    measures: int,
    time_signature: models.TimeSignatureSpec,
) -> None:
    """Ensure generated scores have exact measure counts, meter, clef, and no rests or labels."""
    score = generator.generate_score(_make_config(measures=measures, time_signature=time_signature))

    assert len(score.parts) == 1
    part = score.parts[0]
    generated_measures = list(part.getElementsByClass(music21.stream.Measure))
    assert len(generated_measures) == measures

    first_clefs = list(generated_measures[0].getElementsByClass(music21.clef.Clef))
    assert len(first_clefs) == 1
    assert isinstance(first_clefs[0], music21.clef.TrebleClef)

    time_signatures = list(generated_measures[0].getElementsByClass(music21.meter.TimeSignature))
    assert len(time_signatures) == 1
    assert time_signatures[0].ratioString == str(time_signature)

    assert list(part.recurse().getElementsByClass(music21.harmony.ChordSymbol)) == []
    assert list(part.recurse().getElementsByClass(music21.expressions.TextExpression)) == []

    allowed_durations = {units / 2 for units in config.NOTE_DURATION_UNITS.values()}
    for measure in generated_measures:
        rests = list(measure.getElementsByClass(music21.note.Rest))
        assert rests == []
        events = list(measure.notes)
        assert len(events) > 0
        total_duration = sum(float(event.quarterLength) for event in events)
        assert total_duration == pytest.approx(time_signature.quarter_length)
        for event in events:
            assert float(event.quarterLength) in allowed_durations


def test_blocked_mode_emits_only_simultaneous_chords_from_selected_set() -> None:
    """Verify blocked mode creates only simultaneous Chord events matching selected chords."""
    selected = ('Cmaj', 'Gmin')
    allowed_pitch_sets = {
        tuple(pitch.nameWithOctave for pitch in generator.resolve_chord_pitches(name))
        for name in selected
    }
    score = generator.generate_score(
        _make_config(measures=8, chords=selected, chord_style='blocked')
    )

    for measure in score.parts[0].getElementsByClass(music21.stream.Measure):
        events = list(measure.notes)
        assert all(isinstance(event, music21.chord.Chord) for event in events)
        for event in events:
            pitch_tuple = tuple(pitch.nameWithOctave for pitch in event.pitches)
            assert pitch_tuple in allowed_pitch_sets


def test_broken_mode_emits_ascending_sequential_notes_with_slot_durations() -> None:
    """Verify broken chords use one slot per tone in ascending order."""
    chord_pitches = {'Cmaj': generator.resolve_chord_pitches('Cmaj')}
    measure = music21.stream.Measure(number=1)
    slots = [2, 1, 2]

    generator.populate_measure(
        measure=measure,
        slot_durations=slots,
        chord_pitches=chord_pitches,
        chord_names=('Cmaj',),
        chord_style='broken',
        blocked_probability=0.0,
        rng=random.Random(1),
    )

    events = list(measure.notes)
    assert len(events) == 3
    notes = [event for event in events if isinstance(event, music21.note.Note)]
    assert len(notes) == 3
    assert [event.pitch.nameWithOctave for event in notes] == [
        pitch.nameWithOctave for pitch in chord_pitches['Cmaj']
    ]
    assert [float(event.quarterLength) for event in notes] == [1.0, 0.5, 1.0]


def test_broken_mode_falls_back_to_blocked_chord_at_measure_boundary() -> None:
    """Emit blocked chords when fewer slots remain than chord tones."""
    chord_pitches = {'Cmaj': generator.resolve_chord_pitches('Cmaj')}
    measure = music21.stream.Measure(number=1)
    slots = [2, 2, 1, 1, 2]  # 3 notes broken + 2 trailing slots -> 2 blocked chords

    generator.populate_measure(
        measure=measure,
        slot_durations=slots,
        chord_pitches=chord_pitches,
        chord_names=('Cmaj',),
        chord_style='broken',
        blocked_probability=0.0,
        rng=random.Random(3),
    )

    events = list(measure.notes)
    assert [type(event).__name__ for event in events] == [
        'Note',
        'Note',
        'Note',
        'Chord',
        'Chord',
    ]
    assert [float(event.quarterLength) for event in events] == [1.0, 1.0, 0.5, 0.5, 1.0]


def test_broken_mode_adapts_slot_count_for_four_note_chords() -> None:
    """Determine required broken-chord slots from the actual chord pitch count."""
    custom_definitions = {'Cmaj7': 'Cmaj7'}
    pitches = generator.resolve_chord_pitches('Cmaj7', chord_definitions=custom_definitions)
    assert len(pitches) == 4

    measure = music21.stream.Measure(number=1)
    generator.populate_measure(
        measure=measure,
        slot_durations=[1, 1, 1, 1, 2, 1, 1],
        chord_pitches={'Cmaj7': pitches},
        chord_names=('Cmaj7',),
        chord_style='broken',
        blocked_probability=0.0,
        rng=random.Random(5),
    )

    events = list(measure.notes)
    assert [type(event).__name__ for event in events] == [
        'Note',
        'Note',
        'Note',
        'Note',
        'Chord',
        'Chord',
        'Chord',
    ]
    leading_notes = [event for event in events[:4] if isinstance(event, music21.note.Note)]
    assert len(leading_notes) == 4
    assert [event.pitch.nameWithOctave for event in leading_notes] == [
        pitch.nameWithOctave for pitch in pitches
    ]


@pytest.mark.parametrize(
    ('blocked_probability', 'expect_only_blocked'),
    [
        pytest.param(1.0, True, id='always_blocked'),
        pytest.param(0.0, False, id='always_broken_when_fits'),
    ],
)
def test_both_mode_respects_extreme_blocked_probabilities(
    blocked_probability: float,
    expect_only_blocked: bool,
) -> None:
    """Verify both mode honors 0.0 and 1.0 blocked probabilities per chord group."""
    score = generator.generate_score(
        _make_config(
            seed=11,
            measures=4,
            note_probabilities={'eighth': 1.0},
            chords=('Cmaj',),
            chord_style='both',
            blocked_probability=blocked_probability,
        )
    )

    events = list(score.parts[0].getElementsByClass(music21.stream.Measure)[0].notes)
    if expect_only_blocked:
        assert all(isinstance(event, music21.chord.Chord) for event in events)
        assert len(events) == 8
    else:
        # 8 eighth-note slots with 3-note chord: 2 complete broken chords + 2 trailing blocked
        assert [type(event).__name__ for event in events] == [
            'Note',
            'Note',
            'Note',
            'Note',
            'Note',
            'Note',
            'Chord',
            'Chord',
        ]


def test_both_mode_applies_probability_once_per_chord_group() -> None:
    """Keep broken chord tones grouped together without splitting mid-arpeggio."""
    pitches = generator.resolve_chord_pitches('Cmaj')
    score = generator.generate_score(
        _make_config(
            seed=99,
            measures=10,
            note_probabilities={'eighth': 1.0},
            chords=('Cmaj',),
            chord_style='both',
            blocked_probability=0.5,
        )
    )

    expected_order = [pitch.nameWithOctave for pitch in pitches]
    for measure in score.parts[0].getElementsByClass(music21.stream.Measure):
        events = list(measure.notes)
        idx = 0
        while idx < len(events):
            if isinstance(events[idx], music21.note.Note):
                group = [
                    item
                    for item in events[idx : idx + len(expected_order)]
                    if isinstance(item, music21.note.Note)
                ]
                assert len(group) == len(expected_order)
                assert [item.pitch.nameWithOctave for item in group] == expected_order
                idx += len(expected_order)
            else:
                idx += 1


def test_generate_score_is_deterministic_for_same_seed() -> None:
    """Produce identical musical content when given the same configuration and seed."""
    cfg = _make_config(seed=12345, measures=10)
    first = _score_signature(generator.generate_score(cfg))
    second = _score_signature(generator.generate_score(cfg))
    assert first == second


def test_generate_score_varies_with_different_seeds() -> None:
    """Produce different musical content for distinct seeds."""
    first = _score_signature(generator.generate_score(_make_config(seed=1, measures=12)))
    second = _score_signature(generator.generate_score(_make_config(seed=2, measures=12)))
    assert first != second


def test_generate_score_does_not_depend_on_global_random_state() -> None:
    """Keep generation output independent of Python's global random module state.

    Note: music21.harmony.ChordSymbol internally touches the global random module
    when instantiating symbols, so direct global-state invariance is asserted on
    the rhythmic slot and measure population functions.
    """
    cfg = _make_config(seed=777, measures=6)
    random.seed(1)
    first = _score_signature(generator.generate_score(cfg))

    random.seed(999999)
    second = _score_signature(generator.generate_score(cfg))
    assert first == second

    chord_pitches = {'Cmaj': generator.resolve_chord_pitches('Cmaj')}
    state_before = random.getstate()
    expected_next = random.random()

    random.setstate(state_before)
    slots = generator.generate_measure_slots(
        time_signature=models.TimeSignatureSpec(4, 4),
        note_probabilities=config.DEFAULT_NOTE_PROBABILITIES,
        rng=random.Random(777),
    )
    measure = music21.stream.Measure(number=1)
    generator.populate_measure(
        measure=measure,
        slot_durations=slots,
        chord_pitches=chord_pitches,
        chord_names=('Cmaj',),
        chord_style='both',
        blocked_probability=0.5,
        rng=random.Random(777),
    )
    assert random.random() == expected_next


def test_generate_measure_slots_rejects_unfillable_configuration() -> None:
    """Raise ConfigurationError when no slot combination can reach the measure duration."""
    with pytest.raises(config.ConfigurationError, match='cannot exactly fill'):
        generator.generate_measure_slots(
            time_signature=models.TimeSignatureSpec(3, 4),
            note_probabilities={'whole': 1.0},
            rng=random.Random(0),
        )
