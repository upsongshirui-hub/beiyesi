"""Test work viewers with generated files, including non-UTF8 tables and a two-sheet workbook."""
from io import BytesIO
import json
from zipfile import ZipFile

from docx import Document
from openpyxl import Workbook
from lxml import html
from app.work_viewers import preview_file, notebook_chart


def body(path,data,sheet=''):
    result=preview_file(path,data,sheet); assert result.status_code==200
    assert 'allow-same-origin' not in result.headers['content-security-policy']
    return html.fromstring(result.body.decode())


def test_csv_and_code():
    tree=body('数据.csv',('地名,值\r\n'+''.join('扬州,1\r\n' for _ in range(510))).encode('gbk'))
    assert len(tree.xpath('//tr'))==500 and '共 511 行' in tree.text_content() and '扬州' in tree.text_content()
    assert body('实验.py',b'print(123)') .xpath('//span[@class="nb"]')
    assert '前 1 MiB' in body('说明.txt',b'x'*(1+1024*1024)).text_content()


def test_two_worksheets_docx_and_markdown():
    b=BytesIO();wb=Workbook();wb.active.title='明细';wb.active.append(['甲']);wb.create_sheet('汇总').append(['乙']);wb.save(b)
    tree=body('工作簿.xlsx',b.getvalue(),'汇总');assert '乙' in tree.text_content() and '甲' not in tree.text_content() and len(tree.xpath('//nav/a'))==2
    b=BytesIO();doc=Document();doc.add_heading('指导资料');doc.add_paragraph('公式由学生解释');doc.save(b)
    assert body('指导书.docx',b.getvalue()).xpath('//h1[text()="指导资料"]')
    md=body('README.md','# 方法\n\n<em>文字</em>'.encode()); assert md.xpath('//h1[text()="方法"]') and md.xpath('//summary')
    assert not md.xpath('//script')


def test_notebook_saved_outputs_and_image_cache():
    import base64
    import struct, zlib
    from random import Random
    def chunk(kind, value):
        return struct.pack('>I',len(value))+kind+value+struct.pack('>I',zlib.crc32(kind+value))
    rng=Random(23); samples=b''.join(b'\0'+rng.randbytes(180) for _ in range(180))
    raw=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>2I5B',180,180,8,0,0,0,0))+chunk(b'IDAT',zlib.compress(samples))+chunk(b'IEND',b'');nb={'nbformat':4,'metadata':{},'cells':[{'cell_type':'code','source':'print(13)','outputs':[{'output_type':'stream','name':'stdout','text':'13'},{'output_type':'display_data','data':{'image/png':base64.b64encode(raw).decode()}}]}]}; data=json.dumps(nb).encode()
    parsed=body('展示.ipynb',data);assert '13' in parsed.text_content(); url=parsed.xpath('//img[@loading="lazy"]/@src')[0];assert url.startswith('?chart='); assert notebook_chart(data,url[7:]).body==raw
    assert notebook_chart(data,'unavailable').status_code==404


def test_malformed_nested_office_is_viewer_error():
    assert preview_file('bad.xlsx',b'wrong').status_code==422
    b=BytesIO()
    with ZipFile(b,'w') as z:z.writestr('word/document.xml','<!DOCTYPE document><document/>')
    assert preview_file('bad.docx',b.getvalue()).status_code==422
