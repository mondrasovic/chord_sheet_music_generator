"""MusicXML export and MuseScore-based PDF rendering."""

from __future__ import annotations

import pathlib
import subprocess

import music21

from src import config

DEFAULT_RENDER_TIMEOUT_SECONDS: int = 60


class RenderingError(RuntimeError):
    """Raised when MusicXML export or PDF conversion fails."""


def _derive_musicxml_path(output_pdf: pathlib.Path) -> pathlib.Path:
    """Return the intermediate MusicXML path placed next to the target PDF."""
    candidate = output_pdf.with_suffix('.musicxml')
    if candidate == output_pdf:
        return output_pdf.with_name(f'{output_pdf.name}.musicxml')
    return candidate


def _format_process_diagnostics(stdout: str | None, stderr: str | None) -> str:
    """Format captured subprocess output for diagnostic error messages."""
    parts: list[str] = []
    if stdout and stdout.strip():
        parts.append(f"stdout: {stdout.strip()}")
    if stderr and stderr.strip():
        parts.append(f"stderr: {stderr.strip()}")
    return '; '.join(parts)


def export_musicxml(
    score: music21.stream.Score,
    output_path: pathlib.Path,
) -> pathlib.Path:
    """Write a ``music21`` score to a MusicXML file.

    Parameters
    ----------
    score
        Score object to export.
    output_path
        Destination path for the MusicXML file.

    Returns
    -------
    Path to the exported MusicXML file.
    """
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        score.write('musicxml', fp=str(output_path))
    except (music21.exceptions21.Music21Exception, OSError) as exc:
        raise RenderingError(f"Failed to export MusicXML to {output_path}: {exc}") from exc

    if not output_path.exists() or output_path.stat().st_size == 0:
        raise RenderingError(f"MusicXML export did not produce a non-empty file: {output_path}.")
    return output_path


def convert_musicxml_to_pdf(
    input_musicxml: pathlib.Path,
    output_pdf: pathlib.Path,
    musescore_executable: str = config.DEFAULT_MUSESCORE_EXECUTABLE,
    timeout_seconds: int = DEFAULT_RENDER_TIMEOUT_SECONDS,
) -> pathlib.Path:
    """Convert a MusicXML file into a PDF using the external MuseScore executable.

    Parameters
    ----------
    input_musicxml
        Path to the source MusicXML file.
    output_pdf
        Destination path for the generated PDF file.
    musescore_executable
        Executable name on ``PATH`` or absolute path to MuseScore.
    timeout_seconds
        Maximum number of seconds to wait for MuseScore to exit.

    Returns
    -------
    Path to the generated PDF file.
    """
    try:
        output_pdf.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise RenderingError(f"Failed to create output directory for {output_pdf}: {exc}") from exc

    command = [musescore_executable, '-o', str(output_pdf), str(input_musicxml)]
    try:
        subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except FileNotFoundError as exc:
        raise RenderingError(
            f"MuseScore executable not found: {musescore_executable!r}. "
            "Ensure MuseScore is installed and available on PATH or pass --musescore."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout if isinstance(exc.stdout, str) else None
        stderr = exc.stderr if isinstance(exc.stderr, str) else None
        details = _format_process_diagnostics(stdout, stderr)
        message = (
            f"MuseScore timed out after {timeout_seconds} seconds while rendering {output_pdf}."
        )
        if details:
            message = f"{message} ({details})"
        raise RenderingError(message) from exc
    except subprocess.CalledProcessError as exc:
        details = _format_process_diagnostics(exc.stdout, exc.stderr)
        message = (
            f"MuseScore failed with exit status {exc.returncode} while rendering {output_pdf}."
        )
        if details:
            message = f"{message} ({details})"
        raise RenderingError(message) from exc
    except OSError as exc:
        raise RenderingError(
            f"Failed to invoke MuseScore executable {musescore_executable!r}: {exc}"
        ) from exc

    if not output_pdf.exists():
        raise RenderingError(
            f"MuseScore completed without producing expected PDF file: {output_pdf}."
        )
    if output_pdf.stat().st_size == 0:
        raise RenderingError(f"MuseScore produced an empty PDF file: {output_pdf}.")
    return output_pdf


def render_score_to_pdf(
    score: music21.stream.Score,
    output_pdf: pathlib.Path,
    musescore_executable: str = config.DEFAULT_MUSESCORE_EXECUTABLE,
    timeout_seconds: int = DEFAULT_RENDER_TIMEOUT_SECONDS,
) -> tuple[pathlib.Path, pathlib.Path]:
    """Export a score to MusicXML and render it to PDF via MuseScore.

    The intermediate MusicXML file is preserved alongside the PDF to aid
    inspection and debugging.

    Parameters
    ----------
    score
        Score object to export and render.
    output_pdf
        Destination path for the PDF output.
    musescore_executable
        Executable name on ``PATH`` or absolute path to MuseScore.
    timeout_seconds
        Maximum number of seconds to wait for MuseScore to exit.

    Returns
    -------
    Tuple containing ``(output_pdf, musicxml_path)``.
    """
    musicxml_path = _derive_musicxml_path(output_pdf)
    export_musicxml(score, musicxml_path)
    convert_musicxml_to_pdf(
        input_musicxml=musicxml_path,
        output_pdf=output_pdf,
        musescore_executable=musescore_executable,
        timeout_seconds=timeout_seconds,
    )
    return output_pdf, musicxml_path
