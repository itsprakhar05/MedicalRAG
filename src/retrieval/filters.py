from psycopg.types.json import Jsonb

from src.ingestion.metadata_tagger import tag_patterns


def validate_clause_tags(tags):
    unknown = sorted(set(tags) - tag_patterns().keys())
    if unknown:
        raise ValueError('Unknown clause tags: ' + ', '.join(unknown))
    return sorted(set(tags))


def metadata_filter(tags):
    if not tags:
        return None
    return Jsonb({'tags': validate_clause_tags(tags)})
