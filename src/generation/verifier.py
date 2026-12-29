ABSTENTION = {'answer': 'I cannot answer from the available policy clauses.', 'citations': [], 'abstained': True}

QUOTE_MARKS = str.maketrans({'\u201c': '"', '\u201d': '"', '\u2018': "'", '\u2019': "'"})


def normalize_quote(text):
    """Ignore layout whitespace and equivalent typographic quotation marks only."""
    return ' '.join(text.translate(QUOTE_MARKS).split())


def verify(data, clauses):
    if not isinstance(data, dict) or not isinstance(data.get('answer'), str) or not data['answer'].strip(): return ABSTENTION.copy()
    citations = data.get('citations')
    if data.get('abstained', False) is not False or not isinstance(citations, list) or not citations: return ABSTENTION.copy()
    allowed = {str(c['id']): c['content'] for c in clauses}
    for c in citations:
        if not isinstance(c, dict) or set(c) != {'id', 'quote'} or type(c['id']) not in (str, int) or str(c['id']) not in allowed: return ABSTENTION.copy()
        quote = c.get('quote')
        if not isinstance(quote, str) or not quote.strip(): return ABSTENTION.copy()
        if normalize_quote(quote) not in normalize_quote(allowed[str(c['id'])]): return ABSTENTION.copy()
    return {'answer': data['answer'], 'citations': citations, 'abstained': False}
