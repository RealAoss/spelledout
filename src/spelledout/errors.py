"""The one exception type raised for input ``spelledout`` refuses to write out."""


class SpelledOutError(ValueError):
    """Raised when a value cannot be written out exactly as given.

    Examples: a malformed number string, an amount with more decimals than
    the currency has, a number beyond the largest scale word, an unknown
    language, currency or option.

    ``spelledout`` never guesses: it raises this error instead of silently
    rounding, truncating or picking one of two readings.
    """


class ParseError(SpelledOutError):
    """Raised when words cannot be read back as a number or an amount.

    ``word`` is the offending word as it was written, ``position`` its
    zero-based character offset in the text and ``index`` its zero-based
    word number (words are separated by white space). All three are ``None``
    when the problem is not tied to one word (an empty text, a text that
    stops too early).
    """

    def __init__(self, message, word=None, position=None, index=None):
        super().__init__(message)
        self.word = word
        self.position = position
        self.index = index


class AmbiguousAmountError(ParseError):
    """Raised by ``parse_money`` when the unit words fit several currencies
    that give DIFFERENT amounts ("five fils" is 0.005 KWD but 0.05 AED).

    ``readings`` maps each ISO code to the amount under that reading. Pass
    ``currency=`` to ``parse_money`` to choose one.
    """

    def __init__(self, message, readings, word=None, position=None, index=None):
        super().__init__(message, word, position, index)
        self.readings = dict(readings)
