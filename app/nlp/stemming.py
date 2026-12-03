import itertools
import re

from pymorphy3 import MorphAnalyzer

from .tokenization import content_lemmas, sentence_tokens

MORPH_ANALYZER = MorphAnalyzer()
TASKS = 'задачи:'
FURTHER_DEVELOPMENT_KEYWORDS = tuple(
    map(
        lambda x: MORPH_ANALYZER.parse(x.lower())[0].normal_form,
        ('направления', 'дальнейшие', 'улучшения', 'исследования'),
    )
)


class Stemming:
    def __init__(self):
        self.sentences = []
        self.find_further_development = False
        self.filtered_docs = []
        self.further_dev_sentence = 'Не найдены'

    def get_sentences(self, string, flag):
        self.sentences = []
        find_title_tasks = False
        for sent in string.split('\n'):
            if flag and not find_title_tasks:
                if sent.strip().lower() == TASKS:
                    find_title_tasks = True
                continue
            find_title_tasks = True
            if flag and re.match(r'^\s*цель\s*:', sent, re.I):
                continue
            for s in sentence_tokens(sent):
                self.sentences.append(s)
        return self.sentences

    def parse_text(self, string, flag):
        self.sentences = []
        self.find_further_development = False
        self.filtered_docs = []
        filtered_doc = []
        self.get_sentences(string, flag)

        for sent in self.sentences:
            token_sent = content_lemmas(sent)
            for word in token_sent:
                w = MORPH_ANALYZER.parse(word)[0].normal_form
                filtered_doc.append(w)
                if w in FURTHER_DEVELOPMENT_KEYWORDS and not flag:
                    self.find_further_development = True
                    self.further_dev_sentence = sent
            self.filtered_docs.append(filtered_doc)
            filtered_doc = []

    def get_filtered_docs(self, string, flag):
        self.parse_text(string, flag)
        return set(itertools.chain(*self.filtered_docs))

    def further_dev(self):
        return {'found_dev': self.find_further_development, 'dev_sentence': self.further_dev_sentence}
