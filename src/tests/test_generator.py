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
    clef: str = 'treble',
    inversions: bool = False,
    octave_shift: int = 0,
    octave_shift_mode: str = 'fixed',
    show_answers: bool = False,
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
        clef=clef,
        inversions=inversions,
        octave_shift=octave_shift,
        octave_shift_mode=octave_shift_mode,
        show_answers=show_answers,
    )


def _note_slots(durations: list[int]) -> list[models.MeasureSlot]:
    """Wrap integer slot durations as non-rest MeasureSlot entries."""
    return [models.MeasureSlot(duration_units=duration, is_rest=False) for duration in durations]


def _score_signature(
    score: music21.stream.Score,
) -> list[list[list[tuple[str, tuple[str, ...], float]]]]:
    """Extract a comparable structural representation of every part and measure in a score."""
    score_parts: list[list[list[tuple[str, tuple[str, ...], float]]]] = []
    for part in score.parts:
        measures_sig: list[list[tuple[str, tuple[str, ...], float]]] = []
        for measure in part.getElementsByClass(music21.stream.Measure):
            events: list[tuple[str, tuple[str, ...], float]] = []
            for element in measure.notesAndRests:
                pitches = tuple(pitch.nameWithOctave for pitch in element.pitches)
                events.append((type(element).__name__, pitches, float(element.quarterLength)))
            measures_sig.append(events)
        score_parts.append(measures_sig)
    return score_parts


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
        slots=_note_slots(slots),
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
        slots=_note_slots(slots),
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
        slots=_note_slots([1, 1, 1, 1, 2, 1, 1]),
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
        slots=slots,
        chord_pitches=chord_pitches,
        chord_names=('Cmaj',),
        chord_style='both',
        blocked_probability=0.5,
        rng=random.Random(777),
        inversions=True,
    )
    assert random.random() == expected_next


def test_generate_measure_slots_rejects_when_no_note_fits() -> None:
    """Raise ConfigurationError when no active note duration fits inside the measure."""
    with pytest.raises(config.ConfigurationError, match='No selected note type'):
        generator.generate_measure_slots(
            time_signature=models.TimeSignatureSpec(3, 4),
            note_probabilities={'whole': 1.0},
            rng=random.Random(0),
        )


def test_bass_clef_generates_single_bass_staff_in_octave_three() -> None:
    """Generate a single bass-clef part rooted in octave 3."""
    score = generator.generate_score(
        _make_config(measures=4, chords=('Cmaj',), chord_style='blocked', clef='bass')
    )
    assert len(score.parts) == 1
    assert list(score.getElementsByClass(music21.layout.StaffGroup)) == []

    measures = list(score.parts[0].getElementsByClass(music21.stream.Measure))
    assert len(measures) == 4
    first_clefs = list(measures[0].getElementsByClass(music21.clef.Clef))
    assert len(first_clefs) == 1
    assert isinstance(first_clefs[0], music21.clef.BassClef)

    for measure in measures:
        for chord in measure.getElementsByClass(music21.chord.Chord):
            assert tuple(pitch.nameWithOctave for pitch in chord.pitches) == ('C3', 'E3', 'G3')


