"""Tests for configuration constants, parsing, and validation."""

from __future__ import annotations

import math

import pytest

from src import config, models


@pytest.mark.parametrize(
    ('probabilities', 'expected'),
    [
        pytest.param(
            {'whole': 0.1, 'half': 0.2, 'quarter': 0.4, 'eighth': 0.3},
            {'whole': 0.1, 'half': 0.2, 'quarter': 0.4, 'eighth': 0.3},
            id='default_distribution',
        ),
        pytest.param(
            {'quarter': 1.0},
            {'quarter': 1.0},
            id='single_note_type',
        ),
        pytest.param(
            {'whole': 0.0, 'half': 0.5, 'quarter': 0.5, 'eighth': 0.0},
            {'whole': 0.0, 'half': 0.5, 'quarter': 0.5, 'eighth': 0.0},
            id='zero_disabled_note_types',
        ),
        pytest.param(
            {'half': 0.3333333, 'quarter': 0.3333333, 'eighth': 0.3333334},
            {'half': 0.3333333, 'quarter': 0.3333333, 'eighth': 0.3333334},
            id='floating_point_sum_within_tolerance',
        ),
    ],
)
def test_validate_note_probabilities_accepts_valid_distributions(
    probabilities: dict[str, float],
    expected: dict[str, float],
) -> None:
    """Accept valid probability distributions summing to one."""
    assert config.validate_note_probabilities(probabilities) == expected


@pytest.mark.parametrize(
    ('probabilities', 'match'),
    [
        pytest.param({}, 'At least one note type', id='empty_mapping'),
        pytest.param({'sixteenth': 1.0}, 'Unsupported note type', id='unsupported_note'),
        pytest.param({'quarter': -0.5, 'half': 1.5}, 'non-negative', id='negative_probability'),
        pytest.param({'quarter': math.inf}, 'finite number', id='positive_infinity'),
        pytest.param({'quarter': -math.inf}, 'finite number', id='negative_infinity'),
        pytest.param({'quarter': math.nan}, 'finite number', id='nan_probability'),
        pytest.param({'quarter': True}, 'finite number', id='boolean_probability'),
        pytest.param({'quarter': 0.0, 'half': 0.0}, 'greater than zero', id='all_zero'),
        pytest.param({'quarter': 0.4, 'half': 0.4}, 'sum to 1.0', id='sum_less_than_one'),
        pytest.param({'quarter': 0.6, 'half': 0.6}, 'sum to 1.0', id='sum_greater_than_one'),
    ],
)
def test_validate_note_probabilities_rejects_invalid_distributions(
    probabilities: dict[str, float],
    match: str,
) -> None:
    """Reject malformed or invalid probability distributions."""
    with pytest.raises(config.ConfigurationError, match=match):
        config.validate_note_probabilities(probabilities)


@pytest.mark.parametrize(
    ('raw_value', 'match'),
    [
        pytest.param('', 'cannot be empty', id='empty_string'),
        pytest.param('quarter', 'Expected format', id='missing_equals'),
        pytest.param('quarter=0.5,', 'Expected format', id='trailing_comma'),
        pytest.param('=1.0', 'name is empty', id='empty_note_name'),
        pytest.param('quarter=0.5,quarter=0.5', 'Duplicate note type', id='duplicate_note'),
        pytest.param('triplet=1.0', 'Unsupported note type', id='unsupported_note'),
        pytest.param('quarter=abc', 'Invalid probability value', id='non_numeric_value'),
    ],
)
def test_parse_note_probabilities_rejects_malformed_input(raw_value: str, match: str) -> None:
    """Reject malformed note probability CLI strings."""
    with pytest.raises(config.ConfigurationError, match=match):
        config.parse_note_probabilities(raw_value)


@pytest.mark.parametrize(
    ('raw_value', 'expected_units', 'expected_quarter_length'),
    [
        pytest.param('4/4', 8, 4.0, id='four_four'),
        pytest.param('3/4', 6, 3.0, id='three_four'),
        pytest.param('6/8', 6, 3.0, id='six_eight'),
        pytest.param('2/2', 8, 4.0, id='two_two'),
        pytest.param('5/8', 5, 2.5, id='five_eight'),
        pytest.param(' 3 / 4 ', 6, 3.0, id='whitespace_trimmed'),
    ],
)
def test_parse_time_signature_accepts_valid_values(
    raw_value: str,
    expected_units: int,
    expected_quarter_length: float,
) -> None:
    """Parse supported time signatures and compute exact durations."""
    spec = config.parse_time_signature(raw_value)
    assert spec.duration_units == expected_units
    assert spec.quarter_length == pytest.approx(expected_quarter_length)


