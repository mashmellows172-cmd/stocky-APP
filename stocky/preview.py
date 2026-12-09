"""Vista previa por página: renderiza solo lo visible del PDF final."""

from __future__ import annotations

import io
import tkinter as tk
from pathlib import Path

import pypdfium2 as pdfium
from PIL import ImageTk

MAX_CACHE = 20
MAX_PAGE_CACHE = 12


def clear_cache() -> None:
    _cache.clear()


def _open_pdf(path: Path | str):
    return pdfium.PdfDocument(str(path))


def render_pages(pdf: Path | str, scale: float = 1.5) -> list[bytes]:
    """PNG por página del PDF, en orden.

    Se conserva para el camino anterior; la UI nueva usa ``PreviewCanvas``.
    """
    path = Path(pdf)
    key = (str(path.resolve()), path.stat().st_mtime_ns, scale)
    cached = _cache.get(key)
    if cached is not None:
        return cached

    document = _open_pdf(path)
    try:
        pages: list[bytes] = []
        for page in document:
            bitmap = page.render(scale=scale)
            image = bitmap.to_pil().convert("RGB")
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            pages.append(buffer.getvalue())
    finally:
        document.close()

    _cache[key] = pages
    while len(_cache) > MAX_CACHE:
        _cache.pop(next(iter(_cache)), None)
    return pages


_cache: dict[tuple[str, int, float], list[bytes]] = {}


