"""English words to numbers.

The grammar is strict about what changes the value and tolerant about what
does not:

* "and" is accepted after "hundred" and after a scale word and nowhere else;
* hyphens, commas, case and a final "only" are ignored;
* scale words must come in descending order, each one at most once;
* "a hundred", "a thousand" and "twelve hundred" (eleven to ninety-nine
  hundred, not a multiple of ten, as the whole number) are accepted;
* the Indian words lakh and crore are accepted, never mixed with million
  and above.

Anything else raises :class:`spelledout.errors.ParseError`.
"""

from __future__ import annotations

import re

from ._parse_base import Phrase, Token, fail
from .lang import en as _en

ONES = {w: i for i, w in enumerate("one two three four five six seven eight nine".split(), 1)}
TEENS = {w: i for i, w in enumerate(
    "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), 10)}
TENS = {w: 10 * i for i, w in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
LAKH, CRORE = 10 ** 5, 10 ** 7
SCALES = {w: 1000 ** k for k, w in enumerate(_en._SCALES, 1)}
SCALES.update(lakh=LAKH, lakhs=LAKH, lac=LAKH, lacs=LAKH, crore=CRORE, crores=CRORE)

ZERO = frozenset({"zero", "nil"})
NEGATIVE = frozenset({"minus", "negative"})
POINT = frozenset({"point"})
DIGITS = dict(ONES, zero=0)
BARE_POINT = True          # "point five" is 0.5
AND = "and"

_NUMBER_WORDS = (set(ONES) | set(TEENS) | set(TENS) | set(SCALES) | ZERO | NEGATIVE | POINT
                 | {"hundred", "and", "a", "an"})

_CHUNK = re.compile(r"\S+")
_PIECE = re.compile(r"[^,،;\-‐‑–—]+")
_EDGE = ".:!?()[]{}\"'“”‘’*"
_FRACTION = re.compile(r"(\d+|no|xx)/(\d+)")


def tokenize(text):
    toks = []
    for index, m in enumerate(_CHUNK.finditer(text)):
        for p in _PIECE.finditer(m.group()):
            piece = p.group()
            raw = piece.strip(_EDGE)
            if not raw:
                continue
            pos = m.start() + p.start() + (len(piece) - len(piece.lstrip(_EDGE)))
            norm = raw.casefold()
            if "/" not in norm:
                norm = norm.replace(".", "")          # U.S. -> us
            toks.append(Token(raw, norm, pos, index))
    return toks


def strip_frame(toks):
    """Drop the cheque ending "only"."""
    if toks and toks[-1].norm == "only":
        toks = toks[:-1]
    return toks


def is_number_word(norm):
    return norm in _NUMBER_WORDS


def unexpected(toks, j, want="a number word"):
    t = toks[j]
    if j > 0 and (t.norm in _NUMBER_WORDS or t.norm in UNITS):
        fail(f"this word cannot follow {toks[j - 1].raw!r}", t)
    fail(f"this is not {want}", t)


# ---- whole numbers ---------------------------------------------------------

def _starts(tok):
    return tok.norm in ONES or tok.norm in TEENS or tok.norm in TENS


def _sub100(toks, i):
    w = toks[i].norm
    if w in TEENS:
        return TEENS[w], i + 1
    if w in TENS:
        if i + 1 < len(toks) and toks[i + 1].norm in ONES:
            return TENS[w] + ONES[toks[i + 1].norm], i + 2
        return TENS[w], i + 1
    if w in ONES:
        return ONES[w], i + 1
    unexpected(toks, i)


def _group(toks, i, first):
    """One group below one thousand, or the "twelve hundred" form.
    Returns ``(value, next index, is the twelve-hundred form)``."""
    n = len(toks)
    w = toks[i].norm
    nxt = toks[i + 1].norm if i + 1 < n else None
    big = False
    if w in ("a", "an"):
        if nxt in SCALES:
            return 1, i + 1, False
        hundreds, j = 100, i + 2            # the caller made sure "hundred" follows
    elif w in ONES and nxt == "hundred":
        hundreds, j = ONES[w] * 100, i + 2
    else:
        value, j = _sub100(toks, i)
        if not (j < n and toks[j].norm == "hundred"):
            return value, j, False
        if not (first and value >= 11 and value % 10):
            fail(f"'hundred' cannot follow {toks[j - 1].raw!r} here", toks[j])
        hundreds, j, big = value * 100, j + 1, True
    k = j
    if k < n and toks[k].norm == AND:
        k += 1
    if k < n and _starts(toks[k]):
        rest, j = _sub100(toks, k)
        return hundreds + rest, j, big
    return hundreds, j, big


def integer(toks, i, nouns=frozenset()):
    """Read the longest whole number that starts at ``toks[i]``.
    Returns ``(value, next index)``; raises when no number starts there or
    when the number words are out of order."""
    n = len(toks)
    w = toks[i].norm
    if w in ZERO:
        return 0, i + 1
    if w in ("a", "an"):
        nxt = toks[i + 1].norm if i + 1 < n else None
        if nxt != "hundred" and nxt not in SCALES:
            fail("'a' must be followed by 'hundred' or a scale word", toks[i])
    elif not _starts(toks[i]):
        if w == "hundred" or w in SCALES:
            fail("a number is expected before this word (write 'one hundred', 'one thousand')",
                 toks[i])
        unexpected(toks, i)
    total, last, first = 0, None, True
    indian = western = crore_seen = False
    wide_thousand = None        # a "... hundred ... thousand" group, not valid with crore
    while True:
        value, j, big = _group(toks, i, first)
        scale = SCALES.get(toks[j].norm) if j < n else None
        if scale is None:
            return total + value, j
        if big:
            fail("a scale word cannot follow the 'twelve hundred' form", toks[j])
        if scale == CRORE:
            # everything read so far counts crores: "one lakh two thousand crore"
            if crore_seen or western or wide_thousand:
                fail("'crore' cannot be used here", toks[j])
            total, crore_seen, indian, last = (total + value) * CRORE, True, True, CRORE
        else:
            if last is not None and value * scale >= last:
                fail("scale words must go from the largest to the smallest, once each", toks[j])
            if scale == LAKH:
                if western:
                    fail("lakh and crore cannot be mixed with million and above", toks[j])
                if value >= 100:
                    fail("at most ninety-nine lakh; use crore above that", toks[j])
                indian = True
            elif scale >= 10 ** 6:
                if indian:
                    fail("lakh and crore cannot be mixed with million and above", toks[j])
                western = True
            elif value >= 100:
                if indian:
                    fail("with lakh or crore, at most ninety-nine thousand", toks[j])
                wide_thousand = toks[j]
            total, last = total + value * scale, scale
        i, first = j + 1, False
        if i < n and SCALES.get(toks[i].norm) == CRORE and not crore_seen:
            # "one lakh crore": a scale word directly before crore
            if western or wide_thousand:
                fail("'crore' cannot be used here", toks[i])
            total, crore_seen, indian, last = total * CRORE, True, True, CRORE
            i += 1
        k = i
        if k < n and toks[k].norm == AND:
            k += 1
        if k < n and _starts(toks[k]):
            i = k
            continue
        return total, i


# ---- money -----------------------------------------------------------------

_ALIASES = {
    "pence": "penny", "pennies": "penny", "paisas": "paisa", "kopek": "kopeck",
    "kopeks": "kopeck", "piaster": "piastre", "piasters": "piastre", "rouble": "ruble",
    "roubles": "ruble", "reals": "real", "halalah": "halala", "halalahs": "halala",
    "baisas": "baisa", "baiza": "baisa", "lire": "lira", "sheqel": "shekel",
    "sheqels": "shekel", "agoras": "agora", "rands": "rand", "kuruş": "kurus",
}


def _build_units():
    table = {}
    for uid, forms in _en.LANG.units.items():
        for w in forms:
            table.setdefault(w, set()).add(uid)
    for alias, uid in _ALIASES.items():
        table.setdefault(alias, set()).add(uid)
    for w in ("riyal", "riyals", "rial", "rials"):    # the two spellings are interchangeable
        table[w] = {"riyal", "rial"}
    return {w: frozenset(ids) for w, ids in table.items()}


UNITS = _build_units()

_QUALIFIERS = {
    ("us",): "USD", ("american",): "USD", ("united", "states"): "USD", ("canadian",): "CAD",
    ("australian",): "AUD", ("new", "zealand"): "NZD", ("singapore",): "SGD",
    ("singaporean",): "SGD", ("hong", "kong"): "HKD", ("british",): "GBP", ("swiss",): "CHF",
    ("japanese",): "JPY", ("chinese",): "CNY", ("indian",): "INR", ("pakistani",): "PKR",
    ("turkish",): "TRY", ("russian",): "RUB", ("brazilian",): "BRL", ("mexican",): "MXN",
    ("south", "african"): "ZAR", ("south", "korean"): "KRW", ("israeli",): "ILS",
    ("saudi",): "SAR", ("emirati",): "AED", ("uae",): "AED", ("qatari",): "QAR",
    ("kuwaiti",): "KWD", ("bahraini",): "BHD", ("omani",): "OMR", ("jordanian",): "JOD",
    ("iraqi",): "IQD", ("egyptian",): "EGP", ("sudanese",): "SDG", ("syrian",): "SYP",
    ("lebanese",): "LBP", ("yemeni",): "YER", ("libyan",): "LYD", ("tunisian",): "TND",
    ("algerian",): "DZD", ("moroccan",): "MAD", ("mauritanian",): "MRU", ("somali",): "SOS",
    ("djiboutian",): "DJF", ("comorian",): "KMF",
}
_QUALIFIER_WORDS = {w for key in _QUALIFIERS for w in key} | {"sterling"}


def main_ids(cur):
    ids = {_en.LANG.unit_ids(cur)[0]}
    if cur.code in ("LBP", "SYP"):          # "Lebanese lira", "Syrian lira" are also in use
        ids.add("lira")
    return ids


def sub_id(cur):
    return _en.LANG.unit_ids(cur)[1]


def has_units(toks):
    return any(t.norm in UNITS or t.norm in _QUALIFIER_WORDS or _FRACTION.fullmatch(t.norm)
               for t in toks)


def _unit_at(toks, i):
    """``(codes allowed by a qualifier or None, unit token, next index)``,
    or None when no currency unit starts at ``toks[i]``."""
    n = len(toks)
    allowed = None
    for size in (2, 1):
        key = tuple(t.norm for t in toks[i:i + size])
        if key in _QUALIFIERS and i + size < n and toks[i + size].norm in UNITS:
            allowed = frozenset({_QUALIFIERS[key]})
            i += size
            break
    if i < n and toks[i].norm in UNITS:
        j = i + 1
        if j < n and toks[j].norm == "sterling":
            allowed = frozenset({"GBP"}) if allowed is None else allowed & {"GBP"}
            j += 1
        return allowed, toks[i], j
    return None


def phrases(toks):
    """Split an amount into counted currency nouns."""
    n = len(toks)
    out = []
    i = 0
    while i < n:
        if out and toks[i].norm == AND:
            i += 1
            if i >= n:
                fail("the text stops after 'and'")
        frac = None
        w = toks[i].norm
        m = _FRACTION.fullmatch(w)
        if m and i == n - 1 and len(out) == 1 and out[0].frac is None:
            # "five dollars and 50/100": the fraction after the unit
            out[0].frac = (0 if m.group(1) in ("no", "xx") else int(m.group(1)), int(m.group(2)))
            break
        unit = _unit_at(toks, i)
        if unit is not None:                            # "rupees five thousand"
            allowed, unit_tok, j = unit
            if j >= n:
                fail("a number is expected with this currency unit", unit_tok)
            count, j = integer(toks, j)
        elif w in ("a", "an", "no") and _unit_at(toks, i + 1) is not None:
            count = 0 if w == "no" else 1               # "a dollar", "no cents"
            allowed, unit_tok, j = _unit_at(toks, i + 1)
        else:
            count, j = integer(toks, i)
            k = j + 1 if j < n and toks[j].norm == AND else j
            m = _FRACTION.fullmatch(toks[k].norm) if k < n else None
            if m:                                       # "and 50/100 dollars"
                frac = (0 if m.group(1) in ("no", "xx") else int(m.group(1)), int(m.group(2)))
                j = k + 1
            if j >= n:
                fail("a currency unit is expected after the number, but the text stops")
            unit = _unit_at(toks, j)
            if unit is None:
                unexpected(toks, j, "a currency unit")
            allowed, unit_tok, j = unit
        out.append(Phrase(count, unit_tok, UNITS[unit_tok.norm], allowed, frac))
        i = j
    return out
