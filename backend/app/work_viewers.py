"""Read-only viewers for untrusted work attachments. No uploaded code is executed."""
import csv
import hashlib
from collections import OrderedDict
from html import escape
from io import BytesIO, StringIO
from itertools import islice
from pathlib import PurePosixPath
from threading import Lock
from urllib.parse import urlencode
from zipfile import ZipFile, BadZipFile

from fastapi.responses import HTMLResponse, Response
from lxml import html as lh
from markdown_it import MarkdownIt
from openpyxl import load_workbook
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

MIB = 1024 * 1024
TEXT = {'py':'python','js':'javascript','mjs':'javascript','ts':'typescript','tsx':'tsx','jsx':'jsx','css':'css','r':'r','sql':'sql','json':'json','geojson':'json','yaml':'yaml','yml':'yaml','toml':'toml','ini':'ini','txt':'text','xml':'xml','sh':'bash','log':'text','md':'markdown','markdown':'markdown','tex':'tex','ipynb':'json'}
PASSIVE_CSP = "sandbox; default-src 'none'; img-src data:; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'"
CSS = '''*{box-sizing:border-box}html{color-scheme:light}body{font:15px/1.65 system-ui,sans-serif;color:#1f3830;margin:0;padding:clamp(12px,3vw,30px);overflow-wrap:anywhere}pre,code{font:13px/1.6 ui-monospace,Consolas,monospace}pre{overflow:auto;overflow-wrap:normal}a{color:#18563f}img{max-width:100%;height:auto}table{border-collapse:collapse;font-size:13px}td,th{border:1px solid #d3e1d7;padding:4px 9px;vertical-align:top}tr:nth-child(odd){background:#f5f9f5}.scroll{overflow:auto}.info,nav{color:#46624e;background:#f4f8f3;border-radius:7px;padding:7px 12px;margin:0 0 12px}nav a{display:inline-block;padding:2px 8px}nav a[aria-current]{background:#d9ebd9}summary{cursor:pointer}td.linenos{user-select:none;color:#87968a}'''
FORMAT = HtmlFormatter(linenos='table', cssclass='source')
CSS += FORMAT.get_style_defs('.source')


