import json
from datetime import date
from fractions import Fraction
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .model import MAX_ITEMS, InputError, parse_date, to_frac, to_year

STATES = ("TX", "CA", "FL")
KINDS = ("homestead", "non_homestead")
LEVIES = ("school", "non_school")
OPTIONAL_ENTRY = ("new_improvements", "owner_since", "homestead_since", "special_appraisal", "change_of_ownership", "stated_value", "stated_factor")


def read_text(raw: bytes, limit: int) -> str:
    if len(raw) > limit:
        raise InputError("larger than " + str(limit) + " bytes")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("not valid UTF-8")


def decimal_text(text: str) -> Fraction:
    if "e" in text or "E" in text:
        raise ValueError("exponent")
    return Fraction(text)


def parse_json(text: str) -> Any:
    try:
        return json.loads(text, parse_float=decimal_text)
    except (ValueError, RecursionError):
        raise InputError("invalid JSON")


def obj(v: Any, where: str, required: Sequence[str], optional: Sequence[str] = ()) -> Dict[str, Any]:
    if not isinstance(v, dict):
        raise InputError(where + ": must be an object")
    for k in required:
        if k not in v:
            raise InputError(where + ": missing key " + k)
    for k in v:
        if k not in required and k not in optional:
            raise InputError(where + ": unknown key " + str(k)[:40])
    return dict(v)


def items(v: Any, where: str) -> List[Any]:
    if not isinstance(v, list):
        raise InputError(where + ": must be a list")
    if len(v) > MAX_ITEMS:
        raise InputError(where + ": more than " + str(MAX_ITEMS) + " items")
    return v


def flag(v: Any, where: str) -> bool:
    if not isinstance(v, bool):
        raise InputError(where + ": must be true or false")
    return v


def choice(v: Any, where: str, allowed: Sequence[str]) -> str:
    if not isinstance(v, str) or v not in allowed:
        raise InputError(where + ": must be one of " + ", ".join(allowed))
    return v


def year_table(v: Any, where: str) -> Dict[int, Fraction]:
    if not isinstance(v, dict):
        raise InputError(where + ": must be an object")
    out: Dict[int, Fraction] = {}
    for k, val in v.items():
        if not isinstance(k, str) or len(k) != 4 or not k.isascii() or not k.isdigit():
            raise InputError(where + ": keys must be four-digit years")
        out[int(k)] = to_frac(val, where + "." + k)
    return out


def optional_date(v: Any, where: str) -> Optional[date]:
    return None if v is None else parse_date(v, where)


def load_rules(text: str) -> Dict[str, Any]:
    top = obj(parse_json(text), "rules", ("tx", "ca", "fl"))
    tx = obj(top["tx"], "tx", ("homestead_cap_pct", "circuit_breaker"), ("source",))
    cb = obj(tx["circuit_breaker"], "tx.circuit_breaker", ("cap_pct", "thresholds", "valid_from", "valid_to", "pre_2023_owners_count_from"), ("source",))
    ca = obj(top["ca"], "ca", ("factors",), ("source",))
    fl = obj(top["fl"], "fl", ("soh_cap_pct", "portability_limit", "immediate_prior_required_before_roll", "nonhomestead_nonschool_cap_pct"), ("source",))
    factors: Dict[int, Fraction] = {}
    if not isinstance(ca["factors"], dict):
        raise InputError("ca.factors: must be an object")
    for k, val in ca["factors"].items():
        ok = (
            isinstance(k, str)
            and len(k) == 7
            and k.isascii()
            and k[:4].isdigit()
            and k[4] == "-"
            and k[5:].isdigit()
            and int(k[5:]) == (int(k[:4]) + 1) % 100
        )
        if not ok:
            raise InputError("ca.factors: keys must look like 2026-27")
        factors[int(k[:4])] = to_frac(val, "ca.factors." + k, minimum=0)
    rows: List[Tuple[Optional[date], Optional[date], Fraction]] = []
    for i, raw in enumerate(items(fl["nonhomestead_nonschool_cap_pct"], "fl.nonhomestead_nonschool_cap_pct")):
        w = "fl.nonhomestead_nonschool_cap_pct[" + str(i) + "]"
        r = obj(raw, w, ("pct",), ("valid_from", "valid_to"))
        rows.append((optional_date(r.get("valid_from"), w + ".valid_from"), optional_date(r.get("valid_to"), w + ".valid_to"), to_frac(r["pct"], w + ".pct")))
    return {
        "tx_home_pct": to_frac(tx["homestead_cap_pct"], "tx.homestead_cap_pct"),
        "cb_pct": to_frac(cb["cap_pct"], "tx.circuit_breaker.cap_pct"),
        "cb_thresholds": year_table(cb["thresholds"], "tx.circuit_breaker.thresholds"),
        "cb_from": parse_date(cb["valid_from"], "tx.circuit_breaker.valid_from"),
        "cb_to": parse_date(cb["valid_to"], "tx.circuit_breaker.valid_to"),
        "cb_owner_floor": parse_date(cb["pre_2023_owners_count_from"], "tx.circuit_breaker.pre_2023_owners_count_from"),
        "ca_factors": factors,
        "fl_soh": year_table(fl["soh_cap_pct"], "fl.soh_cap_pct"),
        "fl_limit": to_frac(fl["portability_limit"], "fl.portability_limit"),
        "fl_immediate_before": to_year(fl["immediate_prior_required_before_roll"], "fl.immediate_prior_required_before_roll"),
        "fl_nonhomestead": rows,
    }


