"""Tests for reading words back: parse, parse_money, check.

Two kinds of tests. Round trips check that everything ``words()`` and
``money()`` write is read back to the same value, for every option. The
variant tables check what people really write; every expected value there
was written by hand.
"""

import doctest
import io
import json
import os
import random
import re
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from fractions import Fraction

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "bench"))

import spelledout  # noqa: E402
from spelledout import (AmbiguousAmountError, CheckResult, Money, ParseError,  # noqa: E402
                        SpelledOutError, check, money, parse, parse_money, words)
from spelledout.cli import main as cli  # noqa: E402

EN_OPTIONS = [dict(style=s, system=y) for s in ("us", "uk") for y in ("western", "indian")]
AR_OPTIONS = [dict(gender=g, case=c, hundred=h) for g in ("m", "f")
              for c in ("nominative", "genitive", "accusative") for h in ("مئة", "مائة")]


def sample(limit):
    """Deterministic whole numbers below ``limit``: boundaries and random values."""
    rng = random.Random(20260)
    out = set()
    k = 4
    while 10 ** k <= limit:
        for d in (-2, -1, 0, 1, 2, 11, 12, 100, 101):
            out.add(10 ** k + d)
        for m in (2, 3, 11, 12, 20, 99, 100, 101, 102, 103, 111, 200, 999):
            out.add(m * 10 ** k)
            out.add(m * 10 ** k + m)
        k += 1
    for digits in range(5, len(str(limit))):
        for _ in range(250):
            out.add(rng.randrange(10 ** (digits - 1), 10 ** digits))
    out.update(range(limit - 3, limit))
    return sorted(n for n in out if 0 <= n < limit)


class RoundTrip(unittest.TestCase):
    def run_numbers(self, numbers, lang, options):
        failures = []
        count = 0
        for opts in options:
            for n in numbers:
                if opts.get("system") == "indian" and abs(n) >= 10 ** 14:
                    continue
                text = words(n, lang, **opts)
                count += 1
                try:
                    back = parse(text, lang)
                except SpelledOutError as exc:
                    back = exc
                if type(back) is not type(n) or back != n or str(back) != str(n):
                    failures.append((n, opts, text, back))
        self.assertEqual(failures[:5], [])
        return count

    def test_english_0_to_9999(self):
        self.assertEqual(self.run_numbers(range(10000), "en", EN_OPTIONS), 40000)

    def test_arabic_0_to_9999(self):
        self.assertEqual(self.run_numbers(range(10000), "ar", AR_OPTIONS), 120000)

    def test_english_large(self):
        numbers = sample(10 ** 15) + [10 ** 15, 10 ** 15 + 1, 10 ** 18 + 7, 10 ** 33,
                                      123456789012345678901234567890123456, 10 ** 36 - 1]
        self.assertGreater(self.run_numbers(numbers, "en", EN_OPTIONS), 10000)

    def test_arabic_large(self):
        self.assertGreater(self.run_numbers(sample(10 ** 15), "ar", AR_OPTIONS), 30000)

    def test_negatives(self):
        numbers = [-n for n in list(range(1, 300)) + sample(10 ** 15)[::7]]
        self.run_numbers(numbers, "en", EN_OPTIONS)
        self.run_numbers(numbers, "ar", AR_OPTIONS)

    def test_decimals(self):
        rng = random.Random(7)
        numbers = [Decimal(s) for s in ("0.5", "0.05", "1.50", "3.14", "-2.5", "-0.001", "10.10",
                                        "1000000.001", "0.0", "7.000", "999999999999999.999999",
                                        "0.1234567890", "12.0", "-999.90")]
        for _ in range(500):
            whole = rng.randrange(10 ** rng.randint(1, 14))
            digits = "".join(rng.choice("0123456789") for _ in range(rng.randint(1, 8)))
            numbers.append(Decimal(f"{rng.choice(['', '-'])}{whole}.{digits}"))
        self.run_numbers(numbers, "en", EN_OPTIONS)
        self.run_numbers(numbers, "ar", AR_OPTIONS)

    def test_money_all_currencies(self):
        majors = [0, 1, 2, 3, 10, 11, 12, 99, 100, 101, 102, 200, 1000, 2000, 1000000]
        en_options = [dict(), dict(style="uk", only=True), dict(minor="fraction"),
                      dict(minor="fraction", only=True), dict(system="indian")]
        ar_options = [dict(case=c, hundred=h, only=o) for c in ("nominative", "genitive", "accusative")
                      for h, o in (("مئة", False), ("مائة", True))]
        currencies = spelledout.currencies()
        self.assertEqual(len(currencies), 41)
        failures = []
        count = 0
        for code, cur in currencies.items():
            minors = [m for m in (0, 1, 2, 10, 11, 99, 999) if m < cur.ratio]
            for lang, options in (("en", en_options), ("ar", ar_options)):
                for opts in options:
                    for major in majors:
                        for minor in minors:
                            amount = Fraction(major) + Fraction(minor, cur.ratio)
                            text = money(amount, code, lang, **opts)
                            count += 1
                            # with the currency named, the reading must be exact
                            try:
                                got = parse_money(text, lang, currency=code)
                                ok = ((got.major, got.minor, got.currency, got.candidates)
                                      == (major, minor, code, (code,))
                                      and Fraction(got.amount) == amount
                                      and -got.amount.as_tuple().exponent == cur.exponent)
                            except SpelledOutError as exc:
                                got, ok = exc, False
                            if not ok:
                                failures.append((code, lang, opts, text, got))
                                continue
                            # without it: the currency is among the candidates, or the
                            # amount is reported as ambiguous with this reading listed
                            try:
                                free = parse_money(text, lang)
                                ok = (code in free.candidates and Fraction(free.amount) == amount
                                      and (free.currency is None) == (len(free.candidates) > 1))
                            except AmbiguousAmountError as exc:
                                free = exc
                                ok = Fraction(exc.readings[code]) == amount
                            if not ok:
                                failures.append((code, lang, opts, text, free))
        self.assertEqual(failures[:5], [])
        self.assertGreater(count, 30000)

    def test_check_accepts_what_money_writes(self):
        for code, cur in spelledout.currencies().items():
            amount = Fraction(1250) + Fraction(cur.ratio - 1, cur.ratio) * (cur.sub is not None)
            for lang in ("en", "ar"):
                text = money(amount, code, lang, only=True)
                with self.subTest(code=code, lang=lang):
                    self.assertTrue(check(amount, text, code).ok)
                    self.assertFalse(check(amount + 1, text, code).ok)


