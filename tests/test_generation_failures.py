from unittest.mock import MagicMock
import httpx
import pytest
from groq import NotFoundError
from src.generation import pipeline


def test_missing_provider_model_is_not_missing_policy_evidence(monkeypatch):
    client = MagicMock()
    client.__enter__.return_value = client
    client.chat.completions.create.side_effect = NotFoundError(
        "Model not found",
        response=httpx.Response(404, request=httpx.Request("POST", "https://api.groq.com")),
        body=None,
    )
    monkeypatch.setattr(pipeline, 'Groq', lambda **kwargs: client)
    with pytest.raises(pipeline.GenerationUnavailable):
        pipeline.generate('What is ICU charge?', [
            {'id': 1, 'breadcrumb': 'Definitions', 'content': 'ICU charges include ICU bed expenses.'}
        ])