class PreviewCanvas(tk.Canvas):
    """Canvas que mantiene como máximo ``MAX_PAGE_CACHE`` imágenes cargadas."""

    MAX_PAGE_CACHE = MAX_PAGE_CACHE
    PAGE_PADDING = 12
    PAGE_GAP = 12
    MIN_SCALE = 0.8

    def __init__(self, master, **kwargs) -> None:
        kwargs.setdefault("bg", "#E5E5EA")
        kwargs.setdefault("highlightthickness", 0)
        super().__init__(master, **kwargs)
        self._pdf: Path | None = None
        self._document: pdfium.PdfDocument | None = None
        self._page_count = 0
        self._page_width_pt = 0.0
        self._page_height_pt = 0.0
        self._scale = self.MIN_SCALE
        self._page_w = 0
        self._page_h = 0
        self._page_x = self.PAGE_PADDING
        self._page_y: list[int] = []
        self._layout_width = 0
        self._layout_height = 0
        self._images: dict[int, ImageTk.PhotoImage] = {}
        self._items: dict[int, int] = {}
        self.loaded_pages: set[int] = set()
        self.bind("<Configure>", self._on_configure)
        self.bind("<Destroy>", self._on_destroy, add="+")

    def _on_destroy(self, event) -> None:
        if event.widget is self:
            self._close()

    # ------------------------------------------------------------------ público
    def set_document(self, pdf: Path, page_count: int) -> None:
        self._close()
        self._pdf = Path(pdf)
        self._document = pdfium.PdfDocument(str(self._pdf))
        self._page_count = min(max(0, int(page_count)), len(self._document))
        if not self._page_count:
            self.configure(scrollregion=(0, 0, 0, 0))
            return
        first = self._document[0]
        try:
            self._page_width_pt, self._page_height_pt = first.get_size()
        finally:
            if hasattr(first, "close"):
                first.close()
        self._relayout()

    def clear(self) -> None:
        self._close()
        self.configure(scrollregion=(0, 0, 0, 0))

    # ------------------------------------------------------------------ layout
    def _close(self) -> None:
        self.delete("all")
        self._images.clear()
        self._items.clear()
        self.loaded_pages.clear()
        self._page_y.clear()
        self._page_count = 0
        self._pdf = None
        if self._document is not None:
            self._document.close()
            self._document = None

    def _canvas_width(self) -> int:
        width = self.winfo_width()
        if width <= 1:
            try:
                width = int(float(self.cget("width")))
            except (TypeError, ValueError):
                width = 0
        return width if width > 1 else 600

    def _relayout(self) -> None:
        if self._document is None or not self._page_count:
            return
        self.delete("all")
        self._images.clear()
        self._items.clear()
        self.loaded_pages.clear()

        width = self._canvas_width()
        self._layout_width = width
        available = max(1.0, width - 2 * self.PAGE_PADDING)
        self._scale = max(self.MIN_SCALE, available / self._page_width_pt)
        self._page_w = max(1, round(self._page_width_pt * self._scale))
        self._page_h = max(1, round(self._page_height_pt * self._scale))
        self._page_x = max(self.PAGE_PADDING, (width - self._page_w) // 2)
        self._page_y = [
            self.PAGE_PADDING + index * (self._page_h + self.PAGE_GAP)
            for index in range(self._page_count)
        ]
        for index, y in enumerate(self._page_y):
            for offset, s_color in ((3, "#E2E8F0"), (2, "#CBD5E1"), (1, "#94A3B8")):
                self.create_rectangle(
                    self._page_x + offset,
                    y + offset,
                    self._page_x + self._page_w + offset,
                    y + self._page_h + offset,
                    fill=s_color,
                    outline="",
                    tags=("page-shadow", f"shadow-{index}"),
                )
            self.create_rectangle(
                self._page_x,
                y,
                self._page_x + self._page_w,
                y + self._page_h,
                fill="#FFFFFF",
                outline="#CBD5E1",
                tags=("page-placeholder", f"page-{index}"),
            )
        total = 2 * self.PAGE_PADDING + self._page_count * self._page_h
        total += (self._page_count - 1) * self.PAGE_GAP
        self.configure(scrollregion=(0, 0, width, total))
        self._render_visible()

    def _on_configure(self, event) -> None:
        if self._document is None or not self._page_count:
            self._layout_width, self._layout_height = event.width, event.height
            return
        if abs(event.width - self._layout_width) >= 2:
            self._relayout()
            self._layout_height = event.height
        elif abs(event.height - self._layout_height) >= 2:
            self._layout_height = event.height
            self._render_visible()

    def _visible_pages(self) -> list[int]:
        top = self.canvasy(0)
        bottom = self.canvasy(max(1, self.winfo_height()))
        lower = top - self.PAGE_GAP
        upper = bottom + self.PAGE_GAP
        return [
            index
            for index, y in enumerate(self._page_y)
            if y + self._page_h >= lower and y <= upper
        ]

    def _center_page(self) -> int:
        center_y = self.canvasy(0) + max(1, self.winfo_height()) / 2
        step = self._page_h + self.PAGE_GAP
        if step <= 0:
            return 0
        index = int((center_y - self.PAGE_PADDING) // step)
        return max(0, min(self._page_count - 1, index))

    def _render_page(self, index: int) -> None:
        if self._document is None:
            return
        if index in self.loaded_pages or index >= len(self._document):
            return
        page = None
        try:
            page = self._document[index]
            bitmap = page.render(scale=self._scale)
            try:
                image = bitmap.to_pil().convert("RGB")
            finally:
                bitmap.close()
        except Exception:
            # Un fallo de PDFium no debe romper el callback de Tk; la página
            # queda con el rectángulo blanco hasta el próximo refresco.
            return
        finally:
            if page is not None and hasattr(page, "close"):
                try:
                    page.close()
                except Exception:
                    pass
        photo = ImageTk.PhotoImage(image)
        item = self.create_image(
            self._page_x, self._page_y[index], anchor="nw", image=photo, tags=("page",)
        )
        self._images[index] = photo
        self._items[index] = item
        self.loaded_pages.add(index)

    def _drop_page(self, index: int) -> None:
        item = self._items.pop(index, None)
        if item is not None:
            self.delete(item)
        self._images.pop(index, None)
        self.loaded_pages.discard(index)

    def _evict(self) -> None:
        if len(self._images) <= self.MAX_PAGE_CACHE:
            return
        center = self._center_page()
        for index in sorted(self._images, key=lambda page: abs(page - center), reverse=True):
            if len(self._images) <= self.MAX_PAGE_CACHE:
                break
            self._drop_page(index)

    def _render_visible(self) -> None:
        if self._document is None or not self._page_y:
            return
        for index in self._visible_pages():
            self._render_page(index)
        self._evict()

    # ------------------------------------------------------------------ scroll
    def yview(self, *args):
        result = super().yview(*args)
        if args:
            self._render_visible()
        return result

    def yview_moveto(self, fraction):
        super().yview_moveto(fraction)
        self._render_visible()

    def yview_scroll(self, number, what):
        super().yview_scroll(number, what)
        self._render_visible()
