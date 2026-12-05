from datetime import date
from fractions import Fraction
from typing import Any, Dict, List, Tuple

from .model import InputError

Value = Tuple[int, Fraction, str]


def first_jan1_year(owned: date) -> int:
    return owned.year if (owned.month, owned.day) == (1, 1) else owned.year + 1


def breaker_start_year(owned: date, rules: Dict[str, Any]) -> int:
    """Tax year the circuit breaker starts: the year after the first January 1 owned, counting no earlier than the rule floor or valid_from."""
    return max(max(first_jan1_year(owned), rules["cb_owner_floor"].year) + 1, first_jan1_year(rules["cb_from"]))


def tx_values(parcel: Dict[str, Any], rules: Dict[str, Any]) -> List[Value]:
    years = parcel["years"]
    by_year = {e["tax_year"]: e for e in years}
    first = years[0]
    prev = first["market_value"] if first["stated_value"] is None else first["stated_value"]
    out: List[Value] = [(first["tax_year"], prev, "first year in the file is the starting value")]
    for e in years[1:]:
        year, market = e["tax_year"], e["market_value"]
        cap = None
        note = "market value, no cap applies"
        if parcel["kind"] == "homestead":
            if year > e["homestead_since"].year:
                cap, note = rules["tx_home_pct"], "homestead cap (Tax Code 23.23)"
            else:
                note = "market value, the homestead cap starts the tax year after the first homestead year"
        elif e["special_appraisal"]:
            note = "a specially appraised parcel is not eligible for the circuit breaker"
        elif date(year, 1, 1) < rules["cb_from"]:
            note = "market value, the circuit breaker starts on " + rules["cb_from"].isoformat()
        elif date(year, 1, 1) > rules["cb_to"]:
            note = "market value, the circuit breaker ended on " + rules["cb_to"].isoformat()
        else:
            start = breaker_start_year(e["owner_since"], rules)
            if start > rules["cb_to"].year:
                note = "market value, the circuit breaker would start after it ended"
            elif year < start:
                note = "market value, the circuit breaker starts in tax year " + str(start)
            else:
                threshold = rules["cb_thresholds"].get(start)
                if threshold is None:
                    raise InputError("tx.circuit_breaker.thresholds: no row for tax year " + str(start))
                basis = by_year.get(start)
                if basis is None:
                    raise InputError("years: missing first qualifying year " + str(start) + " for Texas circuit breaker threshold check")
                if basis["market_value"] <= threshold:
                    cap, note = rules["cb_pct"], "circuit breaker (Tax Code 23.231)"
                else:
                    note = "market value, the value in the first qualifying year " + str(start) + " is above that year's threshold"
        value = market if cap is None else min(market, prev * (1 + cap / 100) + e["new_improvements"])
        out.append((year, value, note))
        prev = value
    return out