def page(body, status=200):
    return HTMLResponse('<!doctype html><html lang="zh-CN"><meta charset=utf-8><meta name="viewport" content="width=device-width,initial-scale=1"><style>'+CSS+'</style><body>'+body+'</body></html>', status, headers={'Content-Security-Policy':PASSIVE_CSP,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'})


def decode(data):
    for enc in ('utf-8-sig','gb18030'):
        try: return data.decode(enc)
        except UnicodeDecodeError: pass
    return data.decode('utf-8','replace')


def source(text, ext):
    try: lexer = get_lexer_by_name(TEXT.get(ext,'text'))
    except ClassNotFound: lexer = get_lexer_by_name('text')
    # Long minified lines are common in finished projects; avoid regex lexing those.
    if len(text)>131072 or any(len(line)>8192 for line in text.splitlines()): lexer=get_lexer_by_name('text')
    return '<div class="scroll">'+highlight(text,lexer,FORMAT)+'</div>'


def office_guard(data):
    with ZipFile(BytesIO(data)) as z:
        fs=z.infolist()
        if len(fs)>3000 or sum(f.file_size for f in fs)>48*MIB or any(f.file_size>24*MIB or f.flag_bits & 1 for f in fs):
            raise ValueError('Office 文档展开后超过在线预览限制')
        for f in fs:
            if f.filename.lower().endswith(('.xml','.rels')):
                raw=z.read(f)
                if b'<!doctype' in raw.lower().replace(b'\x00',b'') or b'<!entity' in raw.lower().replace(b'\x00',b''):
                    raise ValueError('Office XML contains a document type declaration')


def safe_rich(fragment, markdown=False):
    tree=lh.fragment_fromstring(fragment or '',create_parent='article')
    allowed=set('p div span strong em b i u s del sub sup h1 h2 h3 h4 h5 h6 pre code blockquote ol ul li br hr table thead tbody tr td th img a'.split())
    for e in list(tree.iterdescendants()):
        if not isinstance(e.tag,str) or e.tag not in allowed:
            e.drop_tree(); continue
        attrs=dict(e.attrib); e.attrib.clear()
        if e.tag=='img':
            src=attrs.get('src',''); e.set('alt',attrs.get('alt',''))
            if src.startswith(('data:image/png;base64,','data:image/jpeg;base64,','data:image/gif;base64,','data:image/webp;base64,')): e.set('src',src)
            elif markdown and src and not src.startswith(('/', '#')) and ':' not in src and '\\' not in src: e.set('src',src)
        for k in ('colspan','rowspan'):
            if e.tag in ('td','th') and attrs.get(k,'').isdigit() and len(attrs[k])<=2:e.set(k,attrs[k])
    return lh.tostring(tree,encoding='unicode',method='html')


def table(rows, total, columns_limited=False):
    budget=MIB; parts=[]; cut=False
    for row in rows:
        cells=[]
        for val in islice(row,100):
            val='' if val is None else str(val)
            cell='<td>'+escape(val[:4096])+('…' if len(val)>4096 else '')+'</td>'
            if len(cell)>budget: cut=True; break
            budget-=len(cell); cells.append(cell)
        parts.append('<tr>'+''.join(cells)+'</tr>')
        if cut:break
    msg=f'共 {total} 行，当前显示 {len(parts)} 行（含表头）。'
    if columns_limited or cut:msg+=' 超宽表格或过长内容已截取；下载可查看全部数据。'
    return '<p class="info">'+msg+'</p><div class="scroll"><table>'+''.join(parts)+'</table></div>'


def sheet_view(data,selected):
    office_guard(data); wb=load_workbook(BytesIO(data),read_only=True,data_only=True,keep_links=False)
    try:
        names=wb.sheetnames
        if not names:return page('工作簿不含工作表。')
        if selected and selected not in names:return page('没有找到该工作表。',404)
        ws=wb[selected or names[0]]; total=ws.max_row
        if total is None: ws.calculate_dimension(force=True); total=ws.max_row or 0
        nav='<nav aria-label="工作表">'+''.join('<a '+('aria-current="page" ' if n==ws.title else '')+'href="?'+escape(urlencode({'view':1,'sheet':n}))+'">'+escape(n)+'</a>' for n in names)+'</nav>'
        return page(nav+table(ws.iter_rows(max_row=min(total,500),max_col=min(ws.max_column or 1,100),values_only=True) if total else [],total,(ws.max_column or 0)>100))
    finally:wb.close()


# Bound notebook rendering by bytes; identical content may be reused across versions.
# Routes must check version/file visibility before calling either helper, even on a cache hit.
_cache=OrderedDict(); _lock=Lock(); _cache_bytes=0

def nb_render(data):
    from .student_works import render_notebook
    global _cache_bytes
    key=hashlib.sha256(data).digest()
    with _lock:
        if key in _cache:
            _cache.move_to_end(key); return _cache[key][:2]
    imgs={}; body=render_notebook(decode(data),imgs).replace('src="__IMG__/', 'src="?chart=').encode()
    size=len(body)+sum(len(raw) for _,raw in imgs.values())
    if size<=24*MIB:
        with _lock:
            if key not in _cache:
                _cache[key]=(body,imgs,size); _cache_bytes+=size
                while _cache_bytes>24*MIB or len(_cache)>32: _cache_bytes-=_cache.popitem(last=False)[1][2]
    return body,imgs


def notebook_chart(data,name):
    image=nb_render(data)[1].get(name)
    return Response(image[1],media_type=image[0],headers={'Cache-Control':'no-store'}) if image else Response(status_code=404)


def preview_file(path:str,data:bytes,sheet:str='')->Response:
    ext=PurePosixPath(path).suffix.lower().lstrip('.')
    try:
        if ext=='ipynb':
            from .student_works import PUBLIC_NOTEBOOK_CSP
            return HTMLResponse(nb_render(data)[0],headers={'Content-Security-Policy':PUBLIC_NOTEBOOK_CSP,'Cache-Control':'no-store'})
        if ext in ('csv','tsv'):
            rows=csv.reader(StringIO(decode(data),newline=''),delimiter='\t' if ext=='tsv' else ','); first=[]; total=0; wide=False
            for total,row in enumerate(rows,1):
                if total<=500:first.append([x[:4097] for x in row[:100]]); wide|=len(row)>100
            return page(table(first,total,wide))
        if ext=='xlsx':return sheet_view(data,sheet)
        if ext=='docx':
            import mammoth
            office_guard(data)
            result=mammoth.convert_to_html(BytesIO(data),external_file_access=False,include_embedded_style_map=False)
            return page('<p class="info">在线预览，格式可能与原文件不同。</p>'+safe_rich(result.value))
        if ext in TEXT:
            text=decode(data[:MIB]); notice='<p class="info">仅显示前 1 MiB；下载可查看全文。</p>' if len(data)>MIB else ''
            if ext in ('md','markdown'):
                md=MarkdownIt('commonmark',{'html':False}).enable('table')
                return page(notice+safe_rich(md.render(text),True)+'<details><summary>查看 Markdown 源码</summary>'+source(text,ext)+'</details>')
            return page(notice+source(text,ext))
        return page('<p>该格式暂不支持在线预览，请下载原文件。</p>')
    except (ValueError, LookupError, TypeError, AttributeError, BadZipFile, OSError, csv.Error, RecursionError):
        return page('文件格式损坏或超过在线预览限制，请下载原文件查看。',422)
