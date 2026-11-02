"""Render actual synthetic PDF pages without Word, model APIs or production data."""
import json
import os
from pathlib import Path
import subprocess
import sys

from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def test_pdf_pages_render_as_images_and_keep_page_text(tmp_path):
    writer = PdfWriter()
    for label in ('Bayes synthetic page one', 'Bayes synthetic page two'):
        page = writer.add_blank_page(width=400, height=280)
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
            NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):
            DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
        stream = DecodedStreamObject()
        stream.set_data(f'BT /F1 20 Tf 40 180 Td ({label}) Tj ET'.encode('ascii'))
        page[NameObject('/Contents')] = writer._add_object(stream)
    source = tmp_path / 'sample.pdf'
    writer.write(source)
    script = Path(__file__).resolve().parents[2] / 'tools/dsh/word_authoring/render_pages.py'
    output = tmp_path / 'rendered'
    result = subprocess.run([sys.executable, '-B', str(script), str(tmp_path), str(source), str(output)],
                            capture_output=True, text=True, encoding='utf-8', timeout=30,
                            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report['rendered'] is True
    assert [page['page'] for page in report['pages']] == [1, 2]
    assert 'Bayes synthetic page one' in report['pages'][0]['text']
    assert 'Bayes synthetic page two' in report['pages'][1]['text']
    for page in report['pages']:
        path = Path(page['image'])
        assert path.parent == output
        with Image.open(path) as image:
            assert image.size == (520, 364)
            assert image.convert('L').getextrema()[0] < 128
