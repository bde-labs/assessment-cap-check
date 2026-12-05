import contextlib
import copy
import io
import json
import os
import unittest
from fractions import Fraction
from typing import Any, Dict, List, Optional, Tuple

from assessment_cap_check import cli
from assessment_cap_check.checks import audit
from assessment_cap_check.load import load_parcel, load_rules
from assessment_cap_check.model import Finding, InputError, fmt, round_cent, round_dollar

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(os.path.dirname(HERE), "samples")
NL = chr(10)


def read_sample(name: str) -> str:
    with open(os.path.join(SAMPLES, name), encoding="utf-8") as fh:
        return fh.read()


RULES = load_rules(read_sample("rules.json"))


def entry(year: int, market: str, stated: Optional[str] = None, **extra: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {"tax_year": year, "market_value": market}
    if stated is not None:
        out["stated_value"] = stated
    out.update(extra)
    return out


def parcel(state: str, kind: str, years: List[Dict[str, Any]], **extra: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {"state": state, "kind": kind, "years": years}
    out.update(extra)
    return out


def check(doc: Dict[str, Any], rules: Optional[Dict[str, Any]] = None) -> List[Finding]:
    return audit(load_parcel(json.dumps(doc)), rules or RULES)


def messages(doc: Dict[str, Any]) -> List[str]:
    return [f.message.split(" (")[0] for f in check(doc)]


def tx_home(prior: str, market: str, new: int, stated: str, since: str = "2020-06-01") -> Dict[str, Any]:
    return parcel("TX", "homestead", [entry(2025, prior, prior, homestead_since=since), entry(2026, market, stated, new_improvements=new)])


def breaker(owner: str, years: List[Dict[str, Any]]) -> Dict[str, Any]:
    first = dict(years[0], owner_since=owner)
    return parcel("TX", "non_homestead", [first] + years[1:])


def ca(base: int, value: str, years: List[Dict[str, Any]], **extra: Any) -> Dict[str, Any]:
    return parcel("CA", "homestead", years, ca=dict({"base_year": base, "base_year_value": value}, **extra))


def fl_port(roll: int, immediate: bool, **over: Any) -> Dict[str, Any]:
    port: Dict[str, Any] = {"prior_just": "400000", "prior_assessed": "250000", "prior_homestead_jan1_years": [roll - 1], "immediate": immediate, "new_just": "500000", "roll_year": roll}
    port.update(over)
    return parcel("FL", "homestead", [entry(2025, "1", "1", homestead_since="2020-01-01")], fl_port=port)


def expected_of(doc: Dict[str, Any]) -> str:
    found = [f for f in check(doc) if f.check == "fl-portability"]
    return found[0].message if found else "ok"


def run(argv: List[str], files: Optional[Dict[str, bytes]] = None) -> Tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()

    def reader(path: str) -> bytes:
        if files is None or path not in files:
            raise OSError(path)
        return files[path]

    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv, reader if files is not None else None)
    return code, out.getvalue(), err.getvalue()


def bad(doc: Any) -> str:
    try:
        load_parcel(doc if isinstance(doc, str) else json.dumps(doc))
    except InputError as exc:
        return str(exc)
    return "NO ERROR"


class TexasTests(unittest.TestCase):
    def test_tx_homestead_cap_with_improvements(self) -> None:
        self.assertEqual(check(tx_home("300000", "360000", 20000, "350000")), [])
        self.assertEqual(messages(tx_home("300000", "360000", 20000, "360000")), ["appraised value stated 360000.00, expected 350000.00"])

    def test_tx_homestead_cap_starts_year_after_exemption(self) -> None:
        doc = parcel("TX", "homestead", [entry(2024, "300000", "300000", homestead_since="2025-03-01"), entry(2025, "360000", "330000"), entry(2026, "400000", "396000")])
        self.assertEqual(messages(doc), ["appraised value stated 330000.00, expected 360000.00"])
        doc["years"][1]["stated_value"] = "360000"
        self.assertEqual(check(doc), [])

    def test_tx_circuit_breaker_20_pct(self) -> None:
        doc = breaker("2023-02-01", [entry(2025, "1000000", "1000000"), entry(2026, "1300000", "1200000")])
        self.assertEqual(check(doc), [])
        doc["years"][1]["stated_value"] = "1300000"
        self.assertEqual(messages(doc), ["appraised value stated 1300000.00, expected 1200000.00"])

    def test_tx_circuit_breaker_threshold_first_year(self) -> None:
        doc = breaker("2024-06-01", [entry(2025, "5000000", "5000000"), entry(2026, "5330000", "5330000")])
        self.assertEqual(check(doc), [])
        doc["years"][1]["market_value"] = "5320000"
        doc["years"][1]["stated_value"] = "5320000"
        self.assertEqual(check(doc), [])
        doc["years"][0]["market_value"] = "4000000"
        doc["years"][0]["stated_value"] = "4000000"
        self.assertEqual(messages(doc), ["appraised value stated 5320000.00, expected 4800000.00"])

    def test_tx_circuit_breaker_pre_2023_owner_starts_2024(self) -> None:
        doc = breaker("2015-01-01", [entry(2023, "1000000", "1000000"), entry(2024, "1500000", "1200000"), entry(2025, "1500000", "1440000")])
        self.assertEqual(check(doc), [])
        early = breaker("2015-01-01", [entry(2022, "1000000", "1000000"), entry(2023, "1500000", "1200000")])
        self.assertEqual(messages(early), ["appraised value stated 1200000.00, expected 1500000.00"])

    def test_tx_circuit_breaker_sunset_2027(self) -> None:
        doc = breaker("2020-01-01", [entry(2026, "1000000", "1000000"), entry(2027, "1500000", "1200000")])
        found = check(doc)
        self.assertEqual([f.message for f in found], ["appraised value stated 1200000.00, expected 1500000.00 (market value, the circuit breaker ended on 2026-12-31)"])
        doc["years"][1]["stated_value"] = "1500000"
        self.assertEqual(check(doc), [])

    def test_tx_circuit_breaker_needs_owner_before_start_and_no_special_appraisal(self) -> None:
        late = breaker("2025-03-01", [entry(2025, "1000000", "1000000"), entry(2026, "1300000", "1200000")])
        self.assertEqual(messages(late), ["appraised value stated 1200000.00, expected 1300000.00"])
        special = breaker("2020-01-01", [entry(2025, "1000000", "1000000"), entry(2026, "1300000", "1200000", special_appraisal=True)])
        self.assertEqual(messages(special), ["appraised value stated 1200000.00, expected 1300000.00"])

    def test_tx_cap_never_exceeds_market_value(self) -> None:
        self.assertEqual(check(tx_home("300000", "310000", 0, "310000")), [])
        self.assertEqual(check(tx_home("300000", "250000", 0, "250000")), [])

    def test_tx_circuit_breaker_requires_qualifying_year_value(self) -> None:
        full = breaker("2020-01-01", [entry(2024, "4900000", "4900000"), entry(2025, "5100000", "5100000"), entry(2026, "6500000", "6120000")])
        self.assertEqual(check(full), [])
        trimmed = breaker("2020-01-01", [entry(2025, "5100000", "5100000"), entry(2026, "6500000", "6120000")])
        with self.assertRaisesRegex(InputError, "years: missing first qualifying year 2024"):
            check(trimmed)
        code, out, err = run(["--rules", "r", "p"], {"r": read_sample("rules.json").encode(), "p": json.dumps(trimmed).encode()})
        self.assertEqual((code, out), (2, ""))
        self.assertIn("missing first qualifying year 2024", err)

    def test_tx_circuit_breaker_honors_valid_from(self) -> None:
        raw_rules = json.loads(read_sample("rules.json"))
        raw_rules["tx"]["circuit_breaker"]["valid_from"] = "2026-01-01"
        later_rules = load_rules(json.dumps(raw_rules))
        before = breaker("2020-01-01", [entry(2023, "1000000", "1000000"), entry(2024, "1500000", "1500000")])
        self.assertEqual(check(before, later_rules), [])
        at_start = breaker("2020-01-01", [entry(2025, "1000000", "1000000"), entry(2026, "1500000", "1200000")])
        self.assertEqual(check(at_start, later_rules), [])
        mid_year = json.loads(read_sample("rules.json"))
        mid_year["tx"]["circuit_breaker"]["valid_from"] = "2025-07-01"
        mid_rules = load_rules(json.dumps(mid_year))
        pre_mid = breaker("2020-01-01", [entry(2024, "1000000", "1000000"), entry(2025, "1500000", "1500000")])
        self.assertEqual(check(pre_mid, mid_rules), [])
        on_mid = breaker("2020-01-01", [entry(2025, "1000000", "1000000"), entry(2026, "1500000", "1200000")])
        self.assertEqual(check(on_mid, mid_rules), [])

    def test_tx_values_compare_at_cent_precision(self) -> None:
        self.assertEqual(check(tx_home("200000.01", "250000", 0, "220000.01")), [])
        self.assertEqual(check(tx_home("200000.01", "250000", 0, "220000.011")), [])
        self.assertEqual(messages(tx_home("200000.01", "250000", 0, "220000.02")), ["appraised value stated 220000.02, expected 220000.01"])


class CaliforniaTests(unittest.TestCase):
    def test_ca_factored_base_2020_to_2026(self) -> None:
        years = [entry(y, "900000", "557759.54") for y in range(2026, 2027)]
        self.assertEqual(check(ca(2020, "500000", years)), [])
        self.assertEqual(messages(ca(2020, "500000", [entry(2026, "900000", "557759.54")], tolerance="0")), ["taxable value stated 557759.54, expected 557759.54"])
        self.assertEqual(messages(ca(2020, "500000", [entry(2026, "900000", "557761")])), ["taxable value stated 557761.00, expected 557759.54"])
        self.assertEqual(fmt(Fraction("557759.5436")), "557759.54")

    def test_ca_rounding_each_year(self) -> None:
        doc = ca(2020, "500000", [entry(2026, "900000", "557759")], rounding="dollar_each_year", tolerance="0")
        self.assertEqual(messages(doc), ["taxable value stated 557759.00, expected 557760.00"])

    def test_ca_negative_factor_2010_11(self) -> None:
        self.assertEqual(check(ca(2009, "100000", [entry(2010, "150000", "99763")], tolerance="0")), [])

    def test_ca_prop8_lesser_and_restoration(self) -> None:
        years = [entry(2021, "480000", "480000"), entry(2022, "600000", "515283.60")]
        self.assertEqual(check(ca(2020, "500000", years)), [])
        years[1]["stated_value"] = "489600"
        self.assertEqual(messages(ca(2020, "500000", years)), ["taxable value stated 489600.00, expected 515283.60"])

    def test_ca_stated_factor_warns_when_it_differs_from_the_table(self) -> None:
        doc = ca(2020, "500000", [entry(2021, "600000", "505180", stated_factor="1.0204")])
        found = check(doc)
        self.assertEqual([(f.severity, f.message) for f in found], [("warning", "factor stated 1.0204 differs from the table factor 1.01036 for 2021-22")])

    def test_ca_base_year_itself_is_checked(self) -> None:
        self.assertEqual(messages(ca(2020, "500000", [entry(2020, "450000", "500000")], tolerance="0")), ["taxable value stated 500000.00, expected 450000.00"])


class FloridaTests(unittest.TestCase):
    def test_fl_soh_2026_cap_2_7_pct(self) -> None:
        doc = parcel("FL", "homestead", [entry(2025, "250000", "200000", homestead_since="2020-06-01"), entry(2026, "250000", "205400")])
        self.assertEqual(check(doc), [])
        doc["years"][1]["stated_value"] = "206000"
        self.assertEqual(messages(doc), ["assessed value stated 206000.00, expected 205400.00"])

    def test_fl_soh_new_improvements_and_subsequent_basis(self) -> None:
        doc = parcel("FL", "homestead", [entry(2025, "250000", "200000", homestead_since="2020-06-01"), entry(2026, "300000", "255400", new_improvements="50000")])
        self.assertEqual(check(doc), [])
        doc["years"][1]["stated_value"] = "205400"
        self.assertEqual(messages(doc), ["assessed value stated 205400.00, expected 255400.00"])
        capped = parcel("FL", "homestead", [entry(2025, "250000", "200000", homestead_since="2020-06-01"), entry(2026, "240000", "240000", new_improvements="50000")])
        self.assertEqual(check(capped), [])
        multi = parcel("FL", "homestead", [entry(2024, "250000", "200000", homestead_since="2020-06-01"), entry(2025, "300000", "255800", new_improvements="50000"), entry(2026, "320000", "262706.60")])
        self.assertEqual(check(multi), [])

    def test_fl_nonhomestead_new_improvements(self) -> None:
        years = [entry(2025, "200000", "100000"), entry(2026, "200000", "135000", new_improvements="25000"), entry(2027, "200000", "141750")]
        self.assertEqual(check(parcel("FL", "non_homestead", years, levy="non_school")), [])
        ceiling = [entry(2025, "200000", "100000"), entry(2026, "130000", "130000", new_improvements="25000")]
        self.assertEqual(check(parcel("FL", "non_homestead", ceiling, levy="non_school")), [])

    def test_fl_change_of_ownership_resets_to_just(self) -> None:
        doc = parcel("FL", "homestead", [entry(2025, "250000", "200000", homestead_since="2020-06-01"), entry(2026, "260000", "260000", change_of_ownership=True)])
        self.assertEqual(check(doc), [])
        doc["years"][1]["stated_value"] = "205400"
        self.assertEqual(messages(doc), ["assessed value stated 205400.00, expected 260000.00"])

    def test_fl_nonhomestead_10_then_5_pct_nonschool_only(self) -> None:
        years = [entry(2025, "300000", "100000"), entry(2026, "300000", "110000"), entry(2027, "300000", "115500")]
        self.assertEqual(check(parcel("FL", "non_homestead", years, levy="non_school")), [])
        school = [entry(2025, "300000", "100000"), entry(2026, "300000", "300000")]
        self.assertEqual(check(parcel("FL", "non_homestead", school, levy="school")), [])
        wrong = [entry(2025, "300000", "100000"), entry(2026, "300000", "110000"), entry(2027, "300000", "121000")]
        self.assertEqual(messages(parcel("FL", "non_homestead", wrong, levy="non_school")), ["assessed value stated 121000.00, expected 115500.00"])

    def test_fl_port_upsizing(self) -> None:
        self.assertEqual(expected_of(fl_port(2027, True, stated_assessed="350000")), "ok")
        self.assertEqual(expected_of(fl_port(2027, True, stated_assessed="400000")), "assessed value stated 400000.00, expected 350000.00 (portability for a larger home)")

    def test_fl_port_upsizing_limit(self) -> None:
        doc = fl_port(2027, True, prior_just="900000", prior_assessed="300000", new_just="1200000", stated_assessed="700000")
        self.assertEqual(expected_of(doc), "ok")

    def test_fl_port_downsizing(self) -> None:
        self.assertEqual(expected_of(fl_port(2027, True, new_just="300000", stated_assessed="187500")), "ok")

    def test_fl_port_downsizing_limit(self) -> None:
        doc = fl_port(2027, True, prior_just="2000000", prior_assessed="800000", new_just="1500000", stated_assessed="1000000")
        self.assertEqual(expected_of(doc), "ok")
        doc["fl_port"]["stated_assessed"] = "600000"
        self.assertEqual(expected_of(doc), "assessed value stated 600000.00, expected 1000000.00 (portability for a smaller home)")

    def test_fl_port_non_immediate_prior_2026_vs_2027(self) -> None:
        self.assertEqual(expected_of(fl_port(2026, False, stated_assessed="350000")), "assessed value stated 350000.00, expected 500000.00 (just value, before the 2027 roll the prior homestead must be the immediate one)")
        self.assertEqual(expected_of(fl_port(2027, False, stated_assessed="350000")), "ok")

    def test_fl_port_needs_a_homestead_in_the_3_preceding_years(self) -> None:
        self.assertEqual(expected_of(fl_port(2027, True, prior_homestead_jan1_years=[2024], stated_assessed="350000")), "ok")
        self.assertEqual(expected_of(fl_port(2027, True, prior_homestead_jan1_years=[2023, 2027], stated_assessed="500000")), "ok")
        self.assertEqual(expected_of(fl_port(2027, True, prior_homestead_jan1_years=[2023], stated_assessed="350000")), "assessed value stated 350000.00, expected 500000.00 (just value, no prior homestead exemption on January 1 of the 3 preceding years)")

    def test_fl_port_equal_just_values_count_as_larger(self) -> None:
        self.assertEqual(expected_of(fl_port(2027, True, new_just="400000", stated_assessed="250000")), "ok")

    def test_fl_port_downsizing_rounds_to_cents(self) -> None:
        self.assertEqual(expected_of(fl_port(2027, True, prior_just="300000", prior_assessed="100000", new_just="100000", stated_assessed="33333.33")), "ok")
        self.assertEqual(expected_of(fl_port(2027, True, prior_just="300000", prior_assessed="100000", new_just="100000", stated_assessed="33333.333333")), "ok")
        self.assertEqual(expected_of(fl_port(2027, True, prior_just="300000", prior_assessed="100000", new_just="100000", stated_assessed="33333.34")), "assessed value stated 33333.34, expected 33333.33 (portability for a smaller home)")
        self.assertEqual(expected_of(fl_port(2027, True, prior_just="300000", prior_assessed="200000", new_just="100000", stated_assessed="66666.67")), "ok")
        self.assertEqual(expected_of(fl_port(2027, True, prior_just="300000", prior_assessed="200000", new_just="100000", stated_assessed="66666.66")), "assessed value stated 66666.66, expected 66666.67 (portability for a smaller home)")

    def test_fl_soh_values_compare_at_cent_precision(self) -> None:
        doc = parcel("FL", "homestead", [entry(2025, "250000", "200001", homestead_since="2020-06-01"), entry(2026, "250000", "205401.03")])
        self.assertEqual(check(doc), [])
        doc["years"][1]["stated_value"] = "205401.027"
        self.assertEqual(check(doc), [])
        doc["years"][1]["stated_value"] = "205401.02"
        self.assertEqual(messages(doc), ["assessed value stated 205401.02, expected 205401.03"])


class InputTests(unittest.TestCase):
    def test_unknown_rule_year_exit_2(self) -> None:
        ca_doc = ca(2020, "500000", [entry(2030, "600000", "1")])
        self.assertEqual(run(["--rules", "r", "p"], {"r": read_sample("rules.json").encode(), "p": json.dumps(ca_doc).encode()}), (2, "", "error: p: ca.factors: no row for assessment year 2027-28" + NL))
        fl_doc = parcel("FL", "homestead", [entry(2029, "1", "1", homestead_since="2020-01-01"), entry(2030, "1", "1")])
        self.assertEqual(run(["--rules", "r", "p"], {"r": read_sample("rules.json").encode(), "p": json.dumps(fl_doc).encode()}), (2, "", "error: p: fl.soh_cap_pct: no row for tax year 2030" + NL))

    def test_bad_parcels(self) -> None:
        self.assertEqual(bad(parcel("NY", "homestead", [])), "state: must be one of TX, CA, FL")
        self.assertEqual(bad(parcel("TX", "homestead", [])), "years: must not be empty")
        self.assertEqual(bad(parcel("TX", "homestead", [entry(2025, "-1", homestead_since="2020-01-01")])), "years[0].market_value: must not be below 0")
        self.assertEqual(bad(parcel("TX", "homestead", [entry(2025, "1", homestead_since="2020-01-01"), entry(2025, "1")])), "years[1].tax_year: years must be in increasing order")
        self.assertEqual(bad(parcel("TX", "homestead", [entry(2025, "1", homestead_since="2020-01-01"), entry(2027, "1")])), "years[1].tax_year: years must be consecutive")
        self.assertEqual(bad(parcel("TX", "homestead", [entry(2025, "1")])), "years[0]: homestead_since is required for a homestead parcel")
        self.assertEqual(bad(parcel("TX", "non_homestead", [entry(2025, "1")])), "years[0]: owner_since is required for a non-homestead parcel")
        self.assertEqual(bad(parcel("FL", "non_homestead", [entry(2025, "1")])), "levy: must be school or non_school for a Florida non-homestead parcel")
        self.assertEqual(bad(parcel("CA", "homestead", [entry(2025, "1")])), "ca: required for a California parcel")
        self.assertEqual(bad(parcel("TX", "homestead", [entry(2025, "1", homestead_since="2020-01-01")], ca={})), "ca: only a California parcel may have ca")
        self.assertEqual(bad(ca(2026, "1", [entry(2025, "1")])), "ca.base_year: is after the first tax year")
        self.assertEqual(bad(parcel("TX", "homestead", [entry(2025, "1", homestead_since="2020-13-01")])), "years[0].homestead_since: must be a real date")
        self.assertEqual(bad(parcel("TX", "homestead", [entry(2025, 1.5, homestead_since="2020-01-01")])), "NO ERROR")
        self.assertEqual(bad(parcel("TX", "homestead", [entry(2025, True, homestead_since="2020-01-01")])), "years[0].market_value: must be a number")
        self.assertEqual(bad(parcel("TX", "homestead", [entry(2025, "1/3", homestead_since="2020-01-01")])), "years[0].market_value: must be a number")
        self.assertEqual(bad(parcel("TX", "homestead", [entry(2025, "0.1234567", homestead_since="2020-01-01")])), "years[0].market_value: more than 6 decimal places")
        self.assertEqual(bad(parcel("TX", "homestead", [entry(2025, "1", homestead_since="2020-01-01", extra=1)])), "years[0]: unknown key extra")
        self.assertEqual(bad(parcel("TX", "homestead", [entry(2025, "1e5", homestead_since="2020-01-01")])), "years[0].market_value: must be a number")
        self.assertEqual(bad('{"state": "TX", "kind": "homestead", "years": [{"tax_year": 2025, "market_value": 1e5}]}'), "invalid JSON")
        self.assertEqual(bad(parcel("TX", "homestead", [entry(2025, " 1", homestead_since="2020-01-01")])), "years[0].market_value: must be a number")
        self.assertEqual(bad("[]"), "file: must be an object")
        self.assertEqual(bad("{"), "invalid JSON")

    def test_bad_portability(self) -> None:
        doc = fl_port(2027, True, prior_assessed="500000")
        self.assertEqual(bad(doc), "fl_port: prior_just must be above 0 and at least prior_assessed")
        wrong = parcel("TX", "homestead", [entry(2025, "1", homestead_since="2020-01-01")], fl_port=fl_port(2027, True)["fl_port"])
        self.assertEqual(bad(wrong), "fl_port: only a Florida parcel may have fl_port")

    def test_bad_rules(self) -> None:
        good = json.loads(read_sample("rules.json"))
        for mutate, why in (
            (lambda d: d.pop("fl"), "rules: missing key fl"),
            (lambda d: d["ca"]["factors"].update({"2026": "1"}), "ca.factors: keys must look like 2026-27"),
            (lambda d: d["ca"]["factors"].update({"2026-28": "1"}), "ca.factors: keys must look like 2026-27"),
            (lambda d: d["ca"]["factors"].update({"\u00b2026-27": "1"}), "ca.factors: keys must look like 2026-27"),
            (lambda d: d["ca"]["factors"].update({"2026-2\u00b2": "1"}), "ca.factors: keys must look like 2026-27"),
            (lambda d: d["ca"]["factors"].update({"\u0662\u0660\u0662\u0666-\u0662\u0667": "1"}), "ca.factors: keys must look like 2026-27"),
            (lambda d: d["tx"].update({"extra": 1}), "tx: unknown key extra"),
            (lambda d: d["tx"]["circuit_breaker"]["thresholds"].update({"26": 1}), "tx.circuit_breaker.thresholds: keys must be four-digit years"),
            (lambda d: d["tx"]["circuit_breaker"]["thresholds"].update({"\u00b2024": 1}), "tx.circuit_breaker.thresholds: keys must be four-digit years"),
            (lambda d: d["fl"]["soh_cap_pct"].update({"\u00b2024": "3"}), "fl.soh_cap_pct: keys must be four-digit years"),
            (lambda d: d["fl"]["soh_cap_pct"].update({"\u0662\u0660\u0662\u0664": "3"}), "fl.soh_cap_pct: keys must be four-digit years"),
            (lambda d: d["fl"]["nonhomestead_nonschool_cap_pct"].append({"pct": "x"}), "fl.nonhomestead_nonschool_cap_pct[2].pct: must be a number"),
        ):
            doc = copy.deepcopy(good)
            mutate(doc)
            try:
                load_rules(json.dumps(doc))
                got = "NO ERROR"
            except InputError as exc:
                got = str(exc)
            self.assertEqual(got, why)

    def test_money_formatting(self) -> None:
        self.assertEqual(fmt(Fraction(1, 3)), "0.33")
        self.assertEqual(fmt(Fraction(5, 1000)), "0.01")
        self.assertEqual(fmt(Fraction(-5, 1000)), "-0.01")
        self.assertEqual(fmt(Fraction(-1, 1000)), "0.00")
        self.assertEqual(round_cent(Fraction(100000, 3)), Fraction(3333333, 100))
        self.assertEqual(round_cent(Fraction(5, 1000)), Fraction(1, 100))
        self.assertEqual(round_cent(Fraction(-5, 1000)), Fraction(-1, 100))
        self.assertEqual(round_dollar(Fraction(1, 2)), 1)
        self.assertEqual(round_dollar(Fraction(499, 1000)), 0)


class CliTests(unittest.TestCase):
    def files(self) -> Dict[str, bytes]:
        return {name: read_sample(name).encode() for name in sorted(os.listdir(SAMPLES))}

    def test_cli_clean_sample_exit_0(self) -> None:
        argv = ["--rules", "rules.json", "ok_tx.json", "ok_ca.json", "ok_fl.json"]
        self.assertEqual(run(argv, self.files()), (0, "files: 3, years: 9, errors: 0, warnings: 0" + NL, ""))

    def test_cli_bad_sample_exit_1(self) -> None:
        argv = ["--rules", "rules.json", "bad_tx.json", "bad_ca.json", "bad_fl.json"]
        code, out, err = run(argv, self.files())
        self.assertEqual((code, err), (1, ""))
        self.assertIn("bad_tx.json: 2026 tx-caps error: appraised value stated 1300000.00, expected 1200000.00 (circuit breaker (Tax Code 23.231))", out)
        self.assertIn("bad_ca.json: 2021 ca-factored-base warning: factor stated 1.0204 differs from the table factor 1.01036 for 2021-22", out)
        self.assertTrue(out.endswith("files: 3, years: 7, errors: 5, warnings: 1" + NL))

    def test_json_output(self) -> None:
        code, out, err = run(["--json", "--rules", "rules.json", "bad_ca.json"], self.files())
        self.assertEqual((code, err), (1, ""))
        data = json.loads(out)
        self.assertEqual((data["files"], data["years"], data["errors"], data["warnings"]), (1, 2, 1, 1))
        self.assertEqual(data["findings"][0]["check"], "ca-factored-base")

    def test_usage_errors(self) -> None:
        usage = "error: expected --rules RULES.json [--json] PARCEL..." + NL
        for argv in ([], ["a"], ["--rules", "r"], ["--rules"], ["--rules", "--json", "a"], ["--rules", "r", "--rules", "r", "a"], ["--bogus", "a"], ["--rules", "r", "--json", "--json", "a"], ["--rules", "r", ""]):
            self.assertEqual(run(argv, {"r": b"{}", "a": b"{}"}), (2, "", usage))

    def test_file_errors(self) -> None:
        rules = read_sample("rules.json").encode()
        self.assertEqual(run(["--rules", "r", "a"], {"r": rules}), (2, "", "error: a: cannot read file" + NL))
        self.assertEqual(run(["--rules", "r", "a"], {"a": b"{}"}), (2, "", "error: r: cannot read file" + NL))
        self.assertEqual(run(["--rules", "r", "a"], {"r": rules, "a": bytes([255])}), (2, "", "error: a: not valid UTF-8" + NL))
        self.assertEqual(run(["--rules", "r", "a"], {"r": rules, "a": b"x" * 1000001}), (2, "", "error: a: larger than 1000000 bytes" + NL))
        self.assertEqual(run(["--rules", "r", "a"], {"r": b"[]", "a": b"{}"}), (2, "", "error: r: rules: must be an object" + NL))

    def test_output_is_ascii(self) -> None:
        odd = chr(233) + ".json"
        files = self.files()
        files[odd] = files["ok_tx.json"]
        self.assertEqual(run(["--rules", "rules.json", odd], files), (0, "files: 1, years: 3, errors: 0, warnings: 0" + NL, ""))
        self.assertEqual(run(["--rules", "rules.json", chr(233)], files), (2, "", "error: ?: cannot read file" + NL))


if __name__ == "__main__":
    unittest.main()
