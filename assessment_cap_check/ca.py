from fractions import Fraction
from typing import Any, Dict, List, Tuple

from .model import InputError, round_dollar

Value = Tuple[int, Fraction, str]


def label(year: int) -> str:
    return str(year) + "-" + str((year + 1) % 100).zfill(2)


def factored_bases(parcel: Dict[str, Any], rules: Dict[str, Any]) -> Dict[int, Fraction]:
    ca = parcel["ca"]
    bases = {ca["base_year"]: ca["base_year_value"]}
    current = ca["base_year_value"]
    for year in range(ca["base_year"] + 1, parcel["years"][-1]["tax_year"] + 1):
        factor = rules["ca_factors"].get(year)
        if factor is None:
            raise InputError("ca.factors: no row for assessment year " + label(year))
        current = current * factor
        if ca["rounding"] == "dollar_each_year":
            current = round_dollar(current)
        bases[year] = current
    return bases


def ca_values(parcel: Dict[str, Any], rules: Dict[str, Any]) -> List[Value]:
    bases = factored_bases(parcel, rules)
    out: List[Value] = []
    for e in parcel["years"]:
        base = bases[e["tax_year"]]
        if e["market_value"] < base:
            out.append((e["tax_year"], e["market_value"], "market value is below the factored base year value (Proposition 8)"))
        else:
            out.append((e["tax_year"], base, "factored base year value (Proposition 13)"))
    return out
