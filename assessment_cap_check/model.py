from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from typing import Any

NL = chr(10)
MAX_BYTES = 1000000
MAX_ITEMS = 1000
BIG = 10 ** 12
PLACES = 10 ** 6


class InputError(Exception):
    pass


@dataclass
class Finding:
    year: str
    check: str
    severity: str
    message: str


def parse_date(v: Any, where: str) -> date:
    ok = isinstance(v, str) and len(v) == 10 and v.isascii() and v[4] == "-" and v[7] == "-" and (v[:4] + v[5:7] + v[8:]).isdigit()
    if not ok or not isinstance(v, str):
        raise InputError(where + ": must be a date as YYYY-MM-DD")
    try:
        d = date(int(v[:4]), int(v[5:7]), int(v[8:]))
    except ValueError:
        raise InputError(where + ": must be a real date")
    if d.year < 1900 or d.year > 2100:
        raise InputError(where + ": year must be 1900 to 2100")
    return d


def to_frac(v: Any, where: str, minimum: int = 0) -> Fraction:
    if isinstance(v, bool) or not isinstance(v, (int, Fraction, str)):
        raise InputError(where + ": must be a number")
    if isinstance(v, str) and (v == "" or not set(v) <= set("0123456789.+-")):
        raise InputError(where + ": must be a number")
    try:
        f = Fraction(v)
    except (ValueError, ZeroDivisionError):
        raise InputError(where + ": must be a number")
    if abs(f) > BIG:
        raise InputError(where + ": above 10^12")
    if (f * PLACES).denominator != 1:
        raise InputError(where + ": more than 6 decimal places")
    if f < minimum:
        raise InputError(where + ": must not be below " + str(minimum))
    return f


def to_year(v: Any, where: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v < 1900 or v > 2100:
        raise InputError(where + ": must be a year from 1900 to 2100")
    return v


def fmt(v: Fraction) -> str:
    cents = (abs(v).numerator * 200 + abs(v).denominator) // (2 * abs(v).denominator)
    sign = "-" if v < 0 and cents else ""
    return sign + str(cents // 100) + "." + str(cents % 100).zfill(2)


def round_cent(v: Fraction) -> Fraction:
    cents = (abs(v).numerator * 200 + abs(v).denominator) // (2 * abs(v).denominator)
    return Fraction(-cents if v < 0 else cents, 100)


def round_dollar(v: Fraction) -> Fraction:
    return Fraction((v.numerator * 2 + v.denominator) // (2 * v.denominator))
