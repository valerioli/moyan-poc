"""Public help notes only. Never look up a project or a user for an anonymous request."""
from functools import lru_cache
import json
import re
from pathlib import Path

BOOKS = ('guide_qa', 'water_qa', 'practice_qa')

@lru_cache(maxsize=1)
def library():
    folder = Path(__file__).resolve().parent / 'knowledge'
    return tuple(row for name in BOOKS
                 for row in json.loads((folder / (name + '.json')).read_text('utf8')))

def _matches(term, text):
    term = term.lower()
    if re.fullmatch('[a-z]{1,4}', term):
        return bool(re.search(r'(?<![a-z])' + term + r'(?![a-z])', text))
    return term in text

def find(question):
    text = question.strip().lower()
    best, score = None, 0
    for row in library():
        if text in (row['q'].lower(), row['en'].lower()):
            return row
        groups = row['terms']
        if groups and all(any(_matches(term, text) for term in group) for group in groups):
            if len(groups) > score:
                best, score = row, len(groups)
    return best

def notes(question, history):
    row = find(question)
    # Include the product workflow for follow-ups about the service itself.
    apply = library()[0]
    facts = [apply] if row and row['id'].startswith('guide-') else []
    if row and row not in facts:
        facts.append(row)
    if not row and re.search(r'膜研|平台|本站|申报|moyan|application process', question, re.I):
        facts.append(apply)
    return '\n'.join(x['q'] + ' ' + x['answer'] for x in facts)
