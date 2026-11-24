"""Shared pieces of the words-to-number parsers."""

from __future__ import annotations

from dataclasses import dataclass

from .errors import ParseError


@dataclass(frozen=True)
class Token:
    raw: str        # the word as written
    norm: str       # normalised form used for look-ups
    pos: int        # zero-based character offset in the text
    index: int      # zero-based number of the white-space separated word
    tanween: bool = False   # Arabic: the word carries a fathatan (ألفاً)


@dataclass
class Phrase:
    """A counted currency noun: "five hundred fils", "ديناران"."""
    count: int
    unit: Token
    ids: frozenset                 # unit ids the noun can stand for
    allowed: frozenset | None      # ISO codes allowed by a qualifier ("Kuwaiti"), or None
    frac: tuple | None = None      # (numerator, denominator) of "and 50/100"
    merged: bool = False           # a repeated noun was folded in (مئة دينار ودينار واحد)


def fail(why, tok=None):
    """Raise a ParseError, naming the word and where it stands."""
    if tok is None:
        raise ParseError(why)
    raise ParseError(f"{why}: {tok.raw!r} (word {tok.index + 1}, character offset {tok.pos})",
                     word=tok.raw, position=tok.pos, index=tok.index)