class Variants(unittest.TestCase):
    def all_equal(self, lang, expected, *texts):
        for text in texts:
            with self.subTest(text=text):
                got = parse(text, lang)
                self.assertEqual(got, expected)
                self.assertIs(type(got), type(expected))


class EnglishVariants(Variants):
    def test_and_hyphen_case_commas(self):
        self.all_equal("en", 101, "one hundred one", "one hundred and one", "One Hundred And One",
                       "ONE HUNDRED AND ONE")
        self.all_equal("en", 21, "twenty-one", "twenty one", "Twenty-One", "TWENTY ONE")
        self.all_equal("en", 1250, "one thousand two hundred fifty",
                       "one thousand two hundred and fifty", "one thousand, two hundred and fifty",
                       "One Thousand, Two Hundred Fifty", "one thousand and two hundred and fifty")
        self.all_equal("en", 1001, "one thousand one", "one thousand and one")
        self.all_equal("en", 123456,
                       "one hundred and twenty-three thousand four hundred and fifty-six",
                       "one hundred twenty three thousand, four hundred fifty six")

    def test_a_hundred_a_thousand(self):
        self.all_equal("en", 100, "a hundred", "one hundred")
        self.all_equal("en", 1000, "a thousand", "one thousand")
        self.all_equal("en", 105, "a hundred and five")
        self.all_equal("en", 150000, "a hundred and fifty thousand")
        self.all_equal("en", 1000000, "a million", "one million")
        self.all_equal("en", 1200, "one thousand two hundred", "a thousand two hundred")

    def test_twelve_hundred(self):
        self.all_equal("en", 1200, "twelve hundred")
        self.all_equal("en", 1999, "nineteen hundred ninety-nine", "nineteen hundred and ninety nine")
        self.all_equal("en", 2100, "twenty-one hundred")
        self.all_equal("en", 9999, "ninety-nine hundred ninety-nine")

    def test_decimals_and_sign(self):
        self.all_equal("en", Decimal("0.5"), "point five", "zero point five")
        self.all_equal("en", Decimal("3.14"), "three point one four")
        self.assertEqual(str(parse("one point five zero")), "1.50")
        self.all_equal("en", -5, "minus five", "negative five", "Minus Five")
        self.all_equal("en", Decimal("-0.5"), "minus zero point five", "negative point five")
        self.all_equal("en", 0, "zero", "nil", "Zero")

    def test_scales(self):
        self.all_equal("en", 10 ** 9, "one billion", "a billion")
        self.all_equal("en", 10 ** 12, "one trillion")
        self.all_equal("en", 10 ** 15, "one quadrillion")
        self.all_equal("en", 2 * 10 ** 15 + 3, "two quadrillion three", "two quadrillion and three")
        self.all_equal("en", 10 ** 33, "one decillion")
        self.all_equal("en", 100000, "one lakh", "one lac")
        self.all_equal("en", 520000, "five lakh twenty thousand", "five lakhs twenty thousand")
        self.all_equal("en", 25000000, "two crore fifty lakh", "two crores fifty lakhs")
        self.all_equal("en", 10 ** 12, "one lakh crore")

    def test_only_and_punctuation(self):
        self.all_equal("en", 5, "five only", "Five Only", "five only.", "(five)", "five.")

    def test_language_from_the_script(self):
        self.assertEqual(parse("twenty", lang=None), 20)
        self.assertEqual(parse("عشرون", lang=None), 20)
        self.assertEqual(parse("twenty", "en-GB"), 20)


