from fractions import Fraction
from typing import Any, Dict, List

from .ca import ca_values, label
from .fl import fl_values, portability
from .model import Finding, fmt, round_cent
from .tx import tx_values

NAMES = {"TX": "appraised value", "CA": "taxable value", "FL": "assessed value"}
CHECKS = {"TX": "tx-caps", "CA": "ca-factored-base", "FL": "fl-soh"}


def audit(parcel: Dict[str, Any], rules: Dict[str, Any]) -> List[Finding]:
    out: List[Finding] = []
    state = parcel["state"]
    if state == "TX":
        values = tx_values(parcel, rules)
    elif state == "CA":
        values = ca_values(parcel, rules)
    else:
        values = fl_values(parcel, rules)
    tolerance = parcel["ca"]["tolerance"] if parcel["ca"] is not None else Fraction(0)
    for e, (year, expected, note) in zip(parcel["years"], values):
        if year == parcel["years"][0]["tax_year"] and state != "CA":
            continue
        stated = e["stated_value"]
        if stated is not None:
            mismatch = abs(stated - expected) > tolerance if state == "CA" else round_cent(stated) != round_cent(expected)
            if mismatch:
                out.append(Finding(str(year), CHECKS[state], "error", NAMES[state] + " stated " + fmt(stated) + ", expected " + fmt(expected) + " (" + note + ")"))
        factor = rules["ca_factors"].get(year)
        if state == "CA" and e["stated_factor"] is not None and year > parcel["ca"]["base_year"] and factor is not None and e["stated_factor"] != factor:
            out.append(Finding(str(year), CHECKS[state], "warning", "factor stated " + str(float(e["stated_factor"])) + " differs from the table factor " + str(float(factor)) + " for " + label(year)))
    port = parcel["fl_port"]
    if port is not None:
        expected, note = portability(port, rules)
        if port["stated"] is not None and round_cent(port["stated"]) != round_cent(expected):
            out.append(Finding(str(port["roll_year"]), "fl-portability", "error", "assessed value stated " + fmt(port["stated"]) + ", expected " + fmt(expected) + " (" + note + ")"))
    return out
