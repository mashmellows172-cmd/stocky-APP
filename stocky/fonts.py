"""Fuentes TTF del sistema para el motor de layout y el PDF."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

FONT_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"

# Familia -> (archivo regular, archivo negrita) dentro de la carpeta de fuentes.
_FAMILIES: dict[str, tuple[str, str]] = {
    "segoe ui": ("segoeui.ttf", "segoeuib.ttf"),
    "calibri": ("calibri.ttf", "calibrib.ttf"),
    "arial": ("arial.ttf", "arialbd.ttf"),
    "tahoma": ("tahoma.ttf", "tahomabd.ttf"),
    "verdana": ("verdana.ttf", "verdanab.ttf"),
    "consolas": ("consola.ttf", "consolab.ttf"),
}
_DEFAULT = "segoe ui"


def available_pdf_fonts() -> list[str]:
    """Ofrece solo familias con ambos archivos que el PDF usa realmente."""
    return sorted(
        "Segoe UI" if family == _DEFAULT else family.title()
        for family, pair in _FAMILIES.items()
        if all((FONT_DIR / filename).is_file() for filename in pair)
    )


@lru_cache(maxsize=16)
def font_files(family: str) -> tuple[Path, Path]:
    """Devuelve ``(regular, bold)`` para la familia; desconocida usa Segoe UI."""
    key = (family or "").strip().lower()
    regular_name, bold_name = _FAMILIES.get(key, _FAMILIES[_DEFAULT])
    regular, bold = FONT_DIR / regular_name, FONT_DIR / bold_name
    if regular.exists() and bold.exists():
        return regular, bold

    default_regular, default_bold = _FAMILIES[_DEFAULT]
    regular, bold = FONT_DIR / default_regular, FONT_DIR / default_bold
    if regular.exists() and bold.exists():
        return regular, bold

    for regular_name, bold_name in _FAMILIES.values():
        candidate_regular, candidate_bold = FONT_DIR / regular_name, FONT_DIR / bold_name
        if candidate_regular.exists() and candidate_bold.exists():
            return candidate_regular, candidate_bold
    return FONT_DIR / default_regular, FONT_DIR / default_bold
