"""Arabic words to numbers.

Words are compared after normalisation: short vowels, tanween, shadda and
tatweel are removed, أ إ آ ٱ become ا, a final ة becomes ه and ى becomes ي.
So ثلاثة, ثلاثه and ثَلاثَة are the same word, and so are إحدى and احدي.

The grammar is strict about what changes the value and tolerant about what
does not:

* parts go from the largest to the smallest and are joined with و (attached
  or written apart); the و is required;
* inside 21-99 the unit comes first: خمسة وعشرون;
* gender and case are not checked: ثلاثة / ثلاث, عشرون / عشرين,
  مئتان / مئتين / مئتا, ألفان / ألفين all read the same;
* a scale word (ألف, مليون ...) may be counted by a number in any of its
  forms (ثلاثة آلاف, أحد عشر ألفاً), but its dual takes no number.

Anything else raises :class:`spelledout.errors.ParseError`.
"""

from __future__ import annotations

import re
import unicodedata

from ._parse_base import Phrase, Token, fail
from .errors import ParseError
from .lang import ar as _ar

_MARKS = re.compile("[ً-ٰٟـ]")     # harakat, tanween, dagger alif, tatweel
_LETTERS = {ord(a): "ا" for a in "أإآٱ"}
_LETTERS.update({ord("ى"): "ي", ord("ی"): "ي", ord("ک"): "ك"})
FATHATAN = "ً"
WA = "و"
_WAHID = "واحد"


def normalize(word):
    # compose first: in NFD ئ is ي + a combining hamza, and stripping the marks
    # would leave ي (مئتان would become ميتان)
    word = _MARKS.sub("", unicodedata.normalize("NFC", word)).translate(_LETTERS)
    if word.endswith("ة"):
        word = word[:-1] + "ه"
    return word


def _table(pairs):
    return {normalize(w): v for w, v in pairs}


# 1-10 standing alone, both genders and both cases
ALONE = _table([
    ("واحد", 1), ("واحدة", 1), ("اثنان", 2), ("اثنين", 2), ("اثنتان", 2), ("اثنتين", 2),
    ("ثلاثة", 3), ("ثلاث", 3), ("أربعة", 4), ("أربع", 4), ("خمسة", 5), ("خمس", 5),
    ("ستة", 6), ("ست", 6), ("سبعة", 7), ("سبع", 7), ("ثمانية", 8), ("ثمان", 8),
    ("ثماني", 8), ("ثمانيا", 8), ("تسعة", 9), ("تسع", 9), ("عشرة", 10), ("عشر", 10),
])
# colloquial forms (see the README for the complete list)
COLLOQUIAL_ONES = _table([("اتنين", 2), ("تلاتة", 3), ("تلات", 3), ("تمانية", 8)])
ALONE.update(COLLOQUIAL_ONES)
_UNITS_1_9 = {w: v for w, v in ALONE.items() if v < 10}
# the unit of 11-19: أحد عشر, اثنا عشر, ثلاثة عشر
TEEN_UNIT = dict({w: v for w, v in _UNITS_1_9.items() if v >= 3},
                 **_table([("أحد", 1), ("إحدى", 1), ("اثنا", 2), ("اثني", 2), ("اثنتا", 2),
                           ("اثنتي", 2)]))
# the unit of 21-99: واحد وعشرون, إحدى وعشرون
BEFORE_TENS = dict(_UNITS_1_9, **_table([("أحد", 1), ("إحدى", 1)]))
TEN_WORD = frozenset(_table([("عشر", 10), ("عشرة", 10)]))
_TENS_STEMS = ["عشر", "ثلاث", "أربع", "خمس", "ست", "سبع", "ثمان", "تسع"]
TENS = _table([(stem + ending, 10 * k) for k, stem in enumerate(_TENS_STEMS, 2)
               for ending in ("ون", "ين")])
COLLOQUIAL_TENS = _table([("تلاتين", 30), ("تمانين", 80)])
TENS.update(COLLOQUIAL_TENS)

COLLOQUIAL_HUNDREDS = _table([
    ("مية", 100), ("ميتين", 200), ("تلتمية", 300), ("تلاتمية", 300), ("ربعمية", 400),
    ("أربعمية", 400), ("خمسمية", 500), ("ستمية", 600), ("سبعمية", 700), ("تمنمية", 800),
    ("تمانمية", 800), ("تسعمية", 900),
])
H100 = frozenset(_table([("مئة", 100), ("مائة", 100), ("مية", 100)]))
H200 = frozenset(_table([(stem + ending, 200) for stem in ("مئت", "مائت")
                         for ending in ("ان", "ين", "ا", "ي")] + [("ميتين", 200)]))
