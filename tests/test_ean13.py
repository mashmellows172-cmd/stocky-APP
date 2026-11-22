import pytest

from stocky.ean13 import ean13_bits, ean13_check_digit, gtin14_to_ean13, is_valid_ean13


def test_patron_exacto_del_codigo_real():
    assert ean13_bits("0200019070135") == (
        "101001001100011010001101000110100110010001011010101110010100"
        "01001110010110011010000101001110101"
    )


def test_digito_verificador():
    assert ean13_check_digit("020001907013") == "5"
    assert is_valid_ean13("0200019070135")
    assert not is_valid_ean13("0200019070136")


def test_gtin14_saca_el_cero_inicial():
    assert gtin14_to_ean13("00200019070135") == "0200019070135"
    assert gtin14_to_ean13("0200019070135") == "0200019070135"


@pytest.mark.parametrize("codigo", ["", "123", "020001907013X", "0200019070136"])
def test_codigos_invalidos_no_generan_barras(codigo):
    assert not is_valid_ean13(codigo)
    with pytest.raises(ValueError):
        ean13_bits(codigo)
    with pytest.raises(ValueError):
        gtin14_to_ean13(codigo)
