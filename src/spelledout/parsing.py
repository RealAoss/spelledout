"""Words back to numbers: :func:`parse`, :func:`parse_money`, :func:`check`.

The readers are strict. A text that is not a well-formed number raises
:class:`ParseError` with the offending word and its position; nothing is
skipped and nothing is guessed. The grammar of each language is described in
``_parse_en.py`` and ``_parse_ar.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from . import _parse_ar, _parse_en
from . import lang as _lang
from ._parse_base import fail
from .currency import CURRENCIES, get_currency, split_amount
from .errors import AmbiguousAmountError, ParseError, SpelledOutError
from .numfmt import to_exact

_PARSERS = {"en": _parse_en, "ar": _parse_ar}


@dataclass(frozen=True)
class Money:
    """An amount read from words.

    ``currency`` is an ISO 4217 code when the words fit exactly one supported
    currency and ``None`` when they fit several ("dinars" is the unit of
    seven of them); ``candidates`` always lists every code that fits.
    ``major`` and ``minor`` are the whole numbers of units and sub-units.
    """
    amount: Decimal
    currency: str | None
    major: int
    minor: int
    candidates: tuple = ()


@dataclass(frozen=True)
class CheckResult:
    """The outcome of :func:`check`. Truthy when the figure and the words agree.

    ``parsed`` is what the words say (an ``int`` or ``Decimal`` for a plain
    number, a :class:`Money` for an amount, ``None`` when the words cannot be
    read or have no single reading), ``expected`` is the figure as a
    ``Decimal`` and ``reason`` says in one sentence why the check passed or
    failed.
    """
    ok: bool
    parsed: object
    expected: Decimal
    reason: str

    def __bool__(self):
        return self.ok


def detect_language(text) -> str:
    """``"ar"`` when the text has a letter of the Arabic script, else ``"en"``."""
    return "ar" if any("؀" <= c <= "ۿ" for c in text) else "en"


def _tokens(text, lang):
    if not isinstance(text, str):
        raise TypeError(f"expected the words as a str, got {type(text).__name__}")
    if lang is None:
        code = detect_language(text)
    else:
        language = _lang.get(lang)
        code = language.code
        if code not in _PARSERS:
            raise SpelledOutError(f"reading words back is not available for {language.name}")
    parser = _PARSERS[code]
    toks = parser.strip_frame(parser.tokenize(text))
    if not toks:
        raise ParseError("there are no number words to read")
    return parser, toks


def _number(P, toks):
    n = len(toks)
    i = 0
    negative = toks[0].norm in P.NEGATIVE
    if negative:
        i = 1
        if n == 1:
            fail("a number is expected after this word", toks[0])
    if P.BARE_POINT and toks[i].norm in P.POINT:
        whole = 0                                           # "point five"
    else:
        whole, i = P.integer(toks, i)
    digits = ""
    if i < n and toks[i].norm in P.POINT:
        point = toks[i]
        i += 1
        while i < n and toks[i].norm in P.DIGITS:
            digits += str(P.DIGITS[toks[i].norm])
            i += 1
        if not digits:
            if i < n:
                fail("only single digits, zero to nine, can follow the decimal point", toks[i])
            fail("digits are expected after this word", point)
    if i < n:
        P.unexpected(toks, i)
    if not digits:
        return -whole if negative else whole
    value = Decimal(f"{whole}.{digits}")
    return value.copy_negate() if negative else value


def _amount(major, minor, cur) -> Decimal:
    if cur.exponent == 0:
        return Decimal(major)
    decimals = minor * 10 ** cur.exponent // cur.ratio
    return Decimal(f"{major}.{decimals:0{cur.exponent}d}")


def _readings(P, toks):
    """``(groups, {ISO code: (major, minor)})`` for an amount in words: every
    supported currency whose unit words fit the text."""
    groups = []
    for phrase in P.phrases(toks):
        prev = groups[-1] if groups else None
        if (P is _parse_ar and prev is not None and prev.ids == phrase.ids
                and not prev.merged and prev.count >= 100 and prev.count % 100 == 0
                and 0 < phrase.count < 100):
            # مئة دينار ودينار واحد: the noun is repeated for 101, 102
            prev.count += phrase.count
            prev.merged = True
            if phrase.allowed is not None:
                prev.allowed = phrase.allowed if prev.allowed is None else prev.allowed & phrase.allowed
            continue
        groups.append(phrase)
    if len(groups) > 2:
        fail("an amount has one unit and at most one sub-unit; this is a third", groups[2].unit)
    allowed = None
    for g in groups:
        if g.allowed is not None:
            allowed = g.allowed if allowed is None else allowed & g.allowed
    readings = {}
    too_many = False
    for code, cur in CURRENCIES.items():
        if allowed is not None and code not in allowed:
            continue
        mains, sub = P.main_ids(cur), P.sub_id(cur)
        first = groups[0]
        if len(groups) == 2:
            second = groups[1]
            if first.frac or second.frac or not (mains & first.ids) or sub not in second.ids:
                continue
            if second.count >= cur.ratio:
                too_many = True
                continue
            readings[code] = (first.count, second.count)
        elif first.frac:
            numerator, denominator = first.frac
            if mains & first.ids and sub and denominator == cur.ratio and numerator < denominator:
                readings[code] = (first.count, numerator)
        elif mains & first.ids:
            readings[code] = (first.count, 0)
        elif sub in first.ids:
            if first.count >= cur.ratio:
                too_many = True
                continue
            readings[code] = (0, first.count)
    if not readings:
        words = " with ".join(repr(g.unit.raw) for g in groups)
        why = ("the sub-unit amount is not less than one unit" if too_many
               else "no supported currency has these unit words")
        if allowed is not None and not too_many:
            why += " with this country name"
        fail(f"{why} ({words})", groups[-1].unit)
    return groups, readings


def _money(readings, currency=None):
    """A :class:`Money` from a table of readings, or AmbiguousAmountError."""
    if currency is not None:
        readings = {currency: readings[currency]}
    amounts = {code: _amount(*readings[code], CURRENCIES[code]) for code in readings}
    if len(set(amounts.values())) > 1:
        by_amount = {}
        for code in sorted(amounts):
            by_amount.setdefault(amounts[code], []).append(code)
        listing = "; ".join(f"{amount} ({', '.join(codes)})" for amount, codes in by_amount.items())
        raise AmbiguousAmountError(
            f"the unit words fit currencies that give different amounts: {listing}. "
            "Pass currency= to choose one", amounts)
    codes = tuple(sorted(readings))
    major, minor = readings[codes[0]]
    amount = amounts[codes[0]]
    if len({CURRENCIES[code].exponent for code in codes}) > 1 and minor == 0:
        amount = Decimal(major)          # the candidates disagree on the number of decimals
    return Money(amount, codes[0] if len(codes) == 1 else None, major, minor, codes)


def _read(P, toks, code=None):
    """``("number", value)`` or ``("money", readings)`` for a text that may
    be either. With ``code`` (a currency the caller expects) an amount in that
    currency is preferred: خمسين is 50, but also two khoums (0.40 MRU)."""
    if P.has_units(toks):
        return "money", _readings(P, toks)[1]
    if code is not None:
        try:
            readings = _readings(P, toks)[1]
        except ParseError:
            readings = {}
        if code in readings:
            return "money", readings
    try:
        return "number", _number(P, toks)
    except ParseError as error:
        try:        # a currency noun that is also a number word (خمس)
            return "money", _readings(P, toks)[1]
        except ParseError:
            raise error from None


def parse(text, lang="en"):
    """Read a cardinal number written in words.

    >>> parse("one thousand two hundred and fifty")
    1250
    >>> parse("minus three point one four")
    Decimal('-3.14')
    >>> parse("ألف ومئتان وخمسون", lang="ar")
    1250

    Returns an ``int``, or a ``Decimal`` when the text has a decimal part
    (the digits are kept as written). ``lang=None`` picks the language from
    the script. Raises :class:`ParseError` for anything that is not a
    well-formed number.
    """
    return _number(*_tokens(text, lang))


def parse_money(text, lang="en", currency=None) -> Money:
    """Read an amount of money written in words.

    >>> parse_money("one thousand two hundred fifty dollars and fifty cents").amount
    Decimal('1250.50')
    >>> parse_money("two dinars and five hundred fils").candidates
    ('BHD', 'IQD', 'JOD', 'KWD')

    The currency is recognised from the unit words. Many unit words are
    shared ("dinar", "dollar", "riyal", "pound" ...): the result then has
    ``currency=None`` and lists every match in ``candidates``. A country
    name next to the unit ("Kuwaiti dinars", "دينار كويتي") or the
    ``currency`` argument settles it. When the candidates would give
    different amounts ("five fils": 0.005 KWD or 0.05 AED), the function
    raises :class:`AmbiguousAmountError` instead of choosing.
    """
    P, toks = _tokens(text, lang)
    groups, readings = _readings(P, toks)
    if currency is None:
        return _money(readings)
    code = get_currency(currency).code
    if code not in readings:
        fail(f"the words do not describe an amount in {code}; they fit {', '.join(sorted(readings))}",
             groups[0].unit)
    return _money(readings, code)


def check(amount, text, currency=None, lang=None) -> CheckResult:
    """Does an amount in figures agree with the same amount in words?

    >>> check("1250.500", "one thousand two hundred fifty dinars and five hundred fils", "KWD").ok
    True
    >>> check("1250.500", "one thousand two hundred fifteen dinars and five hundred fils", "KWD").ok
    False

    ``amount`` is a number as for :func:`spelledout.money`. With ``currency``
    the words must be an amount in that currency, or a plain number with no
    unit words at all; words that read both ways (خمسين: fifty, or two
    khoums) are read as the amount in that currency first, and as a plain number when that is the figure. Without it the words may be a plain number or an
    amount in any currency. ``lang=None`` picks the language from the script.

    Words that cannot be read give ``ok=False`` with the reason; only a bad
    ``amount``, ``currency`` or ``lang`` raises.
    """
    value = to_exact(amount)
    cur = get_currency(currency) if currency is not None else None
    expected = Decimal(value)
    figure = None
    figure_error = None
    if cur is not None:
        try:
            main, sub, _ = split_amount(value, cur.code)
            figure = (main, sub)
            expected = _amount(main, sub, cur)
        except SpelledOutError as exc:
            why = str(exc).split(". Pass rounding")[0]
            figure_error = f"the figure is not a valid {cur.code} amount: {why}"
    P = None
    try:
        P, toks = _tokens(text, lang)
        kind, read = _read(P, toks, cur.code if cur is not None else None)
    except AmbiguousAmountError as exc:        # not raised today; kept for safety
        return CheckResult(False, None, expected, str(exc))
    except ParseError as exc:
        return CheckResult(False, None, expected, f"the words cannot be read: {exc}")

    if kind == "number":
        if figure_error:
            return CheckResult(False, read, expected, figure_error)
        if read == value:
            note = " (the words name no currency)" if cur is not None else ""
            return CheckResult(True, read, expected, "the words and the figure agree" + note)
        return CheckResult(False, read, expected, f"the words say {read}, the figure says {expected}")

    amounts = {code: _amount(*read[code], CURRENCIES[code]) for code in read}
    fits = ", ".join(sorted(read))
    if cur is None:
        matching = {code: read[code] for code in read if amounts[code] == value}
        if matching:
            parsed = _money(matching)
            return CheckResult(True, parsed, expected,
                               "the words and the figure agree (currency not given; this reading "
                               f"fits {', '.join(parsed.candidates)})")
        try:
            parsed = _money(read)
            said = str(parsed.amount)
        except AmbiguousAmountError:
            parsed = None
            said = " or ".join(sorted({str(a) for a in amounts.values()}))
        return CheckResult(False, parsed, expected,
                           f"the words say {said} ({fits}), the figure says {expected}")
    if cur.code not in read:
        try:
            parsed = _money(read)
        except AmbiguousAmountError:
            parsed = None
        return CheckResult(False, parsed, expected,
                           f"the words do not describe an amount in {cur.code}; they fit {fits}")
    parsed = _money(read, cur.code)
    if figure_error:
        return CheckResult(False, parsed, expected, figure_error)
    if (parsed.major, parsed.minor) == figure:
        return CheckResult(True, parsed, expected, "the words and the figure agree")
    if not P.has_units(toks):
        # Words with no unit that also read as a plain number (خمسين: two
        # khoums, or fifty): accept the plain reading when it is the figure.
        try:
            number = _number(P, toks)
        except ParseError:
            number = None
        if number is not None and number == value:
            return CheckResult(True, number, expected,
                               "the words and the figure agree (the words name no currency)")
    main, sub = figure
    if parsed.major != main and parsed.minor != sub or cur.sub is None:
        reason = f"the words say {parsed.amount} {cur.code}, the figure says {expected}"
    elif parsed.major != main:
        reason = (f"the main amount differs: the words say {parsed.major} ({cur.main}), "
                  f"the figure says {main}")
    else:
        reason = (f"the sub-unit amount differs: the words say {parsed.minor} ({cur.sub}), "
                  f"the figure says {sub}")
    return CheckResult(False, parsed, expected, reason)
