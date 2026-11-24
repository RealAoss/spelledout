"""Command line interface.

    spelledout 1250.50 --currency USD
    spelledout 1250.50 --currency KWD --lang ar --only
    spelledout 21 --ordinal
    spelledout --list-currencies
    spelledout parse "one thousand two hundred and fifty"
    spelledout check 1250.500 "ألف ومئتان وخمسون ديناراً وخمسمئة فلس" --currency KWD

Exit status: 0 on success, 2 when the input cannot be written out or read
(the reason is printed on standard error). ``check`` exits with 1 when the
figure and the words do not agree.
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from . import __version__
from .api import currencies, languages, money, ordinal, words
from .currency import ROUNDING
from .errors import SpelledOutError
from . import parsing as _parsing

_PLACEHOLDER = "<negative amount>"
_NEGATIVE = re.compile(r"[-−][0-9٠-٩۰-۹][0-9٠-٩۰-۹.,٫٬]*")


def _parser():
    p = argparse.ArgumentParser(
        prog="spelledout",
        description="Write a number or a money amount out in words.",
        epilog="Examples:  spelledout 1250.50 -c USD   |   spelledout 2000 -c JOD -l ar --only.   "
               "Two sub-commands read words back: 'spelledout parse TEXT' and "
               "'spelledout check AMOUNT TEXT' (each has its own --help).")
    p.add_argument("number", nargs="?", help="the number, e.g. 1250.50 or 1,250.50")
    p.add_argument("-l", "--lang", default="en", help="language code (default: en)")
    p.add_argument("-c", "--currency", metavar="CODE",
                   help="ISO 4217 code; writes the number as a money amount")
    p.add_argument("--ordinal", action="store_true", help="write an ordinal (21 -> twenty-first)")
    p.add_argument("--only", action="store_true",
                   help="cheque ending for money: '... only', 'فقط ... لا غير'")
    p.add_argument("--round", dest="rounding", choices=ROUNDING,
                   help="round a money amount that has too many decimals (default: refuse it)")
    p.add_argument("--style", choices=("us", "uk"), help="English: 'uk' adds the British 'and'")
    p.add_argument("--system", choices=("western", "indian"), help="English: 'indian' uses lakh / crore")
    p.add_argument("--minor", choices=("words", "fraction"),
                   help="English money: 'fraction' writes 'and 50/100 dollars'")
    p.add_argument("--gender", choices=("m", "f"), help="Arabic: gender of the thing counted")
    p.add_argument("--case", choices=("nominative", "genitive", "accusative"),
                   help="Arabic: grammatical case (default: nominative)")
    p.add_argument("--hundred", choices=("مئة", "مائة"), help="Arabic: spelling of 'hundred'")
    p.add_argument("--list-currencies", action="store_true", help="list the supported currencies")
    p.add_argument("--list-languages", action="store_true", help="list the supported languages")
    p.add_argument("--version", action="version", version=f"spelledout {__version__}")
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("parse", "check"):
        return _reverse(argv[0], argv[1:])
    # let "-5" and "-1,250.50" through as the number instead of as an option
    if "--" not in argv:
        negative = [a for a in argv if _NEGATIVE.fullmatch(a)]
        if len(negative) == 1:
            argv.remove(negative[0])
            argv += ["--", negative[0]]

    p = _parser()
    args = p.parse_args(argv)

    if args.list_languages:
        for code, name in languages().items():
            print(f"{code}  {name}")
        return 0
    if args.list_currencies:
        for code, cur in currencies().items():
            sub = f"sub-unit: {cur.sub} (1/{cur.ratio})" if cur.sub else "no sub-unit"
            print(f"{code}  {cur.name:<22} decimals: {cur.exponent}   unit: {cur.main}, {sub}")
        return 0
    if args.number is None:
        p.error("a number is required")
    if args.ordinal and args.currency:
        p.error("--ordinal and --currency cannot be combined")
    if not args.currency and (args.only or args.rounding or args.minor):
        p.error("--only, --round and --minor need --currency")

    options = {name: getattr(args, name) for name in ("style", "system", "minor", "gender", "case", "hundred")
               if getattr(args, name) is not None}
    try:
        if args.currency:
            out = money(args.number, args.currency, args.lang, rounding=args.rounding,
                        only=args.only, **options)
        elif args.ordinal:
            out = ordinal(args.number, args.lang, **options)
        else:
            out = words(args.number, args.lang, **options)
    except SpelledOutError as exc:
        print(f"spelledout: error: {exc}", file=sys.stderr)
        return 2
    print(out)
    return 0


def _reverse_parser(command):
    if command == "parse":
        p = argparse.ArgumentParser(
            prog="spelledout parse",
            description="Read a number or a money amount written in words and print it in figures.")
    else:
        p = argparse.ArgumentParser(
            prog="spelledout check",
            description="Check that an amount in figures agrees with the same amount in words. "
                        "Exit status: 0 they agree, 1 they do not, 2 the request itself is wrong.")
        p.add_argument("amount", help="the amount in figures, e.g. 1250.500")
    p.add_argument("text", help="the words, quoted")
    p.add_argument("-l", "--lang", help="language code (default: detected from the script)")
    p.add_argument("-c", "--currency", metavar="CODE",
                   help="ISO 4217 code the words must be an amount of")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    return p


def _as_json(value):
    """A parsed number or Money as plain JSON data."""
    if value is None:
        return None
    if isinstance(value, _parsing.Money):
        return {"kind": "money", "amount": str(value.amount), "currency": value.currency,
                "candidates": list(value.candidates), "major": value.major, "minor": value.minor}
    return {"kind": "number", "value": str(value)}


def _reverse(command, argv):
    """The ``parse`` and ``check`` sub-commands."""
    # let a negative figure through as the amount instead of as an option
    negative = [a for a in argv if _NEGATIVE.fullmatch(a)]
    if command == "check" and len(negative) == 1 and "--" not in argv:
        argv = [_PLACEHOLDER if a == negative[0] else a for a in argv]
    args = _reverse_parser(command).parse_args(argv)
    if command == "check" and args.amount == _PLACEHOLDER:
        args.amount = negative[0]
    try:
        if command == "check":
            result = _parsing.check(args.amount, args.text, args.currency, args.lang)
            if args.json:
                print(json.dumps({"ok": result.ok, "expected": str(result.expected),
                                  "parsed": _as_json(result.parsed), "reason": result.reason},
                                 ensure_ascii=False))
            else:
                print(("OK: " if result.ok else "MISMATCH: ") + result.reason)
            return 0 if result.ok else 1
        if args.currency:
            value = _parsing.parse_money(args.text, args.lang, args.currency)
        else:
            kind, read = _parsing._read(*_parsing._tokens(args.text, args.lang))
            value = read if kind == "number" else _parsing._money(read)
    except SpelledOutError as exc:
        print(f"spelledout: error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(_as_json(value), ensure_ascii=False))
    elif isinstance(value, _parsing.Money):
        print(f"{value.amount} {value.currency}" if value.currency
              else f"{value.amount} ({', '.join(value.candidates)})")
    else:
        print(value)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