def test_both_clefs_generate_grand_staff_with_independent_parts() -> None:
    """Generate a braced grand staff with independent treble and bass rhythms and chords."""
    score = generator.generate_score(
        _make_config(
            seed=2024,
            measures=8,
            time_signature=models.TimeSignatureSpec(4, 4),
            clef='both',
        )
    )
    assert len(score.parts) == 2
    staff_groups = list(score.getElementsByClass(music21.layout.StaffGroup))
    assert len(staff_groups) == 1
    assert staff_groups[0].symbol == 'brace'
    assert staff_groups[0].barTogether is True

    treble_part, bass_part = score.parts[0], score.parts[1]
    treble_measures = list(treble_part.getElementsByClass(music21.stream.Measure))
    bass_measures = list(bass_part.getElementsByClass(music21.stream.Measure))
    assert len(treble_measures) == 8
    assert len(bass_measures) == 8

    assert isinstance(
        treble_measures[0].getElementsByClass(music21.clef.Clef)[0],
        music21.clef.TrebleClef,
    )
    assert isinstance(
        bass_measures[0].getElementsByClass(music21.clef.Clef)[0],
        music21.clef.BassClef,
    )
    assert (
        treble_measures[0].getElementsByClass(music21.meter.TimeSignature)[0].ratioString == '4/4'
    )
    assert bass_measures[0].getElementsByClass(music21.meter.TimeSignature)[0].ratioString == '4/4'

    assert list(score.recurse().getElementsByClass(music21.harmony.ChordSymbol)) == []
    assert list(score.recurse().getElementsByClass(music21.expressions.TextExpression)) == []

    for part in (treble_part, bass_part):
        for measure in part.getElementsByClass(music21.stream.Measure):
            total_duration = sum(float(element.quarterLength) for element in measure.notesAndRests)
            assert total_duration == pytest.approx(4.0)

    signature = _score_signature(score)
    treble_rhythm = [[event[2] for event in measure] for measure in signature[0]]
    bass_rhythm = [[event[2] for event in measure] for measure in signature[1]]
    assert treble_rhythm != bass_rhythm


def test_invert_pitches_produces_expected_inversions_without_mutation() -> None:
    """Invert triads and 7th chords cleanly while preserving spelling and input pitches."""
    cmin = generator.resolve_chord_pitches('Cmin')
    original = tuple(pitch.nameWithOctave for pitch in cmin)

    assert [pitch.nameWithOctave for pitch in generator.invert_pitches(cmin, 0)] == [
        'C4',
        'E-4',
        'G4',
    ]
    assert [pitch.nameWithOctave for pitch in generator.invert_pitches(cmin, 1)] == [
        'E-4',
        'G4',
        'C5',
    ]
    assert [pitch.nameWithOctave for pitch in generator.invert_pitches(cmin, 2)] == [
        'G4',
        'C5',
        'E-5',
    ]
    assert tuple(pitch.nameWithOctave for pitch in cmin) == original

    cmaj7 = generator.resolve_chord_pitches('Cmaj7', chord_definitions={'Cmaj7': 'Cmaj7'})
    assert len(cmaj7) == 4
    inverted_third = generator.invert_pitches(cmaj7, 3)
    assert [pitch.nameWithOctave for pitch in inverted_third] == ['B4', 'C5', 'E5', 'G5']


@pytest.mark.parametrize('inversion', [-1, 3, True])
def test_invert_pitches_rejects_invalid_inversion_index(inversion: object) -> None:
    """Reject out-of-range or boolean inversion indices."""
    cmaj = generator.resolve_chord_pitches('Cmaj')
    with pytest.raises(ValueError, match='Inversion index'):
        generator.invert_pitches(cmaj, inversion)  # type: ignore[arg-type]


def test_inversions_flag_controls_random_chord_inversions() -> None:
    """Emit root position only when disabled and multiple inversions when enabled."""
    root_only = generator.generate_score(
        _make_config(
            seed=5,
            measures=12,
            chords=('Cmaj',),
            chord_style='blocked',
            inversions=False,
        )
    )
    root_voicings = {
        tuple(pitch.nameWithOctave for pitch in chord.pitches)
        for measure in root_only.parts[0].getElementsByClass(music21.stream.Measure)
        for chord in measure.getElementsByClass(music21.chord.Chord)
    }
    assert root_voicings == {('C4', 'E4', 'G4')}

    inverted_blocked = generator.generate_score(
        _make_config(
            seed=5,
            measures=12,
            chords=('Cmaj',),
            chord_style='blocked',
            inversions=True,
        )
    )
    expected_voicings = {
        ('C4', 'E4', 'G4'),
        ('E4', 'G4', 'C5'),
        ('G4', 'C5', 'E5'),
    }
    seen_voicings = {
        tuple(pitch.nameWithOctave for pitch in chord.pitches)
        for measure in inverted_blocked.parts[0].getElementsByClass(music21.stream.Measure)
        for chord in measure.getElementsByClass(music21.chord.Chord)
    }
    assert seen_voicings.issubset(expected_voicings)
    assert len(seen_voicings) == 3

    inverted_broken = generator.generate_score(
        _make_config(
            seed=8,
            measures=8,
            note_probabilities={'eighth': 1.0},
            chords=('Cmaj',),
            chord_style='broken',
            inversions=True,
        )
    )
    for measure in inverted_broken.parts[0].getElementsByClass(music21.stream.Measure):
        notes = [event for event in measure.notes if isinstance(event, music21.note.Note)]
        for idx in range(0, len(notes), 3):
            group = tuple(note.pitch.nameWithOctave for note in notes[idx : idx + 3])
            assert group in expected_voicings


