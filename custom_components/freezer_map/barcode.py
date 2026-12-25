"""Barcode helpers (EAN-8, UPC-A, EAN-13 and GTIN-14)."""

from __future__ import annotations


def normalize(value: str) -> str:
    """Return a canonical barcode, or raise ValueError when it is not valid."""
    code = "".join(value.split())
    if not (code.isascii() and code.isdigit()) or len(code) not in (8, 12, 13, 14):
        raise ValueError("invalid barcode")
    digits = [int(char) for char in code]
    total = sum(
        digit * (3 if index % 2 == 0 else 1)
        for index, digit in enumerate(reversed(digits[:-1]))
    )
    if (10 - total % 10) % 10 != digits[-1]:
        raise ValueError("invalid check digit")
    return f"0{code}" if len(code) == 12 else code


def is_store_code(code: str) -> bool:
    """Return True for in-store codes, whose meaning differs per shop.

    Shops print these on weighed products. EAN-8 codes starting with 2 are
    left out on purpose: Open Food Facts does know many private-label ones.
    """
    return len(code) == 13 and code[0] == "2"


def product_key(code: str) -> str:
    """Return the key a product is remembered under.

    An in-store code embeds the price or weight, so only its article part
    is the same from one package to the next.
    """
    return f"store:{code[:7]}" if is_store_code(code) else code