class ArabicVariants(Variants):
    def test_diacritics_and_tatweel(self):
        self.all_equal("ar", 1250, "ألف ومئتان وخمسون", "أَلْفٌ وَمِئَتَانِ وَخَمْسُونَ",
                       "ألـف ومئتـان وخمسـون")
        self.all_equal("ar", 1000, "ألف", "أَلْف", "ألـــف")
        self.all_equal("ar", 8, "ثمانٍ", "ثمان", "ثماني", "ثمانياً", "ثمانية")

    def test_hamza_alef_ta_marbuta_alef_maqsura(self):
        self.all_equal("ar", 1000, "ألف", "الف")
        self.all_equal("ar", 4, "أربعة", "اربعة", "اربعه", "أربع", "اربع")
        self.all_equal("ar", 2, "اثنان", "إثنان", "أثنان")
        self.all_equal("ar", 3, "ثلاثة", "ثلاثه")
        self.all_equal("ar", 11, "إحدى عشرة", "احدى عشرة", "احدي عشره", "أحد عشر", "احد عشر")
        self.all_equal("ar", 3000, "ثلاثة آلاف", "ثلاثة الاف", "ثلاثه ألاف")

    def test_hundreds(self):
        self.all_equal("ar", 100, "مئة", "مائة", "مئه", "مائه")
        self.all_equal("ar", 200, "مئتان", "مئتين", "مائتان", "مائتين")
        self.all_equal("ar", 300, "ثلاثمئة", "ثلاثمائة", "ثلاث مئة", "ثلاث مائة", "ثلاثمئه")
        self.all_equal("ar", 800, "ثمانمئة", "ثمانمائة", "ثمان مئة", "ثماني مئة")
        self.all_equal("ar", 950, "تسعمئة وخمسون", "تسعمائة وخمسين", "تسع مئة وخمسون")

    def test_case_forms(self):
        self.all_equal("ar", 2, "اثنان", "اثنين", "اثنتان", "اثنتين")
        self.all_equal("ar", 12, "اثنا عشر", "اثني عشر", "اثنتا عشرة", "اثنتي عشرة")
        self.all_equal("ar", 20, "عشرون", "عشرين")
        self.all_equal("ar", 90, "تسعون", "تسعين")
        self.all_equal("ar", 2000, "ألفان", "ألفين", "الفين")
        self.all_equal("ar", 2000000, "مليونان", "مليونين")
        self.all_equal("ar", 2250, "ألفان ومئتان وخمسون", "ألفين ومئتين وخمسين")

    def test_gender_forms(self):
        self.all_equal("ar", 3, "ثلاثة", "ثلاث")
        self.all_equal("ar", 10, "عشرة", "عشر")
        self.all_equal("ar", 1, "واحد", "واحدة")
        self.all_equal("ar", 13, "ثلاثة عشر", "ثلاث عشرة")
        self.all_equal("ar", 18, "ثمانية عشر", "ثماني عشرة")
        self.all_equal("ar", 21, "واحد وعشرون", "إحدى وعشرون", "واحدة وعشرين")
        self.all_equal("ar", 111, "مئة وأحد عشر", "مئة وإحدى عشرة", "مئة واحد عشر")

    def test_scale_words(self):
        self.all_equal("ar", 5000, "خمسة آلاف", "خمسة الاف")
        self.all_equal("ar", 11000, "أحد عشر ألفاً", "أحد عشر ألفا", "أحد عشر ألف")
        self.all_equal("ar", 5000000, "خمسة ملايين")
        self.all_equal("ar", 3 * 10 ** 9, "ثلاثة مليارات", "ثلاثة بلايين")
        self.all_equal("ar", 10 ** 9, "مليار", "بليون")
        self.all_equal("ar", 2 * 10 ** 9, "ملياران", "مليارين", "بليونان")
        self.all_equal("ar", 5 * 10 ** 12, "خمسة تريليونات", "خمسة ترليونات")
        self.all_equal("ar", 101000, "مئة ألف وألف")
        self.all_equal("ar", 200000, "مئتا ألف", "مئتي ألف")
        self.all_equal("ar", 1000, "ألفاً")

    def test_conjunction_attached_or_apart(self):
        self.all_equal("ar", 25, "خمسة وعشرون", "خمسة و عشرون")
        self.all_equal("ar", 125, "مئة وخمسة وعشرون", "مئة و خمسة و عشرون")
        self.all_equal("ar", 101, "مئة وواحد", "مئة و واحد")

    def test_cheque_formula(self):
        self.all_equal("ar", 50, "فقط خمسون", "خمسون فقط", "خمسون لا غير", "خمسون فقط لا غير",
                       "فقط خمسون لا غير", "خمسون فقط لا غير.")

    def test_sign_zero_decimals(self):
        self.all_equal("ar", -5, "سالب خمسة", "ناقص خمسة")
        self.all_equal("ar", 0, "صفر")
        self.all_equal("ar", Decimal("3.14"), "ثلاثة فاصلة واحد أربعة", "ثلاثه فاصله واحد اربعه")

    def test_colloquial_forms(self):
        for text, expected in [
            ("اتنين", 2), ("تلاتة", 3), ("تلات", 3), ("تمانية", 8), ("تلاتين", 30), ("تمانين", 80),
            ("مية", 100), ("ميتين", 200), ("تلتمية", 300), ("تلاتمية", 300), ("ربعمية", 400),
            ("أربعمية", 400), ("خمسمية", 500), ("ستمية", 600), ("سبعمية", 700), ("تمنمية", 800),
            ("تمانمية", 800), ("تسعمية", 900), ("ألف وخمسمية", 1500), ("ميتين وخمسين", 250),
        ]:
            with self.subTest(text=text):
                self.assertEqual(parse(text, "ar"), expected)


class Malformed(unittest.TestCase):
    def test_english(self):
        for text in [
            "", "   ", "only", "and", "one and", "and one", "twenty and one", "twenty thirty",
            "hundred hundred", "one hundred hundred", "hundred", "thousand", "one two", "ten one",
            "eleven one", "twenty eleven", "one thousand one thousand", "one thousand two million",
            "one hundred thousand million", "one million million", "zero five", "five zero",
            "one point", "one point ten", "point", "three point fourteen", "minus",
            "minus minus one", "one minus", "twenty hundred", "ten hundred",
            "twelve hundred thousand", "two thousand twelve hundred", "one million two lakh",
            "one lakh two million", "five hundred lakh", "one crore one crore",
            "five hundred thousand crore", "a", "a five", "one a hundred", "fourty", "1250",
            "one hundred and", "one thousand and", "first", "twenty-first", "half", "a half",
            "one and a half", "nineteen ninety-nine", "one oh five", "five dollars", "dozen",
            "one hundred one hundred", "one thousand hundred", "five only only", "عشرون",
        ]:
            with self.subTest(text=text):
                with self.assertRaises(ParseError):
                    parse(text)

    def test_arabic(self):
        for text in [
            "ثلاثة عشرين", "عشرون وثلاثة", "عشرون ثلاثة", "مئة مئة", "ألف ألف", "ألف وألف",
            "ثلاثة ألفان", "آلاف", "ملايين", "خمسة و", "و خمسة", "وخمسة", "خمسة ستة", "ألف مئتان",
            "مئة وألف", "ثلاثة مئة", "عشرة وعشرون", "اثنان عشر", "واحد عشر", "ثلاثة فاصلة",
            "ثلاثة فاصلة عشرة", "سالب", "فقط", "لا غير", "خمسون غير", "اثنا", "أحد", "ثلاث ثلاث",
            "مليون مليار", "ألف ومليون", "خمسمئة مئة", "ثلاثة عشر عشر", "عشرون وواحد", "الثالث",
            "نصف", "ألفا", "خمسة دنانير", "twenty", "ألف وخمسة مئة", "صفر خمسة",
        ]:
            with self.subTest(text=text):
                with self.assertRaises(ParseError):
                    parse(text, "ar")

    def test_error_names_the_word_and_its_position(self):
        with self.assertRaises(ParseError) as ctx:
            parse("twenty thirty")
        self.assertEqual((ctx.exception.word, ctx.exception.position, ctx.exception.index),
                         ("thirty", 7, 1))
        self.assertIn("'thirty'", str(ctx.exception))
        with self.assertRaises(ParseError) as ctx:
            parse("one hundred hundred")
        self.assertEqual((ctx.exception.word, ctx.exception.position, ctx.exception.index),
                         ("hundred", 12, 2))
        with self.assertRaises(ParseError) as ctx:
            parse("ثلاثة عشرين", "ar")
        self.assertEqual((ctx.exception.word, ctx.exception.position, ctx.exception.index),
                         ("عشرين", 6, 1))
        with self.assertRaises(ParseError) as ctx:
            parse("one thousand and fivee")
        self.assertEqual((ctx.exception.word, ctx.exception.position), ("and", 13))
        self.assertIsInstance(ctx.exception, SpelledOutError)
        self.assertIsInstance(ctx.exception, ValueError)

    def test_bad_requests(self):
        with self.assertRaises(SpelledOutError):
            parse("five", "xx")
        for bad in (5, None, b"five"):
            with self.assertRaises(TypeError):
                parse(bad)