# ثلاث مئة (two words): the short form of the unit
H_STEM = _table([("ثلاث", 3), ("أربع", 4), ("خمس", 5), ("ست", 6), ("سبع", 7), ("ثمان", 8),
                 ("ثماني", 8), ("تسع", 9)])
COMPOUND = _table([(stem + hundred, 100 * k)
                   for stem, k in [("ثلاث", 3), ("أربع", 4), ("خمس", 5), ("ست", 6), ("سبع", 7),
                                   ("ثمان", 8), ("تسع", 9)]
                   for hundred in ("مئة", "مائة")])
COMPOUND.update({w: v for w, v in COLLOQUIAL_HUNDREDS.items() if v >= 300})


def _scale(value, singular, dual_stem, plural, alt=()):
    rows = [(singular, (value, "sg")), (singular + "ا", (value, "acc")),
            (dual_stem + "ان", (value, "dual")), (dual_stem + "ين", (value, "dual")),
            (dual_stem + "ي", (value, "dual")), (plural, (value, "pl"))]
    return rows + [(w, (value, "pl")) for w in alt]


# kind: sg, acc (ألفاً, or the dual ألفا before a noun), dual, pl
SCALES = _table(
    _scale(10 ** 3, "ألف", "ألف", "آلاف")
    + _scale(10 ** 6, "مليون", "مليون", "ملايين")
    + _scale(10 ** 9, "مليار", "مليار", "مليارات")
    + _scale(10 ** 9, "بليون", "بليون", "بلايين")
    + _scale(10 ** 12, "تريليون", "تريليون", "تريليونات")
    + _scale(10 ** 12, "ترليون", "ترليون", "ترليونات"))

ZERO = frozenset({"صفر"})
NEGATIVE = frozenset({"سالب", "ناقص"})
POINT = frozenset({normalize("فاصلة")})
DIGITS = dict(_UNITS_1_9, **{"صفر": 0})
BARE_POINT = False
ONE_AFTER_NOUN = frozenset(_table([("واحد", 1), ("واحدة", 1)]))

_NUMBER_WORDS = (set(ALONE) | set(TEEN_UNIT) | set(BEFORE_TENS) | set(TENS) | H100 | H200
                 | set(H_STEM) | set(COMPOUND) | set(SCALES) | ZERO | NEGATIVE | POINT | {WA})

# ---- currency nouns --------------------------------------------------------

_UNIT_ALIASES = [      # (word, unit id, kind)
    ("شيقل", "shekel", "sg"), ("شيقلاً", "shekel", "sg"), ("شيقلان", "shekel", "du"),
    ("شيقلين", "shekel", "du"), ("شواقل", "shekel", "pl"), ("ملاليم", "millime", "pl"),
]


def _build_units():
    ids, kinds = {}, {}
    rows = []
    for uid, (sg, du, du_obl, pl, acc, _gender) in _ar.LANG.units.items():
        rows += [(sg, uid, "sg"), (acc, uid, "sg"), (pl, uid, "sg" if du is None else "pl")]
        if du is not None:
            rows += [(du, uid, "du"), (du_obl, uid, "du")]
    for word, uid, kind in rows + _UNIT_ALIASES:
        w = normalize(word)
        ids.setdefault(w, set()).add(uid)
        if kinds.get(w) != "sg":
            kinds[w] = kind
    return {w: (frozenset(ids[w]), kinds[w]) for w in ids}


UNITS = _build_units()          # normalised noun -> (unit ids, sg | du | pl)

_NISBAS = {
    "أمريكي": "USD", "أميركي": "USD", "إسترليني": "GBP", "بريطاني": "GBP", "ياباني": "JPY",
    "سويسري": "CHF", "كندي": "CAD", "أسترالي": "AUD", "نيوزيلندي": "NZD", "سنغافوري": "SGD",
    "صيني": "CNY", "هندي": "INR", "باكستاني": "PKR", "تركي": "TRY", "روسي": "RUB",
    "برازيلي": "BRL", "مكسيكي": "MXN", "إسرائيلي": "ILS", "سعودي": "SAR", "إماراتي": "AED",
    "قطري": "QAR", "كويتي": "KWD", "بحريني": "BHD", "عماني": "OMR", "أردني": "JOD",
    "عراقي": "IQD", "مصري": "EGP", "سوداني": "SDG", "سوري": "SYP", "لبناني": "LBP",
    "يمني": "YER", "ليبي": "LYD", "تونسي": "TND", "جزائري": "DZD", "مغربي": "MAD",
    "موريتاني": "MRU", "صومالي": "SOS", "جيبوتي": "DJF", "قمري": "KMF",
}
# كويتي, كويتية, كويتياً, كويتيان, كويتيين, كويتيتان, كويتيتين
QUALIFIERS = {normalize(base + ending): code for base, code in _NISBAS.items()
              for ending in ("", "ة", "ا", "ان", "ين", "تان", "تين")}

