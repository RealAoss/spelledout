"""Score the words-to-number readers on a blind set.

    python bench/run.py [--blind PATH]

The blind set is a Python file, ``bench/blind.py`` by default, written by
someone who has not seen the parser. When it is absent the run is skipped
and exits with 0. It defines three lists:

    PARSE   = [{"text": ..., "lang": "en" | "ar", "value": "<decimal string>"}]
    MONEY   = [{"text": ..., "lang": ..., "amount": "<decimal string>",
                "currency": "<ISO code>" or None}]
    INVALID = [{"text": ..., "lang": ...}]

Scoring
* PARSE passes when ``parse(text, lang)`` equals ``value``.
* MONEY passes when ``parse_money(text, lang)`` returns that amount and that
  currency (``None`` means the unit words fit several currencies, so
  ``Money.currency`` must be ``None`` too). An AmbiguousAmountError is a
  failure and is printed with its readings.
* INVALID passes when BOTH ``parse`` and ``parse_money`` refuse the text.

Accuracy is printed per list and language, and every failure is printed.
The exit status is 1 when anything failed.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from decimal import Decimal, InvalidOperation

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

from spelledout import AmbiguousAmountError, SpelledOutError, parse, parse_money  # noqa: E402

LISTS = ("PARSE", "MONEY", "INVALID")


def load(path):
    """The blind set as a dict of its three lists."""
    spec = importlib.util.spec_from_file_location("spelledout_blind_set", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {name: list(getattr(module, name, [])) for name in LISTS}


def _attempt(function, text, lang):
    """``("ok", value)``, ``("refused", error)`` or ``("crash", error)``."""
    try:
        return "ok", function(text, lang)
    except SpelledOutError as exc:
        return "refused", exc
    except Exception as exc:        # a bug in the library, reported as a failure
        return "crash", exc


def _decimal(value):
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _show(state, got):
    if state == "ok":
        return repr(got)
    return f"{'a refusal' if state == 'refused' else 'a CRASH'} ({type(got).__name__}: {got})"


def _parse_case(case):
    expected = _decimal(case["value"])
    state, got = _attempt(parse, case["text"], case["lang"])
    if state == "ok" and expected is not None and Decimal(got) == expected:
        return None
    return f"expected {case['value']}, got {_show(state, got)}"


def _money_case(case):
    expected = _decimal(case["amount"])
    state, got = _attempt(parse_money, case["text"], case["lang"])
    if (state == "ok" and expected is not None and got.amount == expected
            and got.currency == case.get("currency")):
        return None
    wanted = f"{case['amount']} {case.get('currency')}"
    if state == "ok":
        return (f"expected {wanted}, got {got.amount} {got.currency} "
                f"(candidates: {', '.join(got.candidates)})")
    if isinstance(got, AmbiguousAmountError):
        readings = ", ".join(f"{code} {amount}" for code, amount in sorted(got.readings.items()))
        return f"expected {wanted}, got an ambiguous amount ({readings})"
    return f"expected {wanted}, got {_show(state, got)}"


def _invalid_case(case):
    accepted = []
    for function in (parse, parse_money):
        state, got = _attempt(function, case["text"], case["lang"])
        if state != "refused":
            accepted.append(f"{function.__name__} gave {_show(state, got)}")
    return "expected a refusal, but " + " and ".join(accepted) if accepted else None


def evaluate(blind) -> int:
    """Print the report for a blind set (a dict of the three lists, or a
    module that defines them); return the number of failures."""
    if not isinstance(blind, dict):
        blind = {name: getattr(blind, name, []) for name in LISTS}
    failures = []
    total = 0
    for name, scorer in (("PARSE", _parse_case), ("MONEY", _money_case), ("INVALID", _invalid_case)):
        cases = list(blind.get(name) or [])
        if not cases:
            print(f"{name}: no cases")
            continue
        for lang in sorted({case.get("lang", "en") for case in cases}):
            group = [case for case in cases if case.get("lang", "en") == lang]
            passed = 0
            for case in group:
                try:
                    problem = scorer(dict(case, lang=lang))
                except (KeyError, TypeError) as exc:
                    problem = f"badly formed case ({type(exc).__name__}: {exc})"
                if problem is None:
                    passed += 1
                else:
                    failures.append(f"FAIL {name} {lang} {case.get('text')!r}: {problem}")
            total += len(group)
            print(f"{name} {lang}: {passed}/{len(group)} ({100 * passed / len(group):.1f}%)")
    print(f"TOTAL: {total - len(failures)}/{total}")
    for line in failures:
        print(line)
    return len(failures)


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    argv = list(sys.argv[1:] if argv is None else argv)
    path = os.path.join(HERE, "blind.py")
    if argv[:1] == ["--blind"] and len(argv) == 2:
        path = argv[1]
    elif argv:
        print(__doc__)
        return 2
    if not os.path.exists(path):
        print(f"bench: skipped, no blind set at {path}")
        return 0
    return 1 if evaluate(load(path)) else 0


if __name__ == "__main__":
    raise SystemExit(main())
