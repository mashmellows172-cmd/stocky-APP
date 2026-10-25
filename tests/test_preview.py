import pypdfium2 as pdfium

from stocky.preview import PreviewCanvas


def _page_count(path) -> int:
    document = pdfium.PdfDocument(str(path))
    try:
        return len(document)
    finally:
        document.close()


def test_preview_carga_solo_paginas_visibles(pdf_300, root):
    canvas = PreviewCanvas(root)
    canvas.pack()
    canvas.configure(width=420, height=500)
    root.update_idletasks()
    canvas.set_document(pdf_300, page_count=8)
    root.update()
    assert 1 <= len(canvas.loaded_pages) <= 3


def test_preview_libera_paginas_lejanas(pdf_1200, root):
    canvas = PreviewCanvas(root)
    canvas.pack()
    canvas.configure(width=420, height=500)
    root.update()
    total = _page_count(pdf_1200)
    canvas.set_document(pdf_1200, page_count=total)
    for i in range(0, total, 2):
        canvas.yview_moveto(min(1.0, i / total))
        root.update()
    assert len(canvas.loaded_pages) <= 12


def test_preview_cambia_de_documento_limpia_cache(pdf_mini, pdf_300, root):
    canvas = PreviewCanvas(root)
    canvas.pack()
    root.update()
    canvas.set_document(pdf_mini, 1)
    root.update()
    canvas.set_document(pdf_300, 8)
    root.update()
    assert canvas.loaded_pages <= {0}
