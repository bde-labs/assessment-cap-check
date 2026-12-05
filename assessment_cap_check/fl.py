from datetime import date
from fractions import Fraction
from typing import Any, Dict, List, Optional, Tuple

from .model import InputError

Value = Tuple[int, Fraction, str]


def nonhomestead_cap(year: int, rules: Dict[str, Any]) -> Fraction:
    jan1 = date(year, 1, 1)
    for start, end, pct in rules["fl_nonhomestead"]:
        if (start is None or start <= jan1) and (end is None or jan1 <= end):
            return pct
    raise InputError("fl.nonhomestead_nonschool_cap_pct: no row for tax year " + str(year))


def fl_values(parcel: Dict[str, Any], rules: Dict[str, Any]) -> List[Value]:
    years = parcel["years"]
    first = years[0]
    prev = first["market_value"] if first["stated_value"] is None else first["stated_value"]
    out: List[Value] = [(first["tax_year"], prev, "first year in the file is the starting value")]
    for e in years[1:]:
        year, market = e["tax_year"], e["market_value"]
        cap: Optional[Fraction] = None
        if e["change_of_ownership"]:
            note = "a change of ownership resets the assessment to just value"
        elif parcel["kind"] == "homestead":
            if year > e["homestead_since"].year:
                cap = rules["fl_soh"].get(year)
                if cap is None:
                    raise InputError("fl.soh_cap_pct: no row for tax year " + str(year))
                note = "Save Our Homes cap of " + str(float(cap)) + " percent"
            else:
                note = "just value, the cap starts the year after the exemption begins"
        elif parcel["levy"] == "school":
            note = "just value, school levies are not capped"
        else:
            cap = nonhomestead_cap(year, rules)
            note = "non-homestead cap of " + str(float(cap)) + " percent for non-school levies"
        value = market if cap is None else min(market, prev * (1 + cap / 100) + e["new_improvements"])
        out.append((year, value, note))
        prev = value
    return out


def portability(port: Dict[str, Any], rules: Dict[str, Any]) -> Tuple[Fraction, str]:
    roll, limit = port["roll_year"], rules["fl_limit"]
    new_just = port["new_just"]
    if not any(roll - 3 <= y <= roll - 1 for y in port["years"]):
        return new_just, "just value, no prior homestead exemption on January 1 of the 3 preceding years"
    if roll < rules["fl_immediate_before"] and not port["immediate"]:
        return new_just, "just value, before the " + str(rules["fl_immediate_before"]) + " roll the prior homestead must be the immediate one"
    prior_just, prior_assessed = port["prior_just"], port["prior_assessed"]
    if new_just >= prior_just:
        return new_just - min(limit, prior_just - prior_assessed), "portability for a larger home"
    value = new_just * prior_assessed / prior_just
    return max(value, new_just - limit), "portability for a smaller home"
