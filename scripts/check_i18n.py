"""Zero-build i18n check for the web frontend.

Usage:  .venv\\Scripts\\python scripts\\check_i18n.py

1. Every dictionary passed to registerMessages (web/js/i18n/*.js and
   web/js/features/*/i18n.js) must define the same keys for 'en', 'zh-TW' and 'ja'.
   "<key>_one" singular variants are optional and ignored.
2. Every literal t('some.key') / ctx.t('some.key') call must name a key that exists.
   For keys built at runtime (t('core.role.' + role)) at least one key must start
   with the literal prefix.
"""
import pathlib
import sys

import esprima

ROOT = pathlib.Path(__file__).resolve().parent.parent
JS = ROOT / "web" / "js"
LANGS = ("en", "zh-TW", "ja")  # en first: the default language every other one must match


def _prop_name(prop):
    key = prop.key
    return key.value if key.type == "Literal" else key.name


def _dictionaries(tree):
    """Yield {lang: set(keys)} for every object literal that has one or more language objects (en, zh-TW, ja)."""
    stack = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack.extend(node)
            continue
        if not hasattr(node, "type"):
            continue
        if node.type == "ObjectExpression":
            langs = {}
            for prop in node.properties:
                if getattr(prop, "type", "") == "Property" and prop.value.type == "ObjectExpression":
                    name = _prop_name(prop)
                    if name in LANGS:
                        langs[name] = {_prop_name(p) for p in prop.value.properties
                                       if getattr(p, "type", "") == "Property"}
            if langs:
                yield langs
        for value in vars(node).values():
            if isinstance(value, list) or hasattr(value, "type"):
                stack.append(value)


def _t_calls(source):
    """Yield (line, key, is_prefix) for t('...') / ctx.t('...') calls (comments ignored)."""
    tokens = esprima.tokenize(source, {"loc": True})
    for i, tok in enumerate(tokens[:-2]):
        if tok.type != "Identifier" or tok.value != "t":
            continue
        prev = tokens[i - 1] if i else None
        if prev is not None and prev.value == ".":
            if i < 2 or tokens[i - 2].value != "ctx":
                continue  # some other object's .t()
        if tokens[i + 1].value != "(" or tokens[i + 2].type != "String":
            continue
        key = tokens[i + 2].value[1:-1]
        is_prefix = i + 3 < len(tokens) and tokens[i + 3].value == "+"
        yield tok.loc.start.line, key, is_prefix


def main() -> int:
    failures = []
    all_keys = set()
    dict_files = sorted(JS.glob("i18n/*.js")) + sorted(JS.glob("features/*/i18n.js"))
    for path in dict_files:
        rel = path.relative_to(ROOT)
        tree = esprima.parseModule(path.read_text(encoding="utf-8"))
        for langs in _dictionaries(tree):
            missing_lang = [lang for lang in LANGS if lang not in langs]
            if missing_lang:
                failures.append(f"{rel}: dictionary without {', '.join(missing_lang)}")
                continue
            en = {k for k in langs["en"] if not k.endswith("_one")}
            for lang in LANGS[1:]:
                other = {k for k in langs[lang] if not k.endswith("_one")}
                for key in sorted(en - other):
                    failures.append(f"{rel}: '{key}' is missing in {lang}")
                for key in sorted(other - en):
                    failures.append(f"{rel}: '{key}' is in {lang} but missing in en")
            for keys in langs.values():
                all_keys |= keys

    for path in sorted(JS.rglob("*.js")):
        for line, key, is_prefix in _t_calls(path.read_text(encoding="utf-8")):
            found = any(k.startswith(key) for k in all_keys) if is_prefix else key in all_keys
            if not found:
                what = f"t('{key}' + ...) matches no key" if is_prefix else f"t('{key}') has no translation"
                failures.append(f"{path.relative_to(ROOT)}:{line}: {what}")

    for failure in failures:
        print("FAIL", failure)
    print(f"checked {len(dict_files)} dictionary files, {len(all_keys)} keys, {len(failures)} problems")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
