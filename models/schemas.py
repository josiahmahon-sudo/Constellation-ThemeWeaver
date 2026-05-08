from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class RawRequestSchema(BaseModel):
    source: str
    source_id: str
    text: str
    author: Optional[str] = None
    created_at: Optional[datetime] = None
    votes: int = 0
    metadata: Optional[dict] = None

    model_config = {"from_attributes": True}


class ExtractedRequestSchema(BaseModel):
    feature_request: str
    user_pain: Optional[str] = None
    confidence: float = 0.5


class ThemeSchema(BaseModel):
    id: int
    title: str
    description: Optional[str] = None
    summary: Optional[str] = None
    priority_signal: str
    request_count: int
    source_breakdown: Optional[dict] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ADOStorySchema(BaseModel):
    id: int
    theme_id: int
    title: str
    description: Optional[str] = None
    acceptance_criteria: Optional[str] = None
    story_points: Optional[int] = None
    ado_work_item_id: Optional[int] = None
    ado_url: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class MockupSchema(BaseModel):
    id: int
    theme_id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class PipelineRunSchema(BaseModel):
    id: int
    started_at: datetime
    finished_at: Optional[datetime] = None
    status: str
    raw_fetched: int
    extracted_count: int
    themes_count: int
    error: Optional[str] = None

    model_config = {"from_attributes": True}