class MoneyParsing(unittest.TestCase):
    DINAR_FILS = ("BHD", "IQD", "JOD", "KWD")
    DINAR = ("BHD", "DZD", "IQD", "JOD", "KWD", "LYD", "TND")
    DOLLAR = ("AUD", "CAD", "HKD", "NZD", "SGD", "USD")

    def test_the_examples_of_the_specification(self):
        got = parse_money("one thousand two hundred fifty dinars and five hundred fils")
        self.assertEqual(got, Money(Decimal("1250.500"), None, 1250, 500, self.DINAR_FILS))
        self.assertEqual(str(got.amount), "1250.500")
        got = parse_money("ألف ومئتان وخمسون ديناراً وخمسمئة فلس فقط لا غير", "ar")
        self.assertEqual(got, Money(Decimal("1250.500"), None, 1250, 500, self.DINAR_FILS))

    def test_english(self):
        for text, amount, currency, candidates in [
            ("five dollars", "5.00", None, self.DOLLAR),
            ("Five Dollars Only", "5.00", None, self.DOLLAR),
            ("a dollar", "1.00", None, self.DOLLAR),
            ("one dollar and no cents", "1.00", None, self.DOLLAR),
            ("five dollars and fifty cents", "5.50", None, self.DOLLAR),
            ("five dollars fifty cents", "5.50", None, self.DOLLAR),
            ("five dollars, fifty cents", "5.50", None, self.DOLLAR),
            ("one thousand two hundred fifty and 50/100 dollars", "1250.50", None, self.DOLLAR),
            ("one thousand two hundred fifty dollars and 50/100 only", "1250.50", None, self.DOLLAR),
            ("five hundred US dollars", "500.00", "USD", ("USD",)),
            ("five hundred U.S. dollars", "500.00", "USD", ("USD",)),
            ("five New Zealand dollars", "5.00", "NZD", ("NZD",)),
            ("three euros and twenty cents", "3.20", "EUR", ("EUR",)),
            ("one penny", "0.01", "GBP", ("GBP",)),
            ("two pounds and fifty pence", "2.50", "GBP", ("GBP",)),
            ("ten pounds sterling", "10.00", "GBP", ("GBP",)),
            ("ten pounds", "10.00", None, ("EGP", "GBP", "LBP", "SDG", "SYP")),
            ("ten Egyptian pounds and fifty piastres", "10.50", "EGP", ("EGP",)),
            ("five hundred yen", "500", "JPY", ("JPY",)),
            ("two Kuwaiti dinars and five fils", "2.005", "KWD", ("KWD",)),
            ("five hundred fils", "0.500", None, self.DINAR_FILS),
            ("one and 005/1000 dinars", "1.005", None, ("BHD", "IQD", "JOD", "KWD", "LYD", "TND")),
            ("five dinars", "5", None, self.DINAR),
            ("twenty Saudi riyals", "20.00", "SAR", ("SAR",)),
            ("twenty riyals", "20", None, ("OMR", "QAR", "SAR", "YER")),
            ("twenty rials", "20", None, ("OMR", "QAR", "SAR", "YER")),
            ("three rials and two hundred fifty baisa", "3.250", "OMR", ("OMR",)),
            ("seven dirhams and twenty-five fils", "7.25", "AED", ("AED",)),
            ("fifty cents", "0.50", None,
             ("AUD", "CAD", "EUR", "HKD", "NZD", "SGD", "SOS", "USD", "ZAR")),
            ("Rupees Five Lakh Twenty Thousand and Paise Fifty Only", "520000.50", None, ("INR", "PKR")),
            ("three liras", "3.00", None, ("LBP", "SYP", "TRY")),
            ("two Lebanese pounds", "2.00", "LBP", ("LBP",)),
            ("twelve ouguiyas and one khoums", "12.20", "MRU", ("MRU",)),
            ("zero dollars", "0.00", None, self.DOLLAR),
        ]:
            with self.subTest(text=text):
                got = parse_money(text)
                self.assertEqual((str(got.amount), got.currency, got.candidates),
                                 (amount, currency, candidates))

    def test_arabic(self):
        for text, amount, currency, candidates in [
            ("دينار واحد", "1", None, self.DINAR), ("ديناران", "2", None, self.DINAR),
            ("دينارين", "2", None, self.DINAR), ("ثلاثة دنانير", "3", None, self.DINAR),
            ("أحد عشر ديناراً", "11", None, self.DINAR), ("احد عشر دينارا", "11", None, self.DINAR),
            ("مئة دينار", "100", None, self.DINAR),
            ("مئة دينار ودينار واحد", "101", None, self.DINAR),
            ("ألف دينار وديناران", "1002", None, self.DINAR),
            ("ألفا دينار", "2000", None, self.DINAR), ("ألفي دينار", "2000", None, self.DINAR),
            ("مئتا دينار", "200", None, self.DINAR), ("أحد عشر ألف دينار", "11000", None, self.DINAR),
            ("مئة ألف وألفا دينار", "102000", None, self.DINAR),
            ("ألف دينار كويتي", "1000.000", "KWD", ("KWD",)),
            ("دينار كويتي واحد", "1.000", "KWD", ("KWD",)),
            ("ديناران أردنيان", "2.000", "JOD", ("JOD",)),
            ("خمسة دنانير كويتية وخمسمئة فلس", "5.500", "KWD", ("KWD",)),
            ("دينار واحد وخمسمئة فلس", "1.500", None, self.DINAR_FILS),
            ("ديناران وفلسان", "2.002", None, self.DINAR_FILS),
            ("عشرون ديناراً ومئتان وخمسون درهماً", "20.250", "LYD", ("LYD",)),
            ("ديناران وخمسمئة مليم", "2.500", "TND", ("TND",)),
            ("عشرون ريالاً سعودياً", "20.00", "SAR", ("SAR",)),
            ("ألف ومئتان وخمسون ريالاً وخمسون هللة", "1250.50", "SAR", ("SAR",)),
            ("هللة واحدة", "0.01", "SAR", ("SAR",)), ("هللتان", "0.02", "SAR", ("SAR",)),
            ("مئة جنيه مصري", "100.00", "EGP", ("EGP",)),
            ("خمسون جنيهاً إسترلينياً", "50.00", "GBP", ("GBP",)),
            ("خمسة عشر جنيهاً", "15.00", None, ("EGP", "GBP", "SDG")),
            ("ليرة واحدة", "1.00", None, ("LBP", "SYP", "TRY")),
            ("ثلاث ليرات لبنانية", "3.00", "LBP", ("LBP",)),
            ("خمسة يورو", "5.00", "EUR", ("EUR",)),
            ("اثنان يورو وخمسون سنتاً", "2.50", "EUR", ("EUR",)),
            ("ألف وخمسمئة دولار أمريكي فقط", "1500.00", "USD", ("USD",)),
            ("فقط ألف ومئتان وخمسون دولاراً وخمسون سنتاً لا غير", "1250.50", None, self.DOLLAR),
            ("اثنتا عشرة أوقية وخمس واحد", "12.20", "MRU", ("MRU",)),
            ("أوقيتان وخمسان", "2.40", "MRU", ("MRU",)),
            ("عشرة شواكل", "10.00", "ILS", ("ILS",)), ("عشرة شواقل", "10.00", "ILS", ("ILS",)),
            ("خمسمئة فلس", "0.500", None, self.DINAR_FILS),
            ("صفر دينار", "0", None, self.DINAR),
            ("خمسة دينار", "5", None, self.DINAR),          # agreement is not checked
        ]:
            with self.subTest(text=text):
                got = parse_money(text, "ar")
                self.assertEqual((str(got.amount), got.currency, got.candidates),
                                 (amount, currency, candidates))

    def test_two_and_three_decimal_currencies(self):
        self.assertEqual(str(parse_money("one dinar and five fils", currency="KWD").amount), "1.005")
        self.assertEqual(str(parse_money("one dirham and five fils", currency="AED").amount), "1.05")
        self.assertEqual(str(parse_money("one dinar and five centimes").amount), "1.05")
        self.assertEqual(parse_money("one dinar and five centimes").currency, "DZD")
        self.assertEqual(str(parse_money("ريال واحد وثماني بيسات", "ar").amount), "1.008")
        self.assertEqual(str(parse_money("ثلاثة ريالات وثلاث هللات", "ar").amount), "3.03")
        self.assertEqual(str(parse_money("five hundred fils", currency="JOD").amount), "0.500")
        with self.assertRaises(ParseError):       # 500 fils is five dirhams
            parse_money("five hundred fils", currency="AED")
        with self.assertRaises(ParseError):
            parse_money("one dollar and one hundred cents")
        with self.assertRaises(ParseError):
            parse_money("دينار واحد وألف فلس", "ar")

    def test_amounts_that_depend_on_the_currency_are_refused(self):
        for text, lang, readings in [
            ("five fils", "en", {"AED": "0.05", "YER": "0.05", "BHD": "0.005", "IQD": "0.005",
                                 "JOD": "0.005", "KWD": "0.005"}),
            ("fifty dirhams", "en", {"AED": "50", "MAD": "50", "QAR": "0.50", "LYD": "0.050"}),
            ("خمسمئة درهم", "ar", {"AED": "500", "MAD": "500", "LYD": "0.500"}),
            ("خمسون بيسة", "ar", {"OMR": "0.050", "INR": "0.50", "PKR": "0.50"}),
        ]:
            with self.subTest(text=text):
                with self.assertRaises(AmbiguousAmountError) as ctx:
                    parse_money(text, lang)
                self.assertEqual(ctx.exception.readings,
                                 {code: Decimal(a) for code, a in readings.items()})
                for code, amount in readings.items():
                    self.assertEqual(parse_money(text, lang, currency=code).amount, Decimal(amount))
        self.assertEqual(parse_money("fifty Qatari dirhams").amount, Decimal("0.50"))
        self.assertEqual(parse_money("خمسون درهماً إماراتياً", "ar").amount, Decimal("50"))

    def test_malformed(self):
        for text in [
            "five", "dollars", "five dollars and", "five dollars and fifty",
            "five dollars and fifty fils", "five Kuwaiti dollars", "five dollars five dollars",
            "fifty cents and five dollars", "five point five dollars", "minus five dollars",
            "five and 150/100 dollars", "five and 50/1000 dollars", "twenty thirty dollars",
            "five bitcoins", "five dollars and ten cents and three cents", "five yen and ten cents",
            "dollars five cents", "five hundred", "", "five dollars and 50/100 cents",
        ]:
            with self.subTest(text=text):
                with self.assertRaises(ParseError):
                    parse_money(text)
        for text in [
            "خمسة", "دنانير", "خمسة دنانير و", "خمسة دنانير خمسمئة فلس", "خمسة دنانير وخمسون",
            "خمسة دنانير وخمسون سنتاً", "ثلاثة ديناران", "خمسة دولارات كويتية",
            "ثلاثة عشرين ديناراً", "خمسمئة فلس وخمسة دنانير", "خمسة دنانير وخمسة دنانير",
            "ألف دينار وألف دينار", "سالب خمسة دنانير",
        ]:
            with self.subTest(text=text):
                with self.assertRaises(ParseError):
                    parse_money(text, "ar")
        with self.assertRaises(ParseError) as ctx:
            parse_money("five dinars", currency="USD")
        self.assertIn("KWD", str(ctx.exception))
        with self.assertRaises(SpelledOutError):
            parse_money("five dinars", currency="XXX")
        with self.assertRaises(ParseError) as ctx:
            parse_money("five bitcoins")
        self.assertEqual((ctx.exception.word, ctx.exception.position), ("bitcoins", 5))