def _ottava_signature(
    score: music21.stream.Score,
) -> list[list[tuple[str, str, bool, int]]]:
    """Extract comparable ottava spanner metadata for every part in a score."""
    result: list[list[tuple[str, str, bool, int]]] = []
    for part in score.parts:
        spanners = [
            (
                ottava.type,
                str(ottava.placement),
                bool(ottava.transposing),
                len(ottava.getSpannedElements()),
            )
            for ottava in part.getElementsByClass(music21.spanner.Ottava)
        ]
        result.append(spanners)
    return result


@pytest.mark.parametrize(
    ('root_octave', 'expected'),
    [
        pytest.param(4, ('C4', 'E4', 'G4'), id='treble_root_octave'),
        pytest.param(3, ('C3', 'E3', 'G3'), id='bass_root_octave'),
    ],
)
def test_resolve_chord_pitches_keeps_written_pitches_at_root_octave(
    root_octave: int,
    expected: tuple[str, ...],
) -> None:
    """Anchor written chord pitches to the target clef root octave."""
    pitches = generator.resolve_chord_pitches('Cmaj', root_octave=root_octave)
    assert tuple(pitch.nameWithOctave for pitch in pitches) == expected


@pytest.mark.parametrize(
    ('octave_shift', 'expected_type', 'expected_placement'),
    [
        pytest.param(1, '8va', 'above', id='shift_up_8va'),
        pytest.param(-1, '8vb', 'below', id='shift_down_8vb'),
    ],
)
def test_generate_score_fixed_octave_shift_uses_non_transposing_ottava(
    octave_shift: int,
    expected_type: str,
    expected_placement: str,
) -> None:
    """Keep written pitches intact while attaching a single continuous 8va/8vb spanner."""
    base_score = generator.generate_score(
        _make_config(
            seed=321,
            measures=6,
            clef='both',
            inversions=False,
            octave_shift=0,
        )
    )
    shifted_score = generator.generate_score(
        _make_config(
            seed=321,
            measures=6,
            clef='both',
            inversions=False,
            octave_shift=octave_shift,
        )
    )

    assert _score_signature(shifted_score) == _score_signature(base_score)
    for part in shifted_score.parts:
        ottavas = list(part.getElementsByClass(music21.spanner.Ottava))
        assert len(ottavas) == 1
        ottava = ottavas[0]
        assert ottava.type == expected_type
        assert ottava.placement == expected_placement
        assert ottava.transposing is False
        expected_events = list(part.recurse().notes)
        assert ottava.getSpannedElements() == expected_events


def test_octave_shift_zero_fixed_emits_no_ottava_spanners() -> None:
    """Do not emit ottava spanners when octave_shift is 0 in fixed mode."""
    score = generator.generate_score(
        _make_config(seed=10, measures=4, clef='both', octave_shift=0, octave_shift_mode='fixed')
    )
    assert list(score.recurse().getElementsByClass(music21.spanner.Ottava)) == []


def test_octave_shift_fixed_breaks_ottava_spanners_on_rests() -> None:
    """Start a fresh ottava spanner after each filler rest slot."""
    score = generator.generate_score(
        _make_config(
            seed=12,
            measures=3,
            time_signature=models.TimeSignatureSpec(3, 4),
            note_probabilities={'half': 1.0},
            chord_style='blocked',
            octave_shift=1,
            octave_shift_mode='fixed',
        )
    )
    ottavas = list(score.parts[0].getElementsByClass(music21.spanner.Ottava))
    assert len(ottavas) == 3
    for ottava in ottavas:
        assert ottava.type == '8va'
        assert ottava.placement == 'above'
        assert ottava.transposing is False
        spanned = ottava.getSpannedElements()
        assert len(spanned) == 1
        assert isinstance(spanned[0], music21.chord.Chord)


