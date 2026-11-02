"""Read-only DOCX structure inspection for planning; not a production parser.

Preserves paragraph order, text, native math XML, table cells and media refs.
Does not execute macros, code samples, links, or any document instructions.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import io
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from lxml import etree as ET
from PIL import Image

NS = {
    'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
    'm': 'http://schemas.openxmlformats.org/officeDocument/2006/math',
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'wp': 'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'v': 'urn:schemas-microsoft-com:vml',
    'rel': 'http://schemas.openxmlformats.org/package/2006/relationships',
}


def inspect(source: Path, output: Path) -> dict:
    source_bytes = source.read_bytes()
    digest = hashlib.sha256(source_bytes).hexdigest()
    output.mkdir(parents=True, exist_ok=True)
    parser = ET.XMLParser(resolve_entities=False, no_network=True)
    with ZipFile(io.BytesIO(source_bytes)) as archive:
        # Do not extract paths supplied by the archive.
        if sum(x.file_size for x in archive.infolist()) > 150_000_000:
            raise ValueError('Inspection exceeds 150 MB uncompressed size limit')
        def xml(name):
            return ET.fromstring(archive.read(name), parser)
        doc = xml('word/document.xml')
        body = doc.find('w:body', NS)
        styles = {}
        for s in xml('word/styles.xml').findall('w:style', NS):
            name = s.find('w:name', NS)
            outline = s.find('w:pPr/w:outlineLvl', NS)
            styles[s.get(f'{{{NS["w"]}}}styleId')] = {
                'name': name.get(f'{{{NS["w"]}}}val') if name is not None else '',
                'outline_level': int(outline.get(f'{{{NS["w"]}}}val')) if outline is not None else None,
            }
        rels = {}
        for rel in xml('word/_rels/document.xml.rels'):
            rels[rel.get('Id')] = {'target': rel.get('Target'), 'type': rel.get('Type').split('/')[-1], 'external': rel.get('TargetMode') == 'External'}
        paragraphs = doc.findall('.//w:p', NS)
        paragraph_ids = {id(p): i for i, p in enumerate(paragraphs, 1)}
        style_counts = Counter()
        candidate_headings = []
        formula_texts = []
        all_text = []
        warnings = []
        def text(node):
            tokens = node.xpath('.//w:t | .//m:t | .//w:tab | .//w:br', namespaces=NS)
            return ''.join('\t' if ET.QName(t).localname == 'tab' else '\n' if ET.QName(t).localname == 'br' else (t.text or '') for t in tokens)
        def paragraph(p):
            index = paragraph_ids[id(p)]
            st = p.find('w:pPr/w:pStyle', NS)
            sid = st.get(f'{{{NS["w"]}}}val') if st is not None else 'Normal'
            style_counts[sid] += 1
            plain = text(p)
            all_text.append(plain)
            math = p.findall('.//m:oMath', NS)
            formula_texts.extend(text(m) for m in math)
            refs = p.xpath('.//a:blip/@r:embed | .//v:imagedata/@r:id', namespaces=NS)
            explicit_level = p.find('w:pPr/w:outlineLvl', NS)
            level = int(explicit_level.get(f'{{{NS["w"]}}}val')) if explicit_level is not None else styles.get(sid, {}).get('outline_level')
            is_heading = level is not None and level < 9
            if is_heading or re.match(r'^(第[\d一二三四五六七八九十]+章|6\.\d+(?:\.\d+)*\s)', plain):
                candidate_headings.append({'paragraph_index': index, 'style': sid, 'outline_level': level, 'text': plain, 'recognition': 'style' if is_heading else 'text_pattern'})
            return {
                'type': 'paragraph', 'source_anchor': f'{digest[:12]}:p{index}',
                'paragraph_index': index, 'style_id': sid, 'style_name': styles.get(sid, {}).get('name', sid),
                'outline_level': level, 'text': plain,
                'image_refs': [{'relationship_id': r, **rels.get(r, {})} for r in refs],
                'native_math': [{'linear_text_not_rendering': text(m), 'omml': ET.tostring(m, encoding='unicode')} for m in math],
                'numbering': p.find('w:pPr/w:numPr', NS) is not None,
            }
        tables = []
        blocks = []
        contents_controls = []
        for child in body:
            kind = ET.QName(child).localname
            if kind == 'p':
                blocks.append(paragraph(child))
            elif kind == 'tbl':
                rows = []
                for row in child.findall('w:tr', NS):
                    cells = []
                    for cell in row.findall('w:tc', NS):
                        span = cell.find('w:tcPr/w:gridSpan', NS)
                        vmerge = cell.find('w:tcPr/w:vMerge', NS)
                        cells.append({
                            'text': '\n'.join(text(p) for p in cell.findall('w:p', NS)),
                            'grid_span': int(span.get(f'{{{NS["w"]}}}val')) if span is not None else 1,
                            'vmerge': vmerge.get(f'{{{NS["w"]}}}val', 'continue') if vmerge is not None else None,
                            'paragraphs': [paragraph(p) for p in cell.findall('w:p', NS)],
                        })
                    rows.append(cells)
                table = {'type': 'table', 'source_anchor': f'{digest[:12]}:table{len(tables)+1}', 'rows': rows}
                tables.append(table)
                blocks.append(table)
            elif kind == 'sdt':
                gallery = child.find('w:sdtPr/w:docPartObj/w:docPartGallery', NS)
                if gallery is not None and gallery.get(f'{{{NS["w"]}}}val') == 'Table of Contents':
                    # Cached TOC text/page numbers are not body headings or verified pages.
                    contents_controls.append({
                        'type': 'table_of_contents',
                        'paragraphs': [
                            {'source_anchor': f'{digest[:12]}:p{paragraph_ids[id(p)]}',
                             'paragraph_index': paragraph_ids[id(p)], 'text': text(p)}
                            for p in child.findall('.//w:p', NS)
                        ],
                        'page_numbers_verified': False,
                    })
                else:
                    warnings.append('Non-TOC content control needs additional extraction handling')
            elif kind not in ('sectPr', 'bookmarkStart', 'bookmarkEnd'):
                warnings.append(f'Unsupported top-level container: {kind}')
        media = []
        for item in archive.namelist():
            if item.startswith('word/media/') and not item.endswith('/'):
                raw = archive.read(item)
                entry = {'path': item, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
                try:
                    im = Image.open(io.BytesIO(raw))
                    entry.update({'format': im.format, 'width': im.width, 'height': im.height})
                except Exception:
                    entry['format'] = 'non-raster-or-unrecognized'
                media.append(entry)
        props = {}
        if 'docProps/app.xml' in archive.namelist():
            for el in xml('docProps/app.xml'):
                if ET.QName(el).localname in ('Pages', 'Words', 'Characters', 'CharactersWithSpaces', 'Paragraphs'):
                    props[ET.QName(el).localname] = el.text
        full_text = '\n'.join(all_text)
        summary = {
            'filename': source.name, 'source_sha256': digest, 'file_bytes': len(source_bytes),
            'main_document_paragraphs': len(paragraphs),
            'extracted_paragraphs': sum(style_counts.values()),
            'toc_paragraphs_preserved_separately': sum(len(c['paragraphs']) for c in contents_controls),
            'toc_excluded_from_content_statistics': True,
            'nonempty_extracted_paragraphs': sum(bool(x.strip()) for x in all_text),
            'non_whitespace_extracted_characters': len(re.sub(r'\s', '', full_text)),
            'chinese_character_count': len(re.findall(r'[\u4e00-\u9fff]', full_text)),
            'top_level_tables': len(tables), 'all_xml_tables': len(doc.findall('.//w:tbl', NS)),
            'table_dimensions': [{'rows': len(t['rows']), 'max_xml_cells': max((len(r) for r in t['rows']), default=0)} for t in tables],
            'media_files': len(media), 'image_placements': len(doc.findall('.//a:blip', NS)) + len(doc.findall('.//v:imagedata', NS)),
            'native_math_objects': len(doc.findall('.//m:oMath', NS)),
            'display_math_containers': len(doc.findall('.//m:oMathPara', NS)),
            'ole_objects': len(doc.xpath('//*[local-name()="OLEObject"]')),
            'tracked_insertions': len(doc.findall('.//w:ins', NS)), 'tracked_deletions': len(doc.findall('.//w:del', NS)),
            'text_boxes': len(doc.findall('.//w:txbxContent', NS)),
            'embedded_files': [n for n in archive.namelist() if n.startswith('word/embeddings/')],
            'cached_word_properties_not_verified_page_count': props,
            'paragraph_styles': dict(style_counts), 'headings': candidate_headings,
            'formula_text_examples_not_renderings': formula_texts[:12],
            'external_relationships_count': sum(r['external'] for r in rels.values()),
            'warnings': warnings,
        }
        if summary['text_boxes'] or summary['all_xml_tables'] != len(tables):
            warnings.append('Nested tables or text boxes need additional production extraction handling')
        summary['unaccounted_paragraphs'] = len(paragraphs) - summary['extracted_paragraphs'] - summary['toc_paragraphs_preserved_separately']
        if summary['unaccounted_paragraphs']:
            warnings.append('Some paragraphs require additional extraction handling; inspect unaccounted_paragraphs')
        data = {'schema_version': 1, 'purpose': 'local_structure_inspection_only', 'summary': summary, 'media': media, 'contents_controls': contents_controls, 'blocks': blocks}
        (output/'structure.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        (output/'extracted-text.txt').write_text(full_text, encoding='utf-8')
        (output/'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
        # Small contact sheet to inspect whether media contain formulas or charts.
        thumbs = []
        for item in media:
            try:
                im = Image.open(io.BytesIO(archive.read(item['path']))).convert('RGB')
                im.thumbnail((350, 230))
                thumbs.append((item['path'], im))
            except Exception:
                pass
        if thumbs:
            from PIL import ImageDraw, ImageFont
            cols = 3
            sheet = Image.new('RGB', (cols*380, ((len(thumbs)+cols-1)//cols)*270), 'white')
            draw = ImageDraw.Draw(sheet)
            for i,(name,im) in enumerate(thumbs):
                x,y = (i%cols)*380, (i//cols)*270
                draw.text((x+10,y+7),name,fill='black')
                sheet.paste(im,(x+10,y+30))
            sheet.save(output/'media-contact-sheet.png')
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest, 'Source changed during inspection'
    return summary


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    arg = argparse.ArgumentParser()
    arg.add_argument('source', type=Path)
    arg.add_argument('--output', type=Path, required=True)
    args = arg.parse_args()
    print(json.dumps(inspect(args.source, args.output), ensure_ascii=False, indent=2))
