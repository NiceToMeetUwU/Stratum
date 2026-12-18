"""Zero-build JS syntax check: parses every .js file under web/ (the app and web/dev) with esprima.

Usage:  .venv\\Scripts\\python scripts\\check_js.py
Note: esprima supports up to ES2018, so the codebase avoids optional chaining (?.),
nullish coalescing (??) and class fields. See CONTRIBUTING.md.
"""
import pathlib
import sys

import esprima

ROOT = pathlib.Path(__file__).resolve().parent.parent / "web"


def main() -> int:
    failures = 0
    files = sorted(ROOT.rglob("*.js"))
    for path in files:
        try:
            esprima.parseModule(path.read_text(encoding="utf-8"))
        except Exception as exc:  # esprima.Error
            failures += 1
            print(f"FAIL {path.relative_to(ROOT.parent)}: {exc}")
    print(f"checked {len(files)} files, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
