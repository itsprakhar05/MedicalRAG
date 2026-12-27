from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


CONFIG_DIR = Path(__file__).resolve().parents[1] / 'configs'


class Section(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Embedding(Section):
    # Stored vectors and the BGE query prefix depend on this model.
    name: Literal['BAAI/bge-large-en-v1.5']


class Reranking(Section):
    name: str = Field(min_length=1)
    limit: int = Field(ge=1, le=25)
    min_score: float = Field(ge=0, le=1)


class Generation(Section):
    model: str = Field(min_length=1)
    timeout_seconds: float = Field(gt=0, allow_inf_nan=False)


class Models(Section):
    embedding: Embedding
    reranking: Reranking
    generation: Generation


@lru_cache(maxsize=1)
def model_settings() -> Models:
    return Models.model_validate(yaml.safe_load((CONFIG_DIR / 'models.yaml').read_text(encoding='utf-8')))
