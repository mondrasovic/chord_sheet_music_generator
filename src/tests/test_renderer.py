"""Tests for MusicXML export and MuseScore PDF rendering."""

from __future__ import annotations

import pathlib
import subprocess
import xml.etree.ElementTree as ET
from unittest import mock

import music21
import pytest

from src import config, renderer


def _sample_score() -> music21.stream.Score:
    """Build a minimal valid score for renderer tests."""
    score = music21.stream.Score()
    part = music21.stream.Part()
    measure = music21.stream.Measure(number=1)
    measure.append(music21.clef.TrebleClef())
    measure.append(music21.meter.TimeSignature('4/4'))
    measure.append(music21.chord.Chord(['C4', 'E4', 'G4'], quarterLength=4.0))
    part.append(measure)
    score.append(part)
    return score


def test_render_score_to_pdf_exports_musicxml_and_invokes_musescore(tmp_path: pathlib.Path) -> None:
    """Create missing directories, export MusicXML, run MuseScore, and verify PDF output."""
    output_pdf = tmp_path / 'nested' / 'dir' / 'exercise.pdf'
    expected_musicxml = output_pdf.with_suffix('.musicxml')
    score = _sample_score()

    def fake_run(
        command: list[str],
        *,
        check: bool,
        capture_output: bool,
        text: bool,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]:
        assert command == ['custom-mscore', '-o', str(output_pdf), str(expected_musicxml)]
        assert check is True
        assert capture_output is True
        assert text is True
        assert timeout == 30
        output_pdf.write_bytes(b'%PDF-1.4 fake content')
        return subprocess.CompletedProcess(args=command, returncode=0, stdout='', stderr='')

    with mock.patch('src.renderer.subprocess.run', side_effect=fake_run) as run_mock:
        pdf_path, musicxml_path = renderer.render_score_to_pdf(
            score=score,
            output_pdf=output_pdf,
            musescore_executable='custom-mscore',
            timeout_seconds=30,
        )

    assert run_mock.call_count == 1
    assert pdf_path == output_pdf
    assert musicxml_path == expected_musicxml
    assert musicxml_path.exists()
    assert musicxml_path.stat().st_size > 0
    assert pdf_path.exists()
    assert pdf_path.stat().st_size > 0


def test_render_score_to_pdf_preserves_distinct_musicxml_name_if_suffix_matches(
    tmp_path: pathlib.Path,
) -> None:
    """Avoid overwriting the target path when the output filename already ends with .musicxml."""
    output_path = tmp_path / 'exercise.musicxml'
    score = _sample_score()

    def fake_run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        output_path.write_bytes(b'%PDF-1.4')
        return subprocess.CompletedProcess(args=command, returncode=0, stdout='', stderr='')

    with mock.patch('src.renderer.subprocess.run', side_effect=fake_run):
        pdf_path, musicxml_path = renderer.render_score_to_pdf(score=score, output_pdf=output_path)

    assert pdf_path == output_path
    assert musicxml_path != output_path
    assert musicxml_path.name == 'exercise.musicxml.musicxml'
    assert musicxml_path.exists()


@pytest.mark.parametrize(
    ('side_effect', 'expected_match'),
    [
        pytest.param(
            FileNotFoundError('not found'),
            'MuseScore executable not found',
            id='executable_not_found',
        ),
        pytest.param(
            subprocess.CalledProcessError(
                returncode=2,
                cmd=['mscore'],
                output='some info',
                stderr='conversion failed',
            ),
            'exit status 2',
            id='nonzero_exit_status',
        ),
        pytest.param(
            subprocess.TimeoutExpired(
                cmd=['mscore'],
                timeout=15,
                output='partial',
                stderr='still working',
            ),
            'timed out after 15 seconds',
            id='process_timeout',
        ),
        pytest.param(
            PermissionError('access denied'),
            'Failed to invoke MuseScore executable',
            id='os_permission_error',
        ),
    ],
)
def test_convert_musicxml_to_pdf_wraps_subprocess_errors(
    tmp_path: pathlib.Path,
    side_effect: Exception,
    expected_match: str,
) -> None:
    """Raise RenderingError with diagnostic details on MuseScore failures."""
    musicxml_path = tmp_path / 'input.musicxml'
    musicxml_path.write_text('<score-partwise/>', encoding='utf-8')
    output_pdf = tmp_path / 'output.pdf'

    with mock.patch('src.renderer.subprocess.run', side_effect=side_effect):
        with pytest.raises(renderer.RenderingError, match=expected_match) as exc_info:
            renderer.convert_musicxml_to_pdf(
                input_musicxml=musicxml_path,
                output_pdf=output_pdf,
                timeout_seconds=15,
            )
    assert exc_info.value.__cause__ is side_effect


