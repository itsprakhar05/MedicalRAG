import re
from functools import lru_cache

import yaml
from pydantic import Field, TypeAdapter
from typing import Annotated

from src.config import CONFIG_DIR


Tag = Annotated[str, Field(pattern=r'^[a-z][a-z0-9_]*$')]
Phrase = Annotated[str, Field(pattern=r'\w')]
Schema = TypeAdapter(dict[Tag, Annotated[list[Phrase], Field(min_length=1)]])


def words(text):
    return ' '.join(re.findall(r'\w+', text.casefold()))


@lru_cache(maxsize=1)
def tag_patterns():
    raw = yaml.safe_load((CONFIG_DIR / 'policy_schemas.yaml').read_text(encoding='utf-8'))
    tags = Schema.validate_python(raw['clause_tags'])
    return {
        tag: re.compile(r'\b(?:' + '|'.join(re.escape(words(phrase)) for phrase in phrases) + r')\b')
        for tag, phrases in tags.items()
    }


def tag_clause(breadcrumb, content):
    heading, body = words(breadcrumb), words(content)
    return {
        'tags': sorted(
            tag for tag, pattern in tag_patterns().items()
            if pattern.search(heading) or pattern.search(body)
        )
    }
