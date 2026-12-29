"""Tests for command-line argument parsing and application orchestration."""

from __future__ import annotations

import pathlib
from unittest import mock

import pytest

import main as app_main
from src import cli, config, renderer


def test_help_displays_expected_options(capsys: pytest.CaptureFixture[str]) -> None:
    """Verify --help exits cleanly and documents CLI options."""
    with pytest.raises(SystemExit) as exc_info:
        cli.parse_args(['--help'])
    assert exc_info.value.code == 0

    help_text = capsys.readouterr().out
    for option in [
        '--output',
        '--seed',
        '--measures',
        '--time-signature',
        '--chords',
        '--note-probabilities',
        '--chord-style',
        '--blocked-probability',
        '--clef',
        '--inversions',
        '--octave-shift',
        '--octave-shift-mode',
        '--show-answers',
        '--musescore',
    ]:
        assert option in help_text


def test_parse_args_accepts_full_argument_set() -> None:
    """Parse all supported CLI arguments into the expected types."""
    args = cli.parse_args(
        [
            '--output',
            'out/test.pdf',
            '--seed',
            '42',
            '--measures',
            '12',
            '--time-signature',
            '3/4',
            '--chords',
            'Cmaj',
            'Cmin',
            'F',
            '--note-probabilities',
            'half=0.5,quarter=0.5',
            '--chord-style',
            'both',
            '--blocked-probability',
            '0.6',
            '--clef',
            'both',
            '--inversions',
            '--octave-shift',
            '-1',
            '--octave-shift-mode',
            'fixed',
            '--show-answers',
            '--musescore',
            '/usr/bin/mscore',
        ]
    )

    assert args.output == pathlib.Path('out/test.pdf')
    assert args.seed == 42
    assert args.measures == 12
    assert args.time_signature == '3/4'
    assert args.chords == ['Cmaj', 'Cmin', 'F']
    assert args.note_probabilities == 'half=0.5,quarter=0.5'
    assert args.chord_style == 'both'
    assert args.blocked_probability == pytest.approx(0.6)
    assert args.clef == 'both'
    assert args.inversions is True
    assert args.octave_shift == -1
    assert args.octave_shift_mode == 'fixed'
    assert args.show_answers is True
    assert args.musescore == '/usr/bin/mscore'

    built = cli.build_generation_config(args, resolved_seed=42)
    assert built.seed == 42
    assert built.measures == 12
    assert str(built.time_signature) == '3/4'
    assert dict(built.note_probabilities) == {'half': 0.5, 'quarter': 0.5}
    assert built.chords == ('Cmaj', 'Cmin', 'F')
    assert built.chord_style == 'both'
    assert built.blocked_probability == pytest.approx(0.6)
    assert built.clef == 'both'
    assert built.inversions is True
    assert built.octave_shift == -1
    assert built.octave_shift_mode == 'fixed'
    assert built.show_answers is True


def test_parse_args_accepts_equals_negative_octave_shift() -> None:
    """Support --octave-shift=-1 syntax for negative shifts."""
    args = cli.parse_args(['--chords', 'Cmaj', '--octave-shift=-1'])
    assert args.octave_shift == -1


def test_parse_args_applies_defaults_and_short_aliases() -> None:
    """Populate defaults when optional flags are omitted and accept short aliases."""
    args = cli.parse_args(['-c', 'Cmaj', '-o', 'custom.pdf', '-n', '4', '-t', '6/8'])
    assert args.output == pathlib.Path('custom.pdf')
    assert args.seed is None
    assert args.measures == 4
    assert args.time_signature == '6/8'
    assert args.chords == ['Cmaj']
    assert args.chord_style == config.DEFAULT_CHORD_STYLE
    assert args.blocked_probability == pytest.approx(config.DEFAULT_BLOCKED_PROBABILITY)
    assert args.clef == config.DEFAULT_CLEF
    assert args.inversions is config.DEFAULT_INVERSIONS
    assert args.octave_shift == config.DEFAULT_OCTAVE_SHIFT
    assert args.octave_shift_mode == config.DEFAULT_OCTAVE_SHIFT_MODE
    assert args.show_answers is config.DEFAULT_SHOW_ANSWERS
    assert args.musescore == config.DEFAULT_MUSESCORE_EXECUTABLE