def test_octave_shift_random_mode_samples_all_shifts_deterministically() -> None:
    """Sample -1, 0, and 1 deterministically per chord group without global RNG leakage."""
    cfg = _make_config(
        seed=404,
        measures=10,
        note_probabilities={'quarter': 1.0},
        chords=('Cmaj',),
        chord_style='blocked',
        inversions=False,
        octave_shift=0,
        octave_shift_mode='random',
    )
    first = generator.generate_score(cfg)
    second = generator.generate_score(cfg)
    assert _score_signature(first) == _score_signature(second)
    assert _ottava_signature(first) == _ottava_signature(second)

    ottavas = list(first.parts[0].getElementsByClass(music21.spanner.Ottava))
    seen_types = {ottava.type for ottava in ottavas}
    assert seen_types == {'8va', '8vb'}
    assert all(ottava.transposing is False for ottava in ottavas)

    spanned_ids = {id(elem) for ottava in ottavas for elem in ottava.getSpannedElements()}
    all_chords = list(first.parts[0].recurse().getElementsByClass(music21.chord.Chord))
    assert len(spanned_ids) < len(all_chords)
    assert all(
        tuple(pitch.nameWithOctave for pitch in chord.pitches) == ('C4', 'E4', 'G4')
        for chord in all_chords
    )

    chord_pitches = {'Cmaj': generator.resolve_chord_pitches('Cmaj')}
    state_before = random.getstate()
    expected_next = random.random()
    random.setstate(state_before)
    measure = music21.stream.Measure(number=1)
    generator.populate_measure(
        measure=measure,
        slots=_note_slots([1, 1, 1, 1, 1, 1]),
        chord_pitches=chord_pitches,
        chord_names=('Cmaj',),
        chord_style='broken',
        blocked_probability=0.0,
        rng=random.Random(77),
        octave_shift_mode='random',
        show_answers=True,
    )
    assert random.random() == expected_next


def test_octave_shift_random_mode_keeps_broken_chord_group_together() -> None:
    """Assign one octave shift per broken-chord group rather than per individual note."""
    chord_pitches = {'Cmaj': generator.resolve_chord_pitches('Cmaj')}
    measure = music21.stream.Measure(number=1)
    runs = generator.populate_measure(
        measure=measure,
        slots=_note_slots([1, 1, 1, 1, 1, 1]),
        chord_pitches=chord_pitches,
        chord_names=('Cmaj',),
        chord_style='broken',
        blocked_probability=0.0,
        rng=random.Random(42),
        octave_shift_mode='random',
    )
    assert runs
    for _, elements in runs:
        assert len(elements) % 3 == 0


@pytest.mark.parametrize(
    ('time_signature', 'note_probabilities', 'expected_durations', 'expected_rests'),
    [
        pytest.param(
            models.TimeSignatureSpec(3, 4),
            {'half': 1.0},
            [2.0, 1.0],
            [False, True],
            id='half_in_three_four',
        ),
        pytest.param(
            models.TimeSignatureSpec(5, 8),
            {'quarter': 1.0},
            [1.0, 1.0, 0.5],
            [False, False, True],
            id='quarter_in_five_eight',
        ),
        pytest.param(
            models.TimeSignatureSpec(7, 8),
            {'half': 1.0},
            [2.0, 1.0, 0.5],
            [False, True, True],
            id='half_in_seven_eight',
        ),
    ],
)
def test_generate_score_pads_unfillable_remainders_with_filler_rests(
    time_signature: models.TimeSignatureSpec,
    note_probabilities: dict[str, float],
    expected_durations: list[float],
    expected_rests: list[bool],
) -> None:
    """Fill unfillable remainders greedily with standard rests summing to the measure."""
    score = generator.generate_score(
        _make_config(
            measures=3,
            time_signature=time_signature,
            note_probabilities=note_probabilities,
            chord_style='blocked',
        )
    )
    for measure in score.parts[0].getElementsByClass(music21.stream.Measure):
        events = list(measure.notesAndRests)
        assert [float(event.quarterLength) for event in events] == expected_durations
        assert [isinstance(event, music21.note.Rest) for event in events] == expected_rests
        assert sum(float(event.quarterLength) for event in events) == pytest.approx(
            time_signature.quarter_length
        )


