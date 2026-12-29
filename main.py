"""Application entry point for generating piano chord recognition exercises."""

from __future__ import annotations

import random
import sys
from collections.abc import Sequence

from src import cli, config, generator, renderer


def resolve_seed(seed: int | None) -> int:
    """Resolve an optional seed into a concrete integer seed.

    Parameters
    ----------
    seed
        User-supplied seed, or ``None`` to generate one securely.

    Returns
    -------
    Resolved integer seed suitable for initializing ``random.Random``.
    """
    if seed is not None:
        return seed
    return random.SystemRandom().randint(0, 2**32 - 1)


def main(argv: Sequence[str] | None = None) -> None:
    """Parse CLI arguments, generate an exercise score, and render it to PDF.

    Parameters
    ----------
    argv
        Optional argument sequence passed to the CLI parser.
    """
    args = cli.parse_args(argv)
    resolved_seed = resolve_seed(args.seed)

    try:
        generation_config = cli.build_generation_config(args, resolved_seed)
        score = generator.generate_score(generation_config)
        pdf_path, musicxml_path = renderer.render_score_to_pdf(
            score=score,
            output_pdf=args.output,
            musescore_executable=args.musescore,
        )
    except (config.ConfigurationError, renderer.RenderingError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    if args.seed is None:
        print(f"Generated seed: {resolved_seed}")
    print(f"MusicXML saved to: {musicxml_path}")
    print(f"PDF saved to: {pdf_path}")


if __name__ == '__main__':
    main()