@pytest.mark.parametrize(
    'argv',
    [
        pytest.param([], id='missing_required_chords'),
        pytest.param(['--chords'], id='empty_chords_flag'),
        pytest.param(['--chords', 'Cmaj', '--chord-style', 'invalid'], id='invalid_chord_style'),
        pytest.param(['--chords', 'Cmaj', '--clef', 'alto'], id='invalid_clef'),
        pytest.param(
            ['--chords', 'Cmaj', '--octave-shift', 'half'],
            id='non_integer_octave_shift',
        ),
        pytest.param(
            ['--chords', 'Cmaj', '--octave-shift-mode', 'invalid'],
            id='invalid_octave_shift_mode',
        ),
        pytest.param(['--chords', 'Cmaj', '--measures', 'abc'], id='non_integer_measures'),
        pytest.param(['--chords', 'Cmaj', '--seed', 'xyz'], id='non_integer_seed'),
        pytest.param(
            ['--chords', 'Cmaj', '--blocked-probability', 'notfloat'],
            id='non_float_blocked_probability',
        ),
    ],
)
def test_parse_args_rejects_malformed_cli_arguments(argv: list[str]) -> None:
    """Exit with status 2 for invalid argparse syntax or choices."""
    with pytest.raises(SystemExit) as exc_info:
        cli.parse_args(argv)
    assert exc_info.value.code == 2


def test_main_prints_generated_seed_when_omitted(
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Generate and print a reproducible seed when the user omits --seed."""
    output_pdf = tmp_path / 'exercise.pdf'
    musicxml_path = tmp_path / 'exercise.musicxml'

    with mock.patch(
        'src.renderer.render_score_to_pdf',
        return_value=(output_pdf, musicxml_path),
    ) as render_mock:
        app_main.main(['--output', str(output_pdf), '--chords', 'Cmaj', 'Gmaj'])

    assert render_mock.call_count == 1
    stdout = capsys.readouterr().out
    assert 'Generated seed:' in stdout
    assert str(output_pdf) in stdout
    assert str(musicxml_path) in stdout


@pytest.mark.parametrize(
    ('argv', 'expected_error'),
    [
        pytest.param(
            ['--chords', 'Cmaj', '--time-signature', '4/3'],
            'Unsupported time signature denominator',
            id='invalid_time_signature',
        ),
        pytest.param(
            ['--chords', 'Cmaj', '--note-probabilities', 'quarter=0.8'],
            'sum to 1.0',
            id='invalid_note_probabilities',
        ),
        pytest.param(
            ['--chords', 'UnknownChord'],
            'Unsupported chord',
            id='unknown_chord',
        ),
        pytest.param(
            ['--chords', 'Cmaj', '--octave-shift', '2'],
            'Octave shift must be between -1 and 1',
            id='octave_shift_too_high',
        ),
        pytest.param(
            ['--chords', 'Cmaj', '--octave-shift', '-2'],
            'Octave shift must be between -1 and 1',
            id='octave_shift_too_low',
        ),
        pytest.param(
            ['--chords', 'Cmaj', '--octave-shift', '1', '--octave-shift-mode', 'random'],
            "when --octave-shift-mode is 'random'",
            id='nonzero_octave_shift_with_random_mode',
        ),
    ],
)
def test_main_reports_configuration_errors_cleanly(
    argv: list[str],
    expected_error: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Exit with status 1 and a clear stderr message on configuration errors."""
    with pytest.raises(SystemExit) as exc_info:
        app_main.main(argv)
    assert exc_info.value.code == 1
    stderr = capsys.readouterr().err
    assert stderr.startswith('Error:')
    assert expected_error in stderr


def test_main_reports_rendering_errors_cleanly(
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Exit with status 1 and a clear stderr message on rendering errors."""
    output_pdf = tmp_path / 'exercise.pdf'
    with mock.patch(
        'src.renderer.render_score_to_pdf',
        side_effect=renderer.RenderingError('MuseScore executable not found'),
    ):
        with pytest.raises(SystemExit) as exc_info:
            app_main.main(['--output', str(output_pdf), '--seed', '1', '--chords', 'Cmaj'])
    assert exc_info.value.code == 1
    stderr = capsys.readouterr().err
    assert stderr.startswith('Error:')
    assert 'MuseScore executable not found' in stderr
