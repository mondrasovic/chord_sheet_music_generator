"""Command-line argument parsing for the chord exercise generator."""

from __future__ import annotations

import argparse
import pathlib
from collections.abc import Sequence

from src import config, models


def format_default_note_probabilities() -> str:
    """Format the default note probabilities as a CLI argument string."""
    return ','.join(
        f'{note_type}={probability}'
        for note_type, probability in config.DEFAULT_NOTE_PROBABILITIES.items()
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser.

    Returns
    -------
    Configured parser supporting exercise generation options.
    """
    available_chords = ', '.join(config.CHORD_DEFINITIONS)
    default_probabilities = format_default_note_probabilities()

    parser = argparse.ArgumentParser(
        description=("Generate printable piano chord recognition exercises as PDF sheet music."),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        '-o',
        '--output',
        type=pathlib.Path,
        default=config.DEFAULT_OUTPUT_PATH,
        help="Output PDF file path. The intermediate MusicXML file is saved next to it.",
    )
    parser.add_argument(
        '--seed',
        type=int,
        default=None,
        help=(
            "Optional integer seed for reproducible generation. "
            "If omitted, a random seed is generated and printed."
        ),
    )
    parser.add_argument(
        '-n',
        '--measures',
        type=int,
        default=config.DEFAULT_MEASURES,
        help="Number of measures to generate (must be a positive integer).",
    )
    parser.add_argument(
        '-t',
        '--time-signature',
        type=str,
        default=config.DEFAULT_TIME_SIGNATURE,
        help="Time signature in NUMERATOR/DENOMINATOR format (denominators: 2, 4, 8).",
    )
    parser.add_argument(
        '-c',
        '--chords',
        nargs='+',
        required=True,
        help=f"One or more chord names to sample from. Available: {available_chords}.",
    )
    parser.add_argument(
        '--note-probabilities',
        type=str,
        default=default_probabilities,
        help=(
            "Comma-separated NOTE=PROBABILITY pairs (supported notes: "
            "whole, half, quarter, eighth; probabilities must sum to 1.0)."
        ),
    )
    parser.add_argument(
        '--chord-style',
        choices=config.SUPPORTED_CHORD_STYLES,
        default=config.DEFAULT_CHORD_STYLE,
        help="Whether to generate blocked chords, broken chords, or both.",
    )
    parser.add_argument(
        '--blocked-probability',
        type=float,
        default=config.DEFAULT_BLOCKED_PROBABILITY,
        help=(
            "Probability of selecting a blocked chord when --chord-style is 'both' "
            "(between 0.0 and 1.0 inclusive)."
        ),
    )
    parser.add_argument(
        '--clef',
        choices=config.SUPPORTED_CLEFS,
        default=config.DEFAULT_CLEF,
        help=(
            "Clef staff to generate: treble, bass, or both (grand staff with "
            "independent chords and rhythms per staff)."
        ),
    )
    parser.add_argument(
        '--inversions',
        action='store_true',
        default=config.DEFAULT_INVERSIONS,
        help="Randomly select close-position chord inversions (disabled by default).",
    )
    parser.add_argument(
        '--octave-shift',
        type=int,
        default=config.DEFAULT_OCTAVE_SHIFT,
        help=(
            "Optional fixed whole-octave shift rendered with 8va/8vb markings "
            f"between {config.MIN_OCTAVE_SHIFT} and {config.MAX_OCTAVE_SHIFT} inclusive "
            "(used when --octave-shift-mode is 'fixed')."
        ),
    )
    parser.add_argument(
        '--octave-shift-mode',
        choices=config.SUPPORTED_OCTAVE_SHIFT_MODES,
        default=config.DEFAULT_OCTAVE_SHIFT_MODE,
        help=(
            "Octave-shift mode: 'fixed' uses --octave-shift, while 'random' samples "
            "uniformly from -1, 0, and 1 per chord group (no --octave-shift needed)."
        ),
    )
    parser.add_argument(
        '--show-answers',
        action='store_true',
        default=config.DEFAULT_SHOW_ANSWERS,
        help=(
            "Print plain chord-name text annotations above each measure " "(disabled by default)."
        ),
    )
    parser.add_argument(
        '--musescore',
        type=str,
        default=config.DEFAULT_MUSESCORE_EXECUTABLE,
        help="MuseScore executable name on PATH or absolute path to the executable.",
    )
    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    Parameters
    ----------
    argv
        Optional argument sequence. When omitted, ``sys.argv`` is used.

    Returns
    -------
    Parsed command-line namespace.
    """
    parser = build_parser()
    return parser.parse_args(argv)


def build_generation_config(
    args: argparse.Namespace,
    resolved_seed: int,
) -> models.GenerationConfig:
    """Convert parsed CLI arguments into a validated generation configuration.

    Parameters
    ----------
    args
        Parsed command-line arguments returned by :func:`parse_args`.
    resolved_seed
        Seed value to use for deterministic score generation.

    Returns
    -------
    Validated immutable configuration object.
    """
    time_signature = config.parse_time_signature(args.time_signature)
    note_probabilities = config.parse_note_probabilities(args.note_probabilities)
    generation_config = models.GenerationConfig(
        seed=resolved_seed,
        measures=args.measures,
        time_signature=time_signature,
        note_probabilities=note_probabilities,
        chords=tuple(args.chords),
        chord_style=args.chord_style,
        blocked_probability=args.blocked_probability,
        clef=args.clef,
        inversions=args.inversions,
        octave_shift=args.octave_shift,
        octave_shift_mode=args.octave_shift_mode,
        show_answers=args.show_answers,
    )
    return config.validate_config(generation_config)
