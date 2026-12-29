import json
import os
import logging
from time import perf_counter
from groq import APIError

from src.config import model_settings
from src.generation.prompts import COMMON


def ask(client, role, payload):
    stage = 'review' if 'draft' in payload else 'specialist' if 'clauses' in payload else 'router'
    start = perf_counter()
    logger = logging.getLogger('uvicorn.error')
    try:
        return _complete(client, role, payload)
    except APIError as exc:
        logger.warning("Groq %s failed type=%s status=%s", stage,
                       type(exc).__name__, getattr(exc, 'status_code', None))
        raise
    finally:
        logger.info("query Groq %s=%.2fs", stage, perf_counter()-start)



def _complete(client, role, payload):
    response = client.chat.completions.create(
        model=os.getenv('GROQ_MODEL') or model_settings().generation.model,
        temperature=0,
        response_format={'type': 'json_object'},
        messages=[
            {'role': 'system', 'content': COMMON + '\n' + role},
            {'role': 'user', 'content': json.dumps(payload)},
        ],
    )
    try:
        data = json.loads(response.choices[0].message.content)
    except (ValueError, TypeError, IndexError, AttributeError):
        return {}
    return data if isinstance(data, dict) else {}