def test_broken_chord_does_not_swallow_rest_slots() -> None:
    """Treat rest slots as boundaries so broken chords never consume rests."""
    chord_pitches = {'Cmaj': generator.resolve_chord_pitches('Cmaj')}
    measure = music21.stream.Measure(number=1)
    slots = [
        models.MeasureSlot(duration_units=2, is_rest=False),
        models.MeasureSlot(duration_units=2, is_rest=False),
        models.MeasureSlot(duration_units=2, is_rest=True),
        models.MeasureSlot(duration_units=2, is_rest=False),
    ]

    generator.populate_measure(
        measure=measure,
        slots=slots,
        chord_pitches=chord_pitches,
        chord_names=('Cmaj',),
        chord_style='broken',
        blocked_probability=0.0,
        rng=random.Random(1),
    )

    events = list(measure.notesAndRests)
    assert [type(event).__name__ for event in events] == ['Chord', 'Chord', 'Rest', 'Chord']


def test_show_answers_enabled_adds_above_measure_annotations_matching_chords() -> None:
    """Insert one compact chord-symbol annotation per measure above offset 0.0 excluding rests."""
    chord_pitches = {
        'Cmaj': generator.resolve_chord_pitches('Cmaj'),
        'Gmin': generator.resolve_chord_pitches('Gmin'),
    }
    measure = music21.stream.Measure(number=1)
    slots = [
        models.MeasureSlot(duration_units=2, is_rest=False),
        models.MeasureSlot(duration_units=2, is_rest=False),
        models.MeasureSlot(duration_units=2, is_rest=True),
        models.MeasureSlot(duration_units=2, is_rest=False),
    ]
    rng_for_expected = random.Random(19)
    expected_labels = [
        config.CHORD_DEFINITIONS[rng_for_expected.choice(('Cmaj', 'Gmin'))] for _ in range(3)
    ]

    generator.populate_measure(
        measure=measure,
        slots=slots,
        chord_pitches=chord_pitches,
        chord_names=('Cmaj', 'Gmin'),
        chord_style='blocked',
        blocked_probability=1.0,
        rng=random.Random(19),
        show_answers=True,
    )

    expressions = list(measure.getElementsByClass(music21.expressions.TextExpression))
    assert len(expressions) == 1
    assert expressions[0].placement == 'above'
    assert isinstance(expressions[0].style, music21.style.TextStyle)
    assert expressions[0].style.fontSize == config.ANSWER_FONT_SIZE
    assert float(expressions[0].offset) == pytest.approx(0.0)
    assert expressions[0].content == ', '.join(expected_labels)


def test_show_answers_uses_custom_chord_symbol_mapping_with_key_fallback() -> None:
    """Map custom chord names via chord_symbols and fall back to the raw key when missing."""
    custom_pitches = {
        'CustomMajor': generator.resolve_chord_pitches('Cmaj'),
        'Unmapped': generator.resolve_chord_pitches('Gmaj'),
    }
    measure = music21.stream.Measure(number=1)
    slots = [
        models.MeasureSlot(duration_units=4, is_rest=False),
        models.MeasureSlot(duration_units=4, is_rest=False),
    ]
    rng_for_expected = random.Random(3)
    symbol_map = {'CustomMajor': 'C^7'}
    expected_labels = [
        symbol_map.get(name, name)
        for name in (rng_for_expected.choice(('CustomMajor', 'Unmapped')) for _ in range(2))
    ]

    generator.populate_measure(
        measure=measure,
        slots=slots,
        chord_pitches=custom_pitches,
        chord_names=('CustomMajor', 'Unmapped'),
        chord_style='blocked',
        blocked_probability=1.0,
        rng=random.Random(3),
        show_answers=True,
        chord_symbols=symbol_map,
    )

    expressions = list(measure.getElementsByClass(music21.expressions.TextExpression))
    assert len(expressions) == 1
    assert expressions[0].content == ', '.join(expected_labels)
    assert isinstance(expressions[0].style, music21.style.TextStyle)
    assert expressions[0].style.fontSize == config.ANSWER_FONT_SIZE


