import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(sys.argv[1]) / "output" / ".python-packages"))
try:
    import fitz
except ImportError:
    fitz = None
    try:
        import pypdfium2
        from PIL import Image
    except ImportError:
        print(json.dumps({"rendered": False, "reason": "Install dedicated renderer with install_python_packages packages=['pypdfium2','Pillow'] (or PyMuPDF), then retry"}))
        raise SystemExit(0)
source, destination = map(Path, sys.argv[2:4])
destination.mkdir(parents=True, exist_ok=True)
pages = []
if fitz is not None:
    with fitz.open(source) as document:
        for index, page in enumerate(document):
            target = destination / f"page-{index + 1:03d}.png"
            page.get_pixmap(matrix=fitz.Matrix(1.3, 1.3)).save(target)
            pages.append({"page": index + 1, "image": str(target), "text": page.get_text()[:3000]})
else:
    document = pypdfium2.PdfDocument(str(source))
    for index in range(len(document)):
        page = document[index]
        target = destination / f"page-{index + 1:03d}.png"
        bitmap = page.render(scale=1.3)
        bitmap.to_pil().save(target)
        text = page.get_textpage()
        pages.append({"page": index + 1, "image": str(target), "text": text.get_text_range()[:3000]})
        text.close()
        bitmap.close()
        page.close()
    document.close()
print(json.dumps({"rendered": True, "pages": pages}, ensure_ascii=False))