@pytest.mark.parametrize(
    ('create_empty_pdf', 'expected_match'),
    [
        pytest.param(False, 'without producing expected PDF', id='missing_pdf'),
        pytest.param(True, 'empty PDF file', id='empty_pdf'),
    ],
)
def test_convert_musicxml_to_pdf_rejects_missing_or_empty_pdf(
    tmp_path: pathlib.Path,
    create_empty_pdf: bool,
    expected_match: str,
) -> None:
    """Treat missing or zero-byte PDF output as a rendering failure."""
    musicxml_path = tmp_path / 'input.musicxml'
    musicxml_path.write_text('<score-partwise/>', encoding='utf-8')
    output_pdf = tmp_path / 'output.pdf'

    def fake_run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        if create_empty_pdf:
            output_pdf.write_bytes(b'')
        return subprocess.CompletedProcess(args=command, returncode=0, stdout='', stderr='')

    with mock.patch('src.renderer.subprocess.run', side_effect=fake_run):
        with pytest.raises(renderer.RenderingError, match=expected_match):
            renderer.convert_musicxml_to_pdf(
                input_musicxml=musicxml_path,
                output_pdf=output_pdf,
            )


def test_export_musicxml_wraps_write_errors(tmp_path: pathlib.Path) -> None:
    """Raise RenderingError when music21 fails to export MusicXML."""
    score = _sample_score()
    output_path = tmp_path / 'score.musicxml'
    write_error = OSError('disk full')

    with mock.patch.object(score, 'write', side_effect=write_error):
        with pytest.raises(renderer.RenderingError, match='Failed to export MusicXML') as exc_info:
            renderer.export_musicxml(score, output_path)
    assert exc_info.value.__cause__ is write_error


def test_export_musicxml_supports_grand_staff_and_rests(tmp_path: pathlib.Path) -> None:
    """Export a braced grand-staff score containing rests to valid MusicXML."""
    score = music21.stream.Score()
    treble_part = music21.stream.Part(id='treble')
    treble_measure = music21.stream.Measure(number=1)
    treble_measure.append(music21.clef.TrebleClef())
    treble_measure.append(music21.meter.TimeSignature('4/4'))
    treble_measure.append(music21.chord.Chord(['C4', 'E4', 'G4'], quarterLength=2.0))
    treble_measure.append(music21.note.Rest(quarterLength=2.0))
    treble_part.append(treble_measure)

    bass_part = music21.stream.Part(id='bass')
    bass_measure = music21.stream.Measure(number=1)
    bass_measure.append(music21.clef.BassClef())
    bass_measure.append(music21.meter.TimeSignature('4/4'))
    bass_measure.append(music21.chord.Chord(['C3', 'E3', 'G3'], quarterLength=4.0))
    bass_part.append(bass_measure)

    score.insert(0, treble_part)
    score.insert(0, bass_part)
    score.insert(
        0,
        music21.layout.StaffGroup([treble_part, bass_part], symbol='brace', barTogether=True),
    )

    output_path = tmp_path / 'grand_staff.musicxml'
    exported = renderer.export_musicxml(score, output_path)
    root = ET.parse(exported).getroot()
    part_groups = root.findall('.//part-group')
    assert any(group.attrib.get('type') == 'start' for group in part_groups)
    assert any(group.findtext('group-symbol') == 'brace' for group in part_groups)
    assert root.find('.//rest') is not None
    assert len(root.findall('./part')) == 2