_FRAME = {"فقط", "لا", "غير"}
_VOCAB = _NUMBER_WORDS | set(UNITS) | set(QUALIFIERS) | _FRAME

_CHUNK = re.compile(r"\S+")
_PIECE = re.compile(r"[^,،;؛]+")
_EDGE = ".:!?؟()[]{}\"'«»“”*"


def tokenize(text):
    toks = []
    for index, m in enumerate(_CHUNK.finditer(text)):
        for p in _PIECE.finditer(m.group()):
            piece = p.group()
            raw = piece.strip(_EDGE)
            if not raw:
                continue
            pos = m.start() + p.start() + (len(piece) - len(piece.lstrip(_EDGE)))
            norm = normalize(raw)
            tanween = FATHATAN in raw
            # وأحد عشر: with its hamza the word is و + أحد, not واحد (composed
            # first, so the hamza of NFD text is kept)
            hamza = _MARKS.sub("", unicodedata.normalize("NFC", raw))[:2] in ("وأ", "وإ")
            if (norm.startswith(WA) and len(norm) > 1 and norm[1:] in _VOCAB
                    and (hamza or norm not in _VOCAB)):
                toks.append(Token(raw[0], WA, pos, index))          # an attached و
                toks.append(Token(raw[1:], norm[1:], pos + 1, index, tanween))
            else:
                toks.append(Token(raw, norm, pos, index, tanween))
    # the same without the hamza: "مئة واحد عشر" can only be مئة و أحد عشر
    for i in range(len(toks) - 1, 0, -1):
        t = toks[i]
        if (t.norm == _WAHID and toks[i - 1].norm != WA and i + 1 < len(toks)
                and toks[i + 1].norm in TEN_WORD):
            toks[i:i + 1] = [Token(t.raw[0], WA, t.pos, t.index),
                             Token(t.raw[1:], t.norm[1:], t.pos + 1, t.index)]
    return toks


def strip_frame(toks):
    """Drop the cheque formula: فقط at either end, لا غير at the end."""
    if toks and toks[0].norm == "فقط":
        toks = toks[1:]
    if len(toks) >= 2 and toks[-2].norm == "لا" and toks[-1].norm == "غير":
        toks = toks[:-2]
    if toks and toks[-1].norm == "فقط":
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

def _starts_sub100(tok):
    w = tok.norm
    return w in ALONE or w in TEEN_UNIT or w in BEFORE_TENS or w in TENS


def _starts(tok):
    w = tok.norm
    return (_starts_sub100(tok) or w in H100 or w in H200 or w in COMPOUND or w in H_STEM
            or w in SCALES)


def _sub100(toks, i):
    n = len(toks)
    w = toks[i].norm
    if w in TENS:
        return TENS[w], i + 1
    nxt = toks[i + 1].norm if i + 1 < n else None
    if nxt in TEN_WORD and w in TEEN_UNIT:
        return 10 + TEEN_UNIT[w], i + 2
    if nxt == WA and w in BEFORE_TENS and i + 2 < n and toks[i + 2].norm in TENS:
        return BEFORE_TENS[w] + TENS[toks[i + 2].norm], i + 3
    if w in ALONE:
        return ALONE[w], i + 1
    if w in TEEN_UNIT or w in BEFORE_TENS:
        fail("this form is only used inside 11-19 or 21-99", toks[i])
    unexpected(toks, i)


def _sub1000(toks, i):
    n = len(toks)
    w = toks[i].norm
    hundreds, j = 0, i
    if w in H_STEM and i + 1 < n and toks[i + 1].norm in H100:
        hundreds, j = H_STEM[w] * 100, i + 2
    elif w in H100:
        hundreds, j = 100, i + 1
    elif w in H200:
        hundreds, j = 200, i + 1
    elif w in COMPOUND:
        hundreds, j = COMPOUND[w], i + 1
    if not hundreds:
        return _sub100(toks, i)
    if j + 1 < n and toks[j].norm == WA and _starts_sub100(toks[j + 1]):
        rest, k = _sub100(toks, j + 1)
        return hundreds + rest, k
    return hundreds, j


