"""Codificación EAN-13 sin dependencias externas.

El código que usa la caja es el GTIN-14 del reporte sin su cero inicial:
``00200019070135`` se imprime como ``0200019070135``. Las barras se dibujan
en el PDF; este módulo solo produce los 95 módulos del estándar.
"""

from __future__ import annotations

from functools import lru_cache

L = (
    "0001101", "0011001", "0010011", "0111101", "0100011",
    "0110001", "0101111", "0111011", "0110111", "0001011",
)
G = (
    "0100111", "0110011", "0011011", "0100001", "0011101",
    "0111001", "0000101", "0010001", "0001001", "0010111",
)
R = (
    "1110010", "1100110", "1101100", "1000010", "1011100",
    "1001110", "1010000", "1000100", "1001000", "1110100",
)
PARITY = (
    "LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG",
    "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL",
)


def _digits(code: str, length: int) -> str:
    if not isinstance(code, str) or len(code) != length or not code.isdigit():
        raise ValueError(f"No es un código de {length} dígitos: {code!r}")
    return code


@lru_cache(maxsize=4096)
def ean13_check_digit(code12: str) -> str:
    """Dígito verificador de los primeros 12 dígitos de un EAN-13."""
    code12 = _digits(code12, 12)
    total = sum(int(digit) * (3 if index % 2 else 1) for index, digit in enumerate(code12))
    return str((10 - total % 10) % 10)


def is_valid_ean13(code: str) -> bool:
    """True si son 13 dígitos con el verificador correcto."""
    if not isinstance(code, str) or len(code) != 13 or not code.isdigit():
        return False
    return ean13_check_digit(code[:12]) == code[12]


@lru_cache(maxsize=4096)
def gtin14_to_ean13(code14: str) -> str:
    """Convierte un GTIN-14 con cero inicial (o un EAN-13) en EAN-13 válido."""
    if not isinstance(code14, str):
        raise ValueError(f"No es un código válido: {code14!r}")
    if len(code14) == 14:
        if code14[0] != "0":
            raise ValueError(f"El GTIN-14 no empieza con cero: {code14!r}")
        code13 = code14[1:]
    elif len(code14) == 13:
        code13 = code14
    else:
        raise ValueError(f"No es un GTIN-14 ni un EAN-13: {code14!r}")
    if not is_valid_ean13(code13):
        raise ValueError(f"El código no es un EAN-13 válido: {code14!r}")
    return code13


@lru_cache(maxsize=4096)
def ean13_bits(code: str) -> str:
    """95 módulos ``0``/``1`` del EAN-13, listos para dibujar."""
    if not is_valid_ean13(code):
        raise ValueError(f"El código no es un EAN-13 válido: {code!r}")
    parity = PARITY[int(code[0])]
    bits = ["101"]
    for index, digit in enumerate(code[1:7]):
        bits.append((G if parity[index] == "G" else L)[int(digit)])
    bits.append("01010")
    for digit in code[7:]:
        bits.append(R[int(digit)])
    bits.append("101")
    result = "".join(bits)
    if len(result) != 95:  # pragma: no cover - invariante del estándar
        raise AssertionError("El EAN-13 debe medir 95 módulos")
    return result