def test_export_musicxml_exports_answer_text_expressions_above_measure(
    tmp_path: pathlib.Path,
) -> None:
    """Export above-measure TextExpression annotations with configured font size."""
    score = _sample_score()
    measure = score.parts[0].getElementsByClass(music21.stream.Measure)[0]
    expression = music21.expressions.TextExpression('C, Gm')
    expression.placement = 'above'
    assert isinstance(expression.style, music21.style.TextStyle)
    expression.style.fontSize = config.ANSWER_FONT_SIZE
    measure.insert(0.0, expression)

    output_path = tmp_path / 'answers.musicxml'
    exported = renderer.export_musicxml(score, output_path)
    root = ET.parse(exported).getroot()
    words_elements = root.findall(".//direction[@placement='above']//words")
    matching = [elem for elem in words_elements if elem.text == 'C, Gm']
    assert len(matching) == 1
    assert matching[0].attrib.get('font-size') == str(config.ANSWER_FONT_SIZE)


def test_export_musicxml_exports_metadata_and_barline_width(tmp_path: pathlib.Path) -> None:
    """Export custom title, blank composer, and light barline width in MusicXML."""
    score = _sample_score()
    score.metadata = music21.metadata.Metadata(
        title=config.DEFAULT_SCORE_TITLE,
        composer=config.DEFAULT_SCORE_COMPOSER,
    )
    assert isinstance(score.style, music21.style.StreamStyle)
    score.style.lineWidths = [('light barline', config.LIGHT_BARLINE_WIDTH_TENTHS)]

    output_path = tmp_path / 'styled.musicxml'
    exported = renderer.export_musicxml(score, output_path)
    root = ET.parse(exported).getroot()

    assert root.findtext('./work/work-title') == config.DEFAULT_SCORE_TITLE
    assert root.findtext('./movement-title') == config.DEFAULT_SCORE_TITLE
    creator = root.find("./identification/creator[@type='composer']")
    assert creator is not None
    assert not (creator.text or '').strip()

    light_barline = root.find("./defaults/appearance/line-width[@type='light barline']")
    assert light_barline is not None
    assert float(light_barline.text or '0') == pytest.approx(config.LIGHT_BARLINE_WIDTH_TENTHS)


def test_export_musicxml_exports_non_transposing_ottava_preserving_written_octave(
    tmp_path: pathlib.Path,
) -> None:
    """Export 8va and 8vb non-transposing spanners while keeping written pitches at C4."""
    score = music21.stream.Score()
    part = music21.stream.Part()
    measure = music21.stream.Measure(number=1)
    measure.append(music21.clef.TrebleClef())
    measure.append(music21.meter.TimeSignature('4/4'))
    high_chord = music21.chord.Chord(['C4', 'E4', 'G4'], quarterLength=2.0)
    low_chord = music21.chord.Chord(['C4', 'E4', 'G4'], quarterLength=2.0)
    measure.append(high_chord)
    measure.append(low_chord)
    part.append(measure)
    part.insert(
        0,
        music21.spanner.Ottava(high_chord, type='8va', transposing=False, placement='above'),
    )
    part.insert(
        0,
        music21.spanner.Ottava(low_chord, type='8vb', transposing=False, placement='below'),
    )
    score.append(part)

    output_path = tmp_path / 'ottava.musicxml'
    exported = renderer.export_musicxml(score, output_path)
    root = ET.parse(exported).getroot()

    octaves = [elem.text for elem in root.findall('.//note/pitch/octave')]
    assert octaves == ['4', '4', '4', '4', '4', '4']

    above_shifts = [
        (elem.attrib.get('type'), elem.attrib.get('size'))
        for elem in root.findall(".//direction[@placement='above']//octave-shift")
    ]
    below_shifts = [
        (elem.attrib.get('type'), elem.attrib.get('size'))
        for elem in root.findall(".//direction[@placement='below']//octave-shift")
    ]
    assert ('down', '8') in above_shifts
    assert ('up', '8') in below_shifts
