"""API 请求 / 响应模型。"""
from __future__ import annotations

from pydantic import BaseModel, Field


class DecisionRequest(BaseModel):
    approved: bool
    comment: str = Field(default="", max_length=1000)


class SampleTriageRequest(BaseModel):
    sample_id: str = Field(min_length=1, max_length=255)