def load_entries(raw: Any, state: str, kind: str, levy: Optional[str]) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    owner: Optional[date] = None
    home: Optional[date] = None
    for i, re_ in enumerate(items(raw, "years")):
        w = "years[" + str(i) + "]"
        e = obj(re_, w, ("tax_year", "market_value"), OPTIONAL_ENTRY)
        year = to_year(e["tax_year"], w + ".tax_year")
        if entries and year <= entries[-1]["tax_year"]:
            raise InputError(w + ".tax_year: years must be in increasing order")
        if entries and state != "CA" and year != entries[-1]["tax_year"] + 1:
            raise InputError(w + ".tax_year: years must be consecutive")
        if "owner_since" in e:
            owner = optional_date(e["owner_since"], w + ".owner_since")
        if "homestead_since" in e:
            home = optional_date(e["homestead_since"], w + ".homestead_since")
        if state != "CA" and kind == "homestead" and home is None:
            raise InputError(w + ": homestead_since is required for a homestead parcel")
        if state == "TX" and kind == "non_homestead" and owner is None:
            raise InputError(w + ": owner_since is required for a non-homestead parcel")
        stated = e.get("stated_value")
        sfactor = e.get("stated_factor")
        entries.append({
            "tax_year": year,
            "market_value": to_frac(e["market_value"], w + ".market_value"),
            "new_improvements": to_frac(e.get("new_improvements", 0), w + ".new_improvements"),
            "owner_since": owner,
            "homestead_since": home,
            "special_appraisal": flag(e.get("special_appraisal", False), w + ".special_appraisal"),
            "change_of_ownership": flag(e.get("change_of_ownership", False), w + ".change_of_ownership"),
            "stated_value": None if stated is None else to_frac(stated, w + ".stated_value"),
            "stated_factor": None if sfactor is None else to_frac(sfactor, w + ".stated_factor"),
        })
    if not entries:
        raise InputError("years: must not be empty")
    return entries


def load_parcel(text: str) -> Dict[str, Any]:
    top = obj(parse_json(text), "file", ("state", "kind", "years"), ("levy", "ca", "fl_port"))
    state = choice(top["state"], "state", STATES)
    kind = choice(top["kind"], "kind", KINDS)
    levy = None if top.get("levy") is None else choice(top["levy"], "levy", LEVIES)
    if state == "FL" and kind == "non_homestead" and levy is None:
        raise InputError("levy: must be school or non_school for a Florida non-homestead parcel")
    parcel: Dict[str, Any] = {"state": state, "kind": kind, "levy": levy, "ca": None, "fl_port": None}
    parcel["years"] = load_entries(top["years"], state, kind, levy)
    if top.get("ca") is not None:
        if state != "CA":
            raise InputError("ca: only a California parcel may have ca")
        c = obj(top["ca"], "ca", ("base_year", "base_year_value"), ("rounding", "tolerance"))
        base = to_year(c["base_year"], "ca.base_year")
        if base > parcel["years"][0]["tax_year"]:
            raise InputError("ca.base_year: is after the first tax year")
        parcel["ca"] = {
            "base_year": base,
            "base_year_value": to_frac(c["base_year_value"], "ca.base_year_value"),
            "rounding": choice(c.get("rounding", "none"), "ca.rounding", ("none", "dollar_each_year")),
            "tolerance": to_frac(c.get("tolerance", 1), "ca.tolerance"),
        }
    elif state == "CA":
        raise InputError("ca: required for a California parcel")
    if top.get("fl_port") is not None:
        if state != "FL":
            raise InputError("fl_port: only a Florida parcel may have fl_port")
        p = obj(top["fl_port"], "fl_port", ("prior_just", "prior_assessed", "prior_homestead_jan1_years", "immediate", "new_just", "roll_year"), ("stated_assessed",))
        port: Dict[str, Any] = {
            "prior_just": to_frac(p["prior_just"], "fl_port.prior_just"),
            "prior_assessed": to_frac(p["prior_assessed"], "fl_port.prior_assessed"),
            "years": [to_year(y, "fl_port.prior_homestead_jan1_years") for y in items(p["prior_homestead_jan1_years"], "fl_port.prior_homestead_jan1_years")],
            "immediate": flag(p["immediate"], "fl_port.immediate"),
            "new_just": to_frac(p["new_just"], "fl_port.new_just"),
            "roll_year": to_year(p["roll_year"], "fl_port.roll_year"),
            "stated": None if p.get("stated_assessed") is None else to_frac(p["stated_assessed"], "fl_port.stated_assessed"),
        }
        if port["prior_just"] <= 0 or port["prior_assessed"] > port["prior_just"]:
            raise InputError("fl_port: prior_just must be above 0 and at least prior_assessed")
        parcel["fl_port"] = port
    return parcel