@pytest.mark.parametrize(
    ('raw_value', 'match'),
    [
        pytest.param('', 'Invalid time signature', id='empty_string'),
        pytest.param('4', 'Invalid time signature', id='missing_slash'),
        pytest.param('4/4/4', 'Invalid time signature', id='extra_slash'),
        pytest.param('a/4', 'must be integers', id='non_integer_numerator'),
        pytest.param('4/b', 'must be integers', id='non_integer_denominator'),
        pytest.param('0/4', 'positive integer', id='zero_numerator'),
        pytest.param('-3/4', 'positive integer', id='negative_numerator'),
        pytest.param('4/3', 'Unsupported time signature denominator', id='denominator_three'),
        pytest.param('4/16', 'Unsupported time signature denominator', id='denominator_sixteen'),
        pytest.param('4/1', 'Unsupported time signature denominator', id='denominator_one'),
    ],
)
def test_parse_time_signature_rejects_invalid_values(raw_value: str, match: str) -> None:
    """Reject malformed or unsupported time signature strings."""
    with pytest.raises(config.ConfigurationError, match=match):
        config.parse_time_signature(raw_value)


@pytest.mark.parametrize(
    'measures',
    [
        pytest.param(0, id='zero_measures'),
        pytest.param(-1, id='negative_one'),
        pytest.param(-12, id='negative_twelve'),
        pytest.param(False, id='boolean_false'),
        pytest.param(True, id='boolean_true'),
    ],
)
def test_validate_measures_rejects_invalid_counts(measures: int) -> None:
    """Reject non-positive or boolean measure counts."""
    with pytest.raises(config.ConfigurationError, match='positive integer'):
        config.validate_measures(measures)


@pytest.mark.parametrize(
    ('chords', 'match'),
    [
        pytest.param([], 'At least one chord', id='empty_selection'),
        pytest.param(['Cdim7'], 'Unsupported chord', id='single_unsupported'),
        pytest.param(['Cmaj', 'Hmaj'], 'Unsupported chord', id='mixed_supported_and_unknown'),
    ],
)
def test_validate_chords_rejects_invalid_selections(chords: list[str], match: str) -> None:
    """Reject empty or unsupported chord selections."""
    with pytest.raises(config.ConfigurationError, match=match):
        config.validate_chords(chords)


@pytest.mark.parametrize(
    'style',
    [
        pytest.param('', id='empty_style'),
        pytest.param('arpeggio', id='unknown_style'),
        pytest.param('BLOCKED', id='wrong_case'),
    ],
)
def test_validate_chord_style_rejects_unsupported_values(style: str) -> None:
    """Reject unsupported chord styles."""
    with pytest.raises(config.ConfigurationError, match='Unsupported chord style'):
        config.validate_chord_style(style)


@pytest.mark.parametrize(
    'probability',
    [
        pytest.param(-0.01, id='slightly_negative'),
        pytest.param(1.01, id='greater_than_one'),
        pytest.param(math.nan, id='nan'),
        pytest.param(math.inf, id='positive_infinity'),
        pytest.param(-math.inf, id='negative_infinity'),
        pytest.param(True, id='boolean_true'),
    ],
)
def test_validate_blocked_probability_rejects_invalid_values(probability: float) -> None:
    """Reject blocked probabilities outside [0.0, 1.0] or non-finite."""
    with pytest.raises(config.ConfigurationError):
        config.validate_blocked_probability(probability)


@pytest.mark.parametrize(
    ('time_signature', 'probabilities'),
    [
        pytest.param(
            models.TimeSignatureSpec(3, 4),
            {'whole': 1.0},
            id='whole_only_in_three_four',
        ),
        pytest.param(
            models.TimeSignatureSpec(5, 8),
            {'half': 1.0},
            id='half_only_in_five_eight',
        ),
        pytest.param(
            models.TimeSignatureSpec(7, 8),
            {'whole': 0.5, 'half': 0.5},
            id='even_notes_in_odd_eighth_meter',
        ),
        pytest.param(
            models.TimeSignatureSpec(3, 4),
            {'whole': 0.5, 'half': 0.5},
            id='whole_and_half_in_three_four',
        ),
    ],
)
def test_validate_fillable_measure_rejects_unreachable_durations(
    time_signature: models.TimeSignatureSpec,
    probabilities: dict[str, float],
) -> None:
    """Reject configurations whose active note values cannot fill a measure exactly."""
    with pytest.raises(config.ConfigurationError, match='cannot exactly fill'):
        config.validate_fillable_measure(time_signature, probabilities)


def test_validate_fillable_measure_accepts_partially_usable_distribution() -> None:
    """Allow a distribution when at least a subset of positive-probability notes fills exactly."""
    config.validate_fillable_measure(
        models.TimeSignatureSpec(3, 4),
        {'whole': 0.5, 'quarter': 0.5},
    )


def test_validate_config_returns_frozen_copy() -> None:
    """Return an immutable validated GenerationConfig instance."""
    raw = models.GenerationConfig(
        seed=7,
        measures=4,
        time_signature=models.TimeSignatureSpec(4, 4),
        note_probabilities={'quarter': 1.0},
        chords=('Cmaj', 'F'),
        chord_style='both',
        blocked_probability=0.5,
    )
    validated = config.validate_config(raw)
    assert validated == raw
    with pytest.raises(TypeError):
        validated.note_probabilities['quarter'] = 0.2  # type: ignore[index]
