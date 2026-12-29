"""Immutable data models for exercise generation configuration."""

from __future__ import annotations

import dataclasses
import types
from collections.abc import Mapping


@dataclasses.dataclass(frozen=True)
class TimeSignatureSpec:
    """Represent a musical time signature with numerator and denominator.

    Attributes
    ----------
    numerator
        Number of beats per measure.
    denominator
        Note value representing one beat.
    """

    numerator: int
    denominator: int

    @property
    def quarter_length(self) -> float:
        """Return the exact measure duration in quarter-note lengths."""
        return (self.numerator * 4) / self.denominator

    @property
    def duration_units(self) -> int:
        """Return the measure duration in integer half-quarter-length units.

        Only denominators that divide 8 evenly (2, 4, and 8) are supported,
        so this calculation is exact with integer arithmetic.
        """
        if self.denominator <= 0 or 8 % self.denominator != 0:
            raise ValueError(f"Unsupported time signature denominator: {self.denominator}.")
        return self.numerator * (8 // self.denominator)

    def __str__(self) -> str:
        """Format the time signature as ``numerator/denominator``."""
        return f'{self.numerator}/{self.denominator}'


@dataclasses.dataclass(frozen=True)
class MeasureSlot:
    """Represent a single rhythmic slot within a measure.

    Attributes
    ----------
    duration_units
        Slot duration in integer half-quarter-length (eighth-note) units.
    is_rest
        ``True`` if the slot is a filler rest rather than a chord/note event.
    """

    duration_units: int
    is_rest: bool = False


@dataclasses.dataclass(frozen=True)
class GenerationConfig:
    """Store validated parameters required to generate an exercise score.

    Attributes
    ----------
    seed
        Seed used to initialize the local random number generator.
    measures
        Number of measures to generate.
    time_signature
        Time signature applied to the generated score.
    note_probabilities
        Mapping of note type names to their configured selection probabilities.
    chords
        Ordered tuple of selected chord names available for random sampling.
    chord_style
        Chord rendering style: ``'blocked'``, ``'broken'``, or ``'both'``.
    blocked_probability
        Probability of selecting a blocked chord when ``chord_style`` is ``'both'``.
    clef
        Clef selection: ``'treble'``, ``'bass'``, or ``'both'`` (grand staff).
    inversions
        Whether to choose a random close-position inversion per chord group.
    octave_shift
        Fixed whole-octave shift applied via ``8va``/``8vb`` ottava markings
        (between ``-1`` and ``1`` inclusive) when ``octave_shift_mode`` is ``'fixed'``.
    octave_shift_mode
        Octave-shift regime: ``'fixed'`` or ``'random'``. In ``'random'`` mode,
        shifts are sampled uniformly per chord group from ``(-1, 0, 1)``.
    show_answers
        Whether to print chord-name text annotations above each measure.
    """

    seed: int
    measures: int
    time_signature: TimeSignatureSpec
    note_probabilities: Mapping[str, float]
    chords: tuple[str, ...]
    chord_style: str
    blocked_probability: float
    clef: str = 'treble'
    inversions: bool = False
    octave_shift: int = 0
    octave_shift_mode: str = 'fixed'
    show_answers: bool = False

    def __post_init__(self) -> None:
        """Freeze the probability mapping to prevent post-construction mutation."""
        object.__setattr__(
            self,
            'note_probabilities',
            types.MappingProxyType(dict(self.note_probabilities)),
        )
