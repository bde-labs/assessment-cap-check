# assessment-cap-check

Offline check of synthetic parcel values against Texas, California, and Florida assessment caps.

[![Checks](https://github.com/bde-labs/assessment-cap-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/assessment-cap-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on your own files
uvx --from git+https://github.com/bde-labs/assessment-cap-check assessment-cap-check --rules rules.json parcel.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/assessment-cap-check
assessment-cap-check --rules rules.json parcel.json

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/assessment-cap-check.git && cd assessment-cap-check
python3 -B -m assessment_cap_check --rules samples/rules.json samples/ok_tx.json
```

The bundled sample exits 0:

```
files: 1, years: 3, errors: 0, warnings: 0
```

The command is `python3 -B -m assessment_cap_check --rules RULES.json [--json] PARCEL...`. `--bogus`, a missing rules file, or no parcel path exits 2. Exit 1 when any finding is an error.

An offline tool that rechecks the capped assessed values of made-up property parcels against the published cap rules of three states. It reads a rules file and one JSON parcel history per file and prints findings. It makes no network calls and writes no files.

This checks arithmetic against published caps, on made-up data. It is not tax advice and it does not decide tax liability, exemptions or appeals. Real parcels, owners and addresses are never used.

## Run

    python3 -B -m assessment_cap_check --rules RULES.json [--json] PARCEL...

Exit 0: no errors. Exit 1: at least one `error` finding. Exit 2: bad usage or unreadable input (message on stderr). See `samples/` for the rules file (`rules.json`, a synthetic copy of public figures with sources) and for clean (`ok_*.json`) and drifted (`bad_*.json`) parcels.

## Checks

- `tx-caps` (Tex. Tax Code 23.23 and 23.231): appraised value = the lesser of market value and last year's appraised value times (1 + cap) plus new improvements. The 10% residence homestead cap starts the tax year after the first homestead year. The 20% circuit breaker applies to non-homestead parcels that are not specially appraised and whose market value in the first qualifying tax year is at or below that year's threshold; it starts the tax year after the first January 1 owned (owners from before 2023 count from 2023-01-01) and ends with tax year 2026 (23.231(k)), so a 2027 value is market value. Stated and expected values are compared after rounding half-up to the nearest cent.
- `ca-factored-base` (Cal. Rev. & Tax. Code 51): factored base year value = base year value times each later year's factor from the rules table; taxable value = the lesser of that and market value every year (Proposition 8), so a recovery can go back up to the factored base in one year. A stated factor that differs from the table is a `warning`. Differences within the parcel's `tolerance` (default 1 dollar) are ignored; `rounding` may be `dollar_each_year`.
- `fl-soh` (Fla. Stat. 193.155 and Art. VII s. 4): homestead assessed value = the lesser of just value and last year's assessed value times (1 + that year's cap) plus new improvements, starting the year after the exemption begins, reset to just value after a change of ownership. Non-homestead non-school levies use the 10% cap through 2026 and 5% from 2027, also adding new improvements before the just-value ceiling; school levies are not capped. Stated and expected values are compared after rounding half-up to the nearest cent.
- `fl-portability` (193.155(8)): needs a homestead exemption on January 1 of one of the 3 preceding years, and before the 2027 roll the prior homestead must be the immediate one. A larger home gets new just value minus the lesser of 500,000 and the prior benefit; a smaller home gets new just value times prior assessed over prior just, raised so just minus assessed is at most 500,000. Stated and expected portability values are compared after rounding half-up to the nearest cent.

## Input

A parcel has `state` (TX, CA or FL), `kind` (`homestead` or `non_homestead`), `years` (increasing tax years with `market_value` and optional `new_improvements`, `owner_since`, `homestead_since`, `special_appraisal`, `change_of_ownership`, `stated_value`, `stated_factor`), and for California a `ca` object, for Florida optional `fl_port`. The first year of a Texas or Florida history is the starting value (its `stated_value`, else its market value). A tax year with no row in the rules file, years out of order, a negative value or a missing key is exit 2.

## Contributing

Bug reports and sanitized parcel fixtures are welcome. Open an [issue](https://github.com/bde-labs/assessment-cap-check/issues) or start a [discussion](https://github.com/bde-labs/assessment-cap-check/discussions). Run `bash check` from the repository root to verify all tests offline.
