"""spelledout - numbers and money amounts written out in words, with the
grammar right, and read back from words.

>>> import spelledout
>>> spelledout.words(1250)
'one thousand two hundred fifty'
>>> spelledout.money("1250.50", "USD")
'one thousand two hundred fifty dollars and fifty cents'
>>> spelledout.ordinal(21)
'twenty-first'
>>> spelledout.parse("one thousand two hundred and fifty")
1250
>>> spelledout.check("1250.50", "one thousand two hundred fifty dollars and fifty cents", "USD").ok
True
"""

from .api import currencies, languages, money, ordinal, words
from .currency import Currency
from .errors import AmbiguousAmountError, ParseError, SpelledOutError
from .parsing import CheckResult, Money, check, parse, parse_money

__version__ = "0.2.0"
__all__ = [
    "words", "ordinal", "money", "languages", "currencies",
    "parse", "parse_money", "check", "Money", "CheckResult",
    "Currency", "SpelledOutError", "ParseError", "AmbiguousAmountError", "__version__",
]
