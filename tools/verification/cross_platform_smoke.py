"""Synthetic real render/browser/Python acceptance, explicitly invoked, no model."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
from PIL import Image, ImageDraw

ROOT=Path(__file__).resolve().parents[2]


def run(destination):
    if destination.exists(): raise ValueError('Use a fresh evidence directory')
    destination.mkdir(parents=True)
    for name in ('input','output/site','output/labs'):(destination/name).mkdir(parents=True,exist_ok=True)
    image=Image.new('RGB',(520,140),'#edf5ef')
    ImageDraw.Draw(image).line((30,110,120,75,220,95,320,30,480,50),fill='#37715d',width=5)
    image.save(destination/'input/chart.png')
    doc=Document()
    style=doc.styles['Normal']; style.font.name='Noto Serif CJK SC';style.font.size=Pt(11)
    style.element.rPr.rFonts.set(qn('w:eastAsia'),'Noto Serif CJK SC')
    doc.add_heading('智商博学 · Linux 制作验收',0)
    doc.add_paragraph('合成教材：仅验证实际导出、中文、表格、公式、图片及两页分页，不包含真实师生信息。')
    table=doc.add_table(rows=1,cols=2);table.style='Table Grid'
    table.rows[0].cells[0].text='项目';table.rows[0].cells[1].text='预期'
    row=table.add_row();row.cells[0].text='平方和';row.cells[1].text='0²+1²+2²+3²+4²=30'
    p=doc.add_paragraph('原生分式：')
    math=OxmlElement('m:oMath');frac=OxmlElement('m:f')
    for tag,text in (('m:num','a+b'),('m:den','c')):
        part=OxmlElement(tag);r=OxmlElement('m:r');t=OxmlElement('m:t');t.text=text
        r.append(t);part.append(r);frac.append(part)
    math.append(frac);p._p.append(math)
    doc.add_picture(str(destination/'input/chart.png'),width=Inches(4.8))
    doc.add_page_break()
    doc.add_heading('第二页 · 运行与复核',1)
    doc.add_paragraph('Bayes synthetic page two. 正确结果为 30；导出成功后仍需逐页检查排版。')
    doc.save(destination/'input/source.docx')
    shutil.copy2(destination/'input/source.docx',destination/'output/lesson.docx')
    (destination/'input/context.json').write_text(json.dumps({'synthetic':True}),encoding='utf-8')
    (destination/'output/labs/squares.py').write_text('print(sum(x*x for x in range(5)))\n',encoding='utf-8')
    vendor=ROOT/'web/vendor/pyodide/v0.27.7/full'
    if not (vendor/'pyodide.js').is_file(): raise ValueError('Prepare pinned Pyodide assets first')
    shutil.copytree(vendor,destination/'output/site/vendor/pyodide')
    (destination/'output/site/index.html').write_text('''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<link rel="icon" href="data:,">
<title>智商博学 · Python 本地验收</title>
<style>body{font:18px sans-serif;margin:48px;background:#f7f7f1;color:#244d40}button{padding:12px 24px;background:#37715d;color:white;border:0;border-radius:8px}pre{padding:24px;background:white}</style>
<h1>智商博学 · 浏览器 Python 验收</h1><p>合成教材 · 全部资源来自本地 · 不调用模型</p>
<button id="run">运行平方和</button><pre id="result">准备运行</pre>
<script src="vendor/pyodide/pyodide.js"></script><script>
document.querySelector('#run').onclick=async()=>{const result=document.querySelector('#result');
try{const py=await loadPyodide({indexURL:'vendor/pyodide/'});const value=await py.runPythonAsync('sum(x*x for x in range(5))');
result.textContent='Python result: '+value;result.dataset.ready='true';}
catch(error){result.textContent=String(error);throw error;}};</script></html>''',encoding='utf-8')
    sources={name:hashlib.sha256((destination/name).read_bytes()).hexdigest() for name in ('input/source.docx','output/lesson.docx')}
    env={k:v for k,v in os.environ.items() if not any(s in k.upper() for s in ('KEY','TOKEN','PASSWORD','SECRET','DATABASE_URL'))}
    env['JINKE_WORD_PYTHON']=sys.executable
    result=subprocess.run(['node',str(ROOT/'tools/verification/word_tools_smoke.mjs'),str(destination)],
        cwd=ROOT,env=env,capture_output=True,text=True,encoding='utf-8',timeout=600)
    (destination/'mcp-process.log').write_text(result.stdout+result.stderr,encoding='utf-8')
    assert result.returncode==0, result.stdout+result.stderr
    for name,digest in sources.items():assert hashlib.sha256((destination/name).read_bytes()).hexdigest()==digest
    report=json.loads((destination/'mcp-report.json').read_text())
    report['source_hashes_unchanged']=True
    report['platform']=sys.platform
    (destination/'acceptance.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'passed':report['passed'],'evidence':str(destination),'platform':sys.platform}))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    run(args.output.resolve())