def test_generate_score_sets_metadata_and_barline_width() -> None:
    """Apply configured document title, empty composer, and light barline width."""
    score = generator.generate_score(_make_config(seed=1, measures=2))
    assert score.metadata is not None
    assert score.metadata.title == config.DEFAULT_SCORE_TITLE
    assert score.metadata.composer == config.DEFAULT_SCORE_COMPOSER
    assert isinstance(score.style, music21.style.StreamStyle)
    assert score.style.lineWidths == [('light barline', config.LIGHT_BARLINE_WIDTH_TENTHS)]


@pytest.mark.parametrize(
    ('clef', 'octave_shift', 'octave_shift_mode'),
    [
        pytest.param('treble', 0, 'fixed', id='treble_fixed_zero'),
        pytest.param('bass', -1, 'fixed', id='bass_fixed_8vb'),
        pytest.param('both', 0, 'random', id='grand_staff_random'),
    ],
)
def test_show_answers_does_not_alter_musical_content_for_same_seed(
    clef: str,
    octave_shift: int,
    octave_shift_mode: str,
) -> None:
    """Keep pitches, rhythms, and ottava spanners identical with or without show_answers."""
    without_answers = generator.generate_score(
        _make_config(
            seed=2025,
            measures=6,
            clef=clef,
            inversions=True,
            octave_shift=octave_shift,
            octave_shift_mode=octave_shift_mode,
            show_answers=False,
        )
    )
    with_answers = generator.generate_score(
        _make_config(
            seed=2025,
            measures=6,
            clef=clef,
            inversions=True,
            octave_shift=octave_shift,
            octave_shift_mode=octave_shift_mode,
            show_answers=True,
        )
    )

    assert _score_signature(with_answers) == _score_signature(without_answers)
    assert _ottava_signature(with_answers) == _ottava_signature(without_answers)
    assert (
        list(without_answers.recurse().getElementsByClass(music21.expressions.TextExpression)) == []
    )
    for part in with_answers.parts:
        for measure in part.getElementsByClass(music21.stream.Measure):
            expressions = list(measure.getElementsByClass(music21.expressions.TextExpression))
            assert len(expressions) == 1
            assert expressions[0].placement == 'above'
            assert isinstance(expressions[0].style, music21.style.TextStyle)
            assert expressions[0].style.fontSize == config.ANSWER_FONT_SIZE
            assert float(expressions[0].offset) == pytest.approx(0.0)
            assert expressions[0].content


def test_show_answers_grand_staff_annotates_each_staff_independently() -> None:
    """Annotate treble and bass measures with their own independently sampled chords."""
    score = generator.generate_score(
        _make_config(
            seed=555,
            measures=8,
            note_probabilities={'quarter': 1.0},
            chord_style='blocked',
            clef='both',
            show_answers=True,
        )
    )
    treble_texts = [
        measure.getElementsByClass(music21.expressions.TextExpression)[0].content
        for measure in score.parts[0].getElementsByClass(music21.stream.Measure)
    ]
    bass_texts = [
        measure.getElementsByClass(music21.expressions.TextExpression)[0].content
        for measure in score.parts[1].getElementsByClass(music21.stream.Measure)
    ]
    assert treble_texts != bass_texts


def test_grand_staff_with_new_features_is_deterministic() -> None:
    """Reproduce identical grand-staff scores with inversions, random shifts, rests, and labels."""
    cfg = _make_config(
        seed=9876,
        measures=6,
        time_signature=models.TimeSignatureSpec(7, 8),
        note_probabilities={'half': 0.5, 'quarter': 0.5},
        clef='both',
        inversions=True,
        octave_shift=0,
        octave_shift_mode='random',
        show_answers=True,
    )
    first = generator.generate_score(cfg)
    second = generator.generate_score(cfg)
    assert _score_signature(first) == _score_signature(second)
    assert _ottava_signature(first) == _ottava_signature(second)