def integer(toks, i, nouns=frozenset()):
    """Read the longest whole number that starts at ``toks[i]``.
    Returns ``(value, next index)``. ``nouns`` are the words that may follow
    a number as the thing counted (currency nouns); they decide whether an
    unvowelled ألفا is the dual before its noun."""
    n = len(toks)
    if toks[i].norm in ZERO:
        return 0, i + 1
    if not _starts(toks[i]):
        unexpected(toks, i)
    total, last, last_count, repeated = 0, None, 0, False
    while True:
        tok = toks[i]
        if tok.norm in SCALES:                              # ألف, ألفان: no number before it
            value, kind = SCALES[tok.norm]
            if kind == "sg":
                count = 1
            elif kind == "dual":
                count = 2
            elif kind == "pl":
                fail("a plural scale word needs a number before it", tok)
            elif tok.tanween:
                count = 1                                   # ألفاً
            elif i + 1 < n and toks[i + 1].norm in nouns:
                count = 2                                   # ألفا دينار
            else:
                fail("ambiguous without a number before it: write ألفان / ألفين for two "
                     "or ألف for one", tok)
            j = i + 1
        else:
            count, j = _sub1000(toks, i)
            if not (j < n and toks[j].norm in SCALES):
                return total + count, j
            tok = toks[j]
            value, kind = SCALES[tok.norm]
            if kind == "dual":
                fail("the dual of a scale word takes no number before it", tok)
            j += 1
        if last is not None:
            # مئة ألف وألف: the same scale twice, round hundreds then 1-99
            again = (value == last and not repeated and last_count >= 100
                     and last_count % 100 == 0 and count < 100)
            if value > last or (value == last and not again):
                fail("scale words must go from the largest to the smallest", tok)
            repeated = value == last
        total += count * value
        last, last_count, i = value, count, j
        if i + 1 < n and toks[i].norm == WA and _starts(toks[i + 1]):
            i += 1
            continue
        return total, i


# ---- money -----------------------------------------------------------------

def main_ids(cur):
    return {_ar.LANG.unit_ids(cur)[0]}


def sub_id(cur):
    return _ar.LANG.unit_ids(cur)[1]


def has_units(toks):
    return any(t.norm in UNITS and t.norm not in _NUMBER_WORDS or t.norm in QUALIFIERS
               for t in toks)


def _qualifier(toks, j):
    if j < len(toks) and toks[j].norm in QUALIFIERS:
        return frozenset({QUALIFIERS[toks[j].norm]}), j + 1
    return None, j


def _counted(toks, i):
    """One counted noun starting at ``toks[i]``: ثلاثة دنانير, دينار واحد,
    ديناران. Returns ``(Phrase, next index)``."""
    n = len(toks)
    tok = toks[i]
    error = None
    if _starts(tok) or tok.norm in ZERO:
        try:
            count, j = integer(toks, i, frozenset(UNITS))
            if j >= n:
                fail("a currency unit is expected after the number, but the text stops")
            if toks[j].norm not in UNITS:
                unexpected(toks, j, "a currency unit")
            ids, kind = UNITS[toks[j].norm]
            if kind == "du" and count != 2:
                fail("the dual of a currency noun takes no number before it", toks[j])
            allowed, k = _qualifier(toks, j + 1)
            return Phrase(count, toks[j], ids, allowed), k
        except ParseError as exc:
            error = exc
    if tok.norm in UNITS:                                    # دينار واحد, ديناران
        ids, kind = UNITS[tok.norm]
        if kind == "pl":
            fail("a plural currency noun needs a number before it", tok)
        allowed, j = _qualifier(toks, i + 1)
        if kind == "sg" and j < n and toks[j].norm in ONE_AFTER_NOUN:
            j += 1
            if allowed is None:
                allowed, j = _qualifier(toks, j)
        return Phrase(1 if kind == "sg" else 2, tok, ids, allowed), j
    if error is not None:
        raise error
    fail("this is not a number word or a currency unit", tok)


def phrases(toks):
    """Split an amount into counted currency nouns joined with و."""
    n = len(toks)
    out = []
    i = 0
    while i < n:
        if out:
            if toks[i].norm != WA:
                fail("'و' is expected between the parts of an amount, before this word", toks[i])
            i += 1
            if i >= n:
                fail("the text stops after 'و'")
        phrase, i = _counted(toks, i)
        out.append(phrase)
    return out
