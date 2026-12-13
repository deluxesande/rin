"""Applies a student's correction dictionary to already-transcribed text, at read time.

Matching rules (deterministic, no ML): a correction's "wrong" text matches an occurrence in
served text when, after casefolding and whitespace/punctuation normalization, they are:
  1. Exactly equal (case-insensitive). Always applies, at any length: this is exactly what
     the student highlighted, so it's never gated by the conservative thresholds below.
  2. The same word in the other number form (singular<->plural), using a small suffix
     ruleset (-s/-es/-ies). Pluralizing "wrong" (so its plural occurrence is also caught) is
     allowed from 4 characters up; singularizing "wrong" (so its singular occurrence is also
     caught) needs 7+ characters, because stripping a plural suffix tends to land on a
     shorter, more generic root word (e.g. "childs" -> "child") that's more likely to appear
     unrelated elsewhere. "right" is pluralized/singularized the same way the match was found,
     so number agreement is kept ("eigenvalues" -> "eigenvectors", not "eigenvector").
  3. The same phrase once spacing, hyphens and punctuation between words are removed, so
     "data base", "data-base" and "database" all match each other (and the same number rules
     from (2) apply to the whole phrase, treated as one long word for that purpose).
  4. For a single word of 6+ characters only, one character different (inserted, deleted or
     substituted) from "wrong" (not "right"), at its exact form only (not its plural sibling).
     Shorter words are skipped: common short words have too many close neighbours for a
     one-edit match to stay safe.
Matching is case-insensitive; the replacement keeps the matched text's capitalization style
(all-caps, capitalized, or as typed) rather than always using "right" verbatim.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Callable

WORD = re.compile(r"[A-Za-z0-9']+")
VOWELS = frozenset("aeiou")
FUZZY_MIN_LENGTH = 6  # shorter words have too many one-edit neighbours to fuzzy-match safely
PLURALIZE_MIN_LENGTH = 4  # below this, a derived plural is too likely to collide with an unrelated word
SINGULARIZE_MIN_LENGTH = 7  # stricter: a derived singular tends to be a shorter, more generic word
MAX_PHRASE_WINDOW = 6  # bounds matching cost; longer "wrong" phrases are matched up to this many words

Transform = Callable[[str], str]


@dataclass(frozen=True)
class Correction:
    id: str
    wrong: str
    right: str


def normalize(text: str) -> str:
    # Canonical comparison form: Unicode-normalized, case-folded, whitespace collapsed to single spaces
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).strip()).casefold()


def squash(text: str) -> str:
    # Spacing/punctuation-insensitive form: letters and digits only, in order
    return re.sub(r"[^0-9a-z]", "", normalize(text))


def pluralize(word: str) -> str:
    # Always returns a value: the simple forward plural of a (lowercase, normalized) word
    if word.endswith("y") and len(word) > 1 and word[-2] not in VOWELS:
        return word[:-1] + "ies"
    if word[-1:] in ("s", "x", "z") or word[-2:] in ("ch", "sh"):
        return word + "es"
    return word + "s"


def singularize(word: str) -> str | None:
    # Only returns a value when the word looks like a simple regular plural
    if word.endswith("ies") and len(word) > 3:
        return word[:-3] + "y"
    if word.endswith(("ches", "shes", "xes", "zes", "ses")):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 1:
        return word[:-1]
    return None


def within_one_edit(a: str, b: str) -> bool:
    # True when b is reachable from a by at most one insertion, deletion or substitution
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        mismatches = sum(x != y for x, y in zip(a, b))
        return mismatches == 1
    shorter, longer = (a, b) if len(a) < len(b) else (b, a)
    i = j = skipped = 0
    while i < len(shorter) and j < len(longer):
        if shorter[i] == longer[j]:
            i += 1
            j += 1
        else:
            skipped += 1
            if skipped > 1:
                return False
            j += 1
    return True


def _case_like(original: str, replacement: str) -> str:
    # Keep the replacement readable in context: match ALL-CAPS or Capitalized; otherwise use it as stored
    if original.isupper() and len(original) > 1:
        return replacement.upper()
    if original[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


_AS_IS: Transform = lambda right: right  # noqa: E731


class Matcher:
    def __init__(self, corrections: list[Correction]):
        self._exact: dict[str, tuple[Correction, Transform]] = {}
        self._fuzzy: list[tuple[str, Correction]] = []
        self._squash: dict[str, tuple[Correction, Transform]] = {}
        max_window = 1
        for correction in corrections:
            tokens = WORD.findall(normalize(correction.wrong))
            if not tokens:
                continue
            if len(tokens) == 1:
                word = tokens[0]
                self._exact.setdefault(word, (correction, _AS_IS))
                if len(word) >= PLURALIZE_MIN_LENGTH:
                    self._exact.setdefault(pluralize(word), (correction, pluralize))
                if len(word) >= SINGULARIZE_MIN_LENGTH and (singular := singularize(word)) is not None:
                    self._exact.setdefault(singular, (correction, lambda right: singularize(right) or right))
                if len(word) >= FUZZY_MIN_LENGTH:
                    self._fuzzy.append((word, correction))
            max_window = min(MAX_PHRASE_WINDOW, max(max_window, len(tokens)))
            base = "".join(tokens)
            self._squash.setdefault(base, (correction, _AS_IS))
            if len(base) >= PLURALIZE_MIN_LENGTH:
                self._squash.setdefault(pluralize(base), (correction, pluralize))
            if len(base) >= SINGULARIZE_MIN_LENGTH and (singular := singularize(base)) is not None:
                self._squash.setdefault(singular, (correction, lambda right: singularize(right) or right))
        self._max_window = max_window

    def apply(self, text: str) -> str:
        if not text or not (self._exact or self._squash):
            return text
        matches = list(WORD.finditer(text))
        if not matches:
            return text
        out: list[str] = []
        cursor = 0
        i = 0
        while i < len(matches):
            match = matches[i]
            hit, consumed = None, 1
            remaining = len(matches) - i
            for window in range(min(self._max_window, remaining), 1, -1):
                span = "".join(normalize(matches[i + k].group()) for k in range(window))
                if found := self._squash.get(span):
                    hit, consumed = found, window
                    break
            if hit is None:
                token = normalize(match.group())
                hit = self._squash.get(token) or self._exact.get(token)
                if hit is None and len(token) >= FUZZY_MIN_LENGTH:
                    fuzzy_match = next((c for word, c in self._fuzzy if within_one_edit(word, token)), None)
                    hit = (fuzzy_match, _AS_IS) if fuzzy_match else None
            end = matches[i + consumed - 1].end()
            out.append(text[cursor:match.start()])
            if hit:
                correction, transform = hit
                out.append(_case_like(match.group(), transform(correction.right)))
            else:
                out.append(text[match.start():end])
            cursor = end
            i += consumed
        out.append(text[cursor:])
        return "".join(out)


def build_matcher(corrections: list[Correction]) -> Matcher:
    return Matcher(corrections)
