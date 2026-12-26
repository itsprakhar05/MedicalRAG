import json
import os

from src.generation.prompts import COMMON


def ask(client, role, payload):
    response = client.chat.completions.create(
        model=os.getenv('GROQ_MODEL', 'llama-3.3-70b-versatile'),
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
