import json
import sys
from typing import Any, Callable, Dict, List, Optional

from .checks import audit
from .load import load_parcel, load_rules, read_text
from .model import MAX_BYTES, NL, InputError

USAGE = "error: expected --rules RULES.json [--json] PARCEL..."


def read_file(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read(MAX_BYTES + 1)


def ascii_text(value: str) -> str:
    return "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in value)


def main(argv: List[str], read: Optional[Callable[[str], bytes]] = None) -> int:
    reader = read or read_file
    as_json = False
    rules_path: Optional[str] = None
    paths: List[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--json" and not as_json:
            as_json = True
        elif a == "--rules" and rules_path is None and i + 1 < len(argv) and not argv[i + 1].startswith("--"):
            rules_path = argv[i + 1]
            i += 1
        elif a.startswith("--") or a == "":
            sys.stderr.write(USAGE + NL)
            return 2
        else:
            paths.append(a)
        i += 1
    if rules_path is None or not paths or rules_path == "":
        sys.stderr.write(USAGE + NL)
        return 2
    current = rules_path
    rows: List[Dict[str, Any]] = []
    years = 0
    try:
        rules = load_rules(read_text(reader(rules_path), MAX_BYTES))
        for p in paths:
            current = p
            parcel = load_parcel(read_text(reader(p), MAX_BYTES))
            years += len(parcel["years"])
            for f in audit(parcel, rules):
                rows.append({"file": p, "year": f.year, "check": f.check, "severity": f.severity, "message": f.message})
    except OSError:
        sys.stderr.write("error: " + ascii_text(current) + ": cannot read file" + NL)
        return 2
    except InputError as exc:
        sys.stderr.write("error: " + ascii_text(current) + ": " + ascii_text(str(exc)) + NL)
        return 2
    errors = sum(1 for r in rows if r["severity"] == "error")
    warnings = sum(1 for r in rows if r["severity"] == "warning")
    if as_json:
        print(json.dumps({"findings": rows, "files": len(paths), "years": years, "errors": errors, "warnings": warnings}, sort_keys=True))
    else:
        for r in rows:
            print(ascii_text(r["file"] + ": " + r["year"] + " " + r["check"] + " " + r["severity"] + ": " + r["message"]))
        print("files: " + str(len(paths)) + ", years: " + str(years) + ", errors: " + str(errors) + ", warnings: " + str(warnings))
    return 1 if errors else 0


def main_cli() -> int:
    return main(sys.argv[1:])
