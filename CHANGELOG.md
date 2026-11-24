# Changelog

## 0.2.0

The inverse direction: words to a number, and a check that a figure and its
words agree. The existing functions and their output are unchanged.

- `parse(text, lang="en")`: cardinal number words to an `int`, or to a
  `Decimal` when there is a decimal part. Reads everything `words()` writes
  in every option, plus common variants: English with or without "and",
  hyphens, any case, "a hundred", "twelve hundred", "nil", lakh and crore;
  Arabic with or without diacritics, hamza / alif / ة / ى variants, مئة or
  مائة, nominative or oblique, masculine or feminine, و attached or apart,
  فقط and لا غير, and a short fixed list of colloquial forms.
- `parse_money(text, lang="en", currency=None)`: an amount with its unit
  words to a `Money` (`amount`, `currency`, `major`, `minor`,
  `candidates`), with 0, 2 or 3 decimals as the currency requires. A unit
  word shared by several currencies gives `currency=None` and the list of
  candidates; a country name in the text or the `currency` argument settles
  it. When the candidates give different amounts the function raises
  `AmbiguousAmountError`.
- `check(amount, text, currency=None, lang=None)`: a `CheckResult` (`ok`,
  `parsed`, `expected`, `reason`). The language is detected from the script.
- `ParseError` (a `SpelledOutError`) with the offending `word`, its
  `position` and its `index`. Malformed or ambiguous text is refused, never
  read approximately.
- Command line: `spelledout parse TEXT` and `spelledout check AMOUNT TEXT`,
  with `--lang`, `--currency` and `--json`; `check` exits with 0 or 1.
- `bench/run.py` scores the readers on a blind set (`bench/blind.py`) when
  one is present.
  Result of the single run: 688 of 708; every failure is a refusal, none a
  wrong number.
- Not included: ordinals, fractions, digits mixed with words, colloquial
  Arabic beyond the listed forms. See the README.

## 0.1.0

First release.

- `words`, `ordinal`, `money`: numbers, ordinals and money amounts written
  out in words. Input as `int`, `Decimal`, digit string or `float` (read
  through its `repr`); all arithmetic is exact.
- English: US wording, British "and" (`style="uk"`), lakh / crore
  (`system="indian"`), cheque fraction (`minor="fraction"`), up to 10^36.
- Arabic (Modern Standard): gender polarity, 11-19, dual and plural of
  hundreds, thousands and millions, and the number / case of the counted
  currency noun; masculine and feminine currencies; nominative by default
  with `case=` for the oblique forms; ordinals 1-99; up to 10^15.
- 41 currencies with their ISO 4217 decimals (0, 2 or 3), including every
  currency of the Arab world. Amounts with too many decimals are refused
  unless a `rounding` mode is given.
- Cheque ending (`only=True`): "... only", "فقط ... لا غير".
- `spelledout` command line tool and `python -m spelledout`.
