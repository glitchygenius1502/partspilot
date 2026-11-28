"""Synthetic but structurally valid 17-character VINs (ISO 3779 check digit, model-year code)."""

from __future__ import annotations

import random

_TRANSLIT = {
    **{str(d): d for d in range(10)},
    **dict(zip("ABCDEFGH", range(1, 9), strict=True)),
    **dict(zip("JKLMN", range(1, 6), strict=True)),
    "P": 7,
    "R": 9,
    **dict(zip("STUVWXYZ", range(2, 10), strict=True)),
}
_WEIGHTS = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]
_ALPHABET = "ABCDEFGHJKLMNPRSTUVWXYZ0123456789"  # no I, O, Q
_YEAR = {
    2016: "G",
    2017: "H",
    2018: "J",
    2019: "K",
    2020: "L",
    2021: "M",
    2022: "N",
    2023: "P",
    2024: "R",
    2025: "S",
    2026: "T",
}
WMI = {
    "Camry": "4T1",
    "Corolla": "5YF",
    "RAV4": "2T3",
    "Highlander": "5TD",
    "Tacoma": "3TM",
    "Prius": "JTD",
    "Sienna": "5TD",
    "bZ4X": "JTM",
}


def check_digit(vin: str) -> str:
    total = sum(_TRANSLIT[c] * w for c, w in zip(vin, _WEIGHTS, strict=True))
    r = total % 11
    return "X" if r == 10 else str(r)


def make_vin(model: str, year: int, rng: random.Random) -> str:
    vds = "".join(rng.choice(_ALPHABET) for _ in range(5))
    plant = rng.choice("ABCJKUW")
    serial = f"{rng.randrange(0, 1_000_000):06d}"
    draft = f"{WMI.get(model, 'JT2')}{vds}0{_YEAR[year]}{plant}{serial}"
    return draft[:8] + check_digit(draft) + draft[9:]


def is_valid(vin: str) -> bool:
    return len(vin) == 17 and all(c in _TRANSLIT for c in vin) and check_digit(vin) == vin[8]