class Check(unittest.TestCase):
    EN = "one thousand two hundred fifty dinars and five hundred fils"
    AR = "ألف ومئتان وخمسون ديناراً وخمسمئة فلس فقط لا غير"

    def test_agreement(self):
        for args in [
            ("1250.500", self.EN, "KWD"), (Decimal("1250.5"), self.EN, "KWD"),
            ("1,250.500", self.EN, "JOD"), ("1250.500", self.AR, "KWD"), ("١٢٥٠٫٥", self.AR, "KWD"),
            ("1250.500", self.EN), ("1250.5", self.AR),
            (1250, "one thousand two hundred and fifty"), (1250, "ألف ومئتان وخمسون"),
            (1250, "one thousand two hundred fifty", "USD"),
            ("1250.50", "One Thousand Two Hundred Fifty and 50/100 Dollars Only", "USD"),
            (-5, "minus five"), ("3.14", "three point one four"), (0.5, "fifty cents", "USD"),
            ("0.05", "five fils"), ("0.005", "five fils"), ("0.50", "fifty dirhams", "QAR"),
            (50, "fifty dirhams", "AED"), (2000, "فقط ألفا دينار لا غير", "JOD"),
        ]:
            with self.subTest(args=args):
                result = check(*args)
                self.assertIsInstance(result, CheckResult)
                self.assertTrue(result.ok, result.reason)
                self.assertTrue(result)

    def test_result_fields(self):
        result = check("1250.5", self.EN, "KWD")
        self.assertEqual(result.parsed, Money(Decimal("1250.500"), "KWD", 1250, 500, ("KWD",)))
        self.assertEqual(str(result.expected), "1250.500")
        self.assertEqual(result.reason, "the words and the figure agree")
        result = check("1250.500", self.AR)
        self.assertEqual(result.parsed.candidates, ("BHD", "IQD", "JOD", "KWD"))
        self.assertIsNone(result.parsed.currency)
        result = check(1250, "one thousand two hundred fifty")
        self.assertEqual((result.parsed, result.expected), (1250, Decimal(1250)))

    def test_one_wrong_word(self):
        result = check("1250.500", "one thousand two hundred fifteen dinars and five hundred fils", "KWD")
        self.assertFalse(result.ok)
        self.assertFalse(result)
        self.assertEqual(result.parsed.amount, Decimal("1215.500"))
        self.assertIn("1215", result.reason)
        self.assertIn("1250", result.reason)
        self.assertFalse(check("1250.500", "ألف ومئتان وخمسة عشر ديناراً وخمسمئة فلس", "KWD").ok)
        self.assertFalse(check(1250, "one thousand two hundred fifteen").ok)
        self.assertFalse(check("1250.500", "one thousand two hundred fifty dinars and five hundred one fils").ok)

    def test_transposed_amount(self):
        result = check("1520.500", self.EN, "KWD")
        self.assertFalse(result.ok)
        self.assertEqual(result.reason,
                         "the main amount differs: the words say 1250 (dinar), the figure says 1520")
        self.assertFalse(check("1250.050", self.AR, "KWD").ok)
        self.assertFalse(check("2150", "ألف ومئتان وخمسون", lang="ar").ok)

    def test_wrong_currency(self):
        result = check("1250.50", "one thousand two hundred fifty dollars and fifty cents", "KWD")
        self.assertFalse(result.ok)
        self.assertIn("USD", result.reason)
        self.assertIn("KWD", result.reason)
        self.assertFalse(check("1250.500", self.AR, "SAR").ok)
        self.assertFalse(check("1250.500", self.EN, "DZD").ok)        # no fils in Algeria
        self.assertFalse(check(5, "five Jordanian dinars", "KWD").ok)
        self.assertFalse(check(50, "fifty dirhams", "QAR").ok)        # 50 dirhams are 0.50 QAR

    def test_missing_subunit(self):
        result = check("1250.500", "one thousand two hundred fifty dinars", "KWD")
        self.assertFalse(result.ok)
        self.assertEqual(result.reason,
                         "the sub-unit amount differs: the words say 0 (fils), the figure says 500")
        self.assertFalse(check("1250.500", "ألف ومئتان وخمسون ديناراً فقط لا غير", "KWD").ok)
        self.assertFalse(check("1250.500", "ألف ومئتان وخمسون ديناراً").ok)
        self.assertFalse(check("1250", self.EN, "KWD").ok)            # an extra sub-unit

    def test_unreadable_words_are_a_failed_check(self):
        for text in ["twenty thirty dollars", "", "one thousand two hundred fifty bitcoins", "١٢٥٠"]:
            result = check(1250, text, "USD")
            self.assertFalse(result.ok)
            self.assertIsNone(result.parsed)
            self.assertTrue(result.reason.startswith("the words cannot be read"))
        result = check(5, "five fils")
        self.assertFalse(result.ok)
        self.assertIsNone(result.parsed)

    def test_figure_not_valid_for_the_currency(self):
        result = check("1.234", "one dollar", "USD")
        self.assertFalse(result.ok)
        self.assertIn("at most 2 decimals", result.reason)
        self.assertFalse(check(-5, "five dollars", "USD").ok)

    def test_bad_requests_raise(self):
        for call in [lambda: check("abc", "five"), lambda: check(5, "five dollars", "XXX"),
                     lambda: check(5, "five", lang="xx")]:
            with self.assertRaises(SpelledOutError):
                call()
        with self.assertRaises(TypeError):
            check(5, 5)

    def test_language_is_detected_or_given(self):
        self.assertTrue(check(20, "عشرون").ok)
        self.assertTrue(check(20, "twenty").ok)
        self.assertFalse(check(20, "عشرون", lang="en").ok)

    def test_the_given_currency_is_preferred_to_a_plain_number(self):
        # خمسين is fifty, and also two khoums (the dual oblique); 0.2.0 read it as 50
        text = money("0.40", "MRU", "ar", case="genitive")
        result = check("0.40", text, "MRU")
        self.assertTrue(result.ok, result.reason)
        self.assertEqual((result.parsed.major, result.parsed.minor), (0, 2))
        self.assertTrue(check(50, "خمسين").ok)                    # no currency: still a number
        self.assertTrue(check(50, text, "MRU").ok)                # with the currency: either reading
        self.assertFalse(check(51, text, "MRU").ok)
        self.assertFalse(check("0.60", text, "MRU").ok)
        self.assertTrue(check(5, "خمسة", "KWD").ok)               # no unit can be read: a number
        self.assertTrue(check(20, "twenty", "USD").ok)

    def test_every_currency_and_case_checks_with_the_currency_given(self):
        from spelledout.currency import CURRENCIES
        cases = [("en", {}), ("en", {"minor": "fraction"})] + [
            ("ar", {"case": c}) for c in ("nominative", "genitive", "accusative")]
        failures = []
        count = 0
        for code, cur in CURRENCIES.items():
            subs = {0, 1, 2, 3, 10, 11, cur.ratio // 2, cur.ratio - 1} & set(range(cur.ratio))
            q = Decimal(1).scaleb(-cur.exponent)
            for lang, opts in cases:
                for major in (0, 1, 2, 3, 10, 11, 50, 100, 101, 102, 200, 1000, 2000, 1250):
                    for sub in sorted(subs) if cur.exponent else [0]:
                        amount = (Decimal(major) + Decimal(sub) / cur.ratio).quantize(q)
                        try:
                            text = money(amount, code, lang, **opts)
                        except SpelledOutError:
                            continue        # e.g. a fraction for a currency with no sub-unit
                        count += 1
                        result = check(amount, text, code)
                        if not result.ok:
                            failures.append((code, lang, opts, str(amount), text, result.reason))
        self.assertGreater(count, 10000)
        self.assertEqual(failures[:5], [])


class UnicodeForms(unittest.TestCase):
    """Arabic text in NFD keeps its hamza as a combining mark (ئ is ي + U+0654)."""

    def test_round_trip_in_every_normalization_form(self):
        import unicodedata
        self.assertEqual(parse(unicodedata.normalize("NFD", "ألف ومئتان وخمسون"), "ar"), 1250)
        self.assertEqual(parse(unicodedata.normalize("NFD", "مئة وأحد عشر"), "ar"), 111)
        failures = []
        for form in ("NFD", "NFKC", "NFKD"):
            for opts in ({}, {"gender": "f"}, {"case": "genitive"}):
                for n in range(2100):
                    text = unicodedata.normalize(form, words(n, "ar", **opts))
                    try:
                        got = parse(text, "ar")
                    except ParseError as exc:
                        got = str(exc)
                    if got != n:
                        failures.append((form, opts, n, got))
        self.assertEqual(failures[:5], [])

    def test_money_in_every_normalization_form(self):
        import unicodedata
        from spelledout.currency import CURRENCIES
        failures = []
        for form in ("NFD", "NFKC"):
            for code, cur in CURRENCIES.items():
                q = Decimal(1).scaleb(-cur.exponent)
                subs = sorted({0, 1, cur.ratio // 2, cur.ratio - 1} & set(range(cur.ratio))) if cur.exponent else [0]
                amounts = [(Decimal(major) + Decimal(sub) / cur.ratio).quantize(q)
                           for major in (0, 2, 11, 200, 1002, 1250, 3000) for sub in subs]
                for amount in amounts:
                    for case in ("nominative", "genitive"):
                        text = unicodedata.normalize(form, money(amount, code, "ar", case=case))
                        result = check(amount, text, code)
                        if not result.ok:
                            failures.append((form, code, case, str(amount), result.reason))
                        try:
                            read = parse_money(text, "ar", currency=code)
                            if read.amount != amount:
                                failures.append((form, code, case, str(amount), read.amount))
                        except ParseError as exc:
                            failures.append((form, code, case, str(amount), str(exc)))
        self.assertEqual(failures[:5], [])
        text = unicodedata.normalize("NFD", money("1250.5", "KWD", "ar"))
        self.assertTrue(check("1250.500", text, "KWD").ok)


class CommandLine(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = cli(list(args))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue().strip(), err.getvalue().strip()

    def test_parse(self):
        self.assertEqual(self.run_cli("parse", "one thousand two hundred and fifty"), (0, "1250", ""))
        self.assertEqual(self.run_cli("parse", "ألف ومئتان وخمسون"), (0, "1250", ""))
        self.assertEqual(self.run_cli("parse", "ألف ومئتان وخمسون", "--lang", "ar"), (0, "1250", ""))
        self.assertEqual(self.run_cli("parse", "minus three point one four"), (0, "-3.14", ""))
        self.assertEqual(self.run_cli("parse", "five euros and five cents"), (0, "5.05 EUR", ""))
        self.assertEqual(self.run_cli("parse", "two dinars and five hundred fils"),
                         (0, "2.500 (BHD, IQD, JOD, KWD)", ""))
        self.assertEqual(self.run_cli("parse", "two dinars and five hundred fils", "-c", "KWD"),
                         (0, "2.500 KWD", ""))

    def test_parse_json(self):
        code, out, _ = self.run_cli("parse", "ديناران وخمسمئة فلس", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {
            "kind": "money", "amount": "2.500", "currency": None,
            "candidates": ["BHD", "IQD", "JOD", "KWD"], "major": 2, "minor": 500})
        code, out, _ = self.run_cli("parse", "twenty-one", "--json")
        self.assertEqual((code, json.loads(out)), (0, {"kind": "number", "value": "21"}))

    def test_parse_errors_exit_with_2(self):
        for args in [("parse", "twenty thirty"), ("parse", "five fils"), ("parse",),
                     ("parse", "five dinars", "-c", "USD"), ("parse", "five", "-l", "xx"),
                     ("parse", "five", "-c", "USD")]:
            with self.subTest(args=args):
                code, out, err = self.run_cli(*args)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err)
        _, _, err = self.run_cli("parse", "twenty thirty")
        self.assertTrue(err.startswith("spelledout: error: "))
        self.assertIn("'thirty'", err)

    def test_check(self):
        words_ar = "ألف ومئتان وخمسون ديناراً وخمسمئة فلس"
        self.assertEqual(self.run_cli("check", "1250.500", words_ar, "--currency", "KWD"),
                         (0, "OK: the words and the figure agree", ""))
        self.assertEqual(self.run_cli("check", "1,250.500", words_ar, "-c", "KWD")[0], 0)
        code, out, err = self.run_cli("check", "1520.500", words_ar, "--currency", "KWD")
        self.assertEqual((code, err), (1, ""))
        self.assertTrue(out.startswith("MISMATCH: the main amount differs"))
        self.assertEqual(self.run_cli("check", "1250.500", words_ar, "-c", "SAR")[0], 1)
        self.assertEqual(self.run_cli("check", "12", "twelve")[0], 0)
        self.assertEqual(self.run_cli("check", "12", "twenty")[0], 1)
        self.assertEqual(self.run_cli("check", "-5", "minus five")[0], 0)
        self.assertEqual(self.run_cli("check", "12", "twenty thirty")[0], 1)

    def test_check_json(self):
        code, out, _ = self.run_cli("check", "1250.500", "one thousand two hundred fifty dinars",
                                    "-c", "KWD", "--json")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out), {
            "ok": False, "expected": "1250.500",
            "parsed": {"kind": "money", "amount": "1250.000", "currency": "KWD",
                       "candidates": ["KWD"], "major": 1250, "minor": 0},
            "reason": "the sub-unit amount differs: the words say 0 (fils), the figure says 500"})
        code, out, _ = self.run_cli("check", "7", "seven", "--json")
        self.assertEqual((code, json.loads(out)["ok"], json.loads(out)["parsed"]),
                         (0, True, {"kind": "number", "value": "7"}))

    def test_check_errors_exit_with_2(self):
        for args in [("check", "abc", "five"), ("check", "5", "five dollars", "-c", "XXX"),
                     ("check", "5"), ("check",), ("check", "5", "five", "-l", "xx")]:
            with self.subTest(args=args):
                code, out, err = self.run_cli(*args)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err)

    def test_the_old_command_line_is_unchanged(self):
        self.assertEqual(self.run_cli("1250.50", "--currency", "USD"),
                         (0, "one thousand two hundred fifty dollars and fifty cents", ""))
        self.assertEqual(self.run_cli("--version"), (0, f"spelledout {spelledout.__version__}", ""))


