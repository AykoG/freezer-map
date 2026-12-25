"""Barcode helpers."""

import pytest

from custom_components.freezer_map.barcode import is_store_code, normalize, product_key


def test_normalize():
    assert normalize("3017620422003") == "3017620422003"
    assert normalize(" 3017 6204 22003 ") == "3017620422003"
    assert normalize("036000291452") == "0036000291452"
    assert normalize("96385074") == "96385074"


@pytest.mark.parametrize(
    "value", ["", "3017620422004", "123", "abcdefgh", "٣٠١٧٦٢٠٤٢٢٠٠٣", "../../etc"]
)
def test_invalid(value):
    with pytest.raises(ValueError):
        normalize(value)


def test_store_codes_share_a_product_key():
    assert is_store_code("2123456001235")
    assert product_key("2123456001235") == product_key("2123456009999")
    assert not is_store_code("20123451")
