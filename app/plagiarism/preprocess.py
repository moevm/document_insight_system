import re
import unicodedata
from functools import lru_cache

from pymorphy3 import MorphAnalyzer

from .config import INVISIBLE_CHARACTERS, LATIN_TO_CYRILLIC

MORPH = MorphAnalyzer()


@lru_cache(maxsize=200_000)
def _lemma(word):
    return MORPH.parse(word)[0].normal_form


@lru_cache(maxsize=1)
def _stop_words():
    from app.main.checks.report_checks.watery_phrase_settings import WateryPhrase

    words = WateryPhrase.SERVICE_WORDS + WateryPhrase.ABSTRACT_WORDS
    return frozenset(_lemma(word) for word in words)


def normalize(text):
    text = unicodedata.normalize('NFKC', text)
    text = text.translate(LATIN_TO_CYRILLIC)
    text = ''.join(' ' if char in INVISIBLE_CHARACTERS or unicodedata.category(char) == 'Cf' else char for char in text)
    text = re.sub(r'-\s*\n', '', text)
    return re.sub(r'\s+', ' ', text).lower().strip()


def tokenize(text):
    words = re.findall(r'[^\W\d_]+', normalize(text), flags=re.UNICODE)
    stop_words = _stop_words()
    return [lemma for word in words if (lemma := _lemma(word)) not in stop_words]