class Documentation(unittest.TestCase):
    def test_version(self):
        self.assertEqual(spelledout.__version__, "0.2.2")
        with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
            self.assertIn('version = "0.2.2"', f.read())
        with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as f:
            self.assertIn("## 0.2.2", f.read())

    def test_readme_examples_run(self):
        """Every ``>>>`` example of the "Reading words back" section is executed."""
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            readme = f.read()
        section = re.search(r"^## Reading words back\n(.*?)^## ", readme, re.S | re.M).group(1)
        blocks = re.findall(r"```python\n(.*?)```", section, re.S)
        examples = "\n".join(blocks)
        self.assertGreaterEqual(examples.count(">>>"), 15)
        test = doctest.DocTestParser().get_doctest(examples, {}, "README", "README.md", 0)
        runner = doctest.DocTestRunner(optionflags=doctest.IGNORE_EXCEPTION_DETAIL)
        out = io.StringIO()
        runner.run(test, out=out.write)
        self.assertEqual(runner.failures, 0, out.getvalue())

    def test_docstring_examples_run(self):
        import spelledout.parsing
        for module in (spelledout, spelledout.parsing):
            result = doctest.testmod(module)
            self.assertEqual(result.failed, 0)
            self.assertGreater(result.attempted, 0)


class Bench(unittest.TestCase):
    def test_runner_skips_without_a_blind_set_and_scores_one(self):
        import run as bench
        out = io.StringIO()
        with redirect_stdout(out):
            code = bench.main(["--blind", os.path.join(ROOT, "bench", "no-such-file.py")])
        self.assertEqual(code, 0)
        self.assertIn("skipped", out.getvalue())

        blind = {
            "PARSE": [{"text": "twenty-one", "lang": "en", "value": "21"},
                      {"text": "عشرون", "lang": "ar", "value": "20"},
                      {"text": "twenty", "lang": "en", "value": "21"}],            # wrong on purpose
            "MONEY": [{"text": "five euros", "lang": "en", "amount": "5.00", "currency": "EUR"},
                      {"text": "خمسة دنانير", "lang": "ar", "amount": "5", "currency": None},
                      {"text": "five fils", "lang": "en", "amount": "0.005", "currency": None}],
            "INVALID": [{"text": "twenty thirty", "lang": "en"},
                        {"text": "ثلاثة عشرين", "lang": "ar"},
                        {"text": "twenty", "lang": "en"}],                         # wrong on purpose
        }
        out = io.StringIO()
        with redirect_stdout(out):
            failures = bench.evaluate(blind)
        report = out.getvalue()
        self.assertEqual(failures, 3)
        self.assertIn("PARSE en: 1/2", report)
        self.assertIn("PARSE ar: 1/1", report)
        self.assertIn("MONEY en: 1/2", report)
        self.assertIn("MONEY ar: 1/1", report)
        self.assertIn("INVALID en: 1/2", report)
        self.assertIn("INVALID ar: 1/1", report)
        self.assertEqual(report.count("FAIL"), 3)


if __name__ == "__main__":
    unittest.main()
