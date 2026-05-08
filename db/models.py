from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Float, ForeignKey, Boolean, JSON
)
from sqlalchemy.orm import relationship, DeclarativeBase


class Base(DeclarativeBase):
    pass


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"

    id = Column(Integer, primary_key=True)
    started_at = Column(DateTime, default=datetime.utcnow)
    finished_at = Column(DateTime, nullable=True)
    status = Column(String(20), default="running")  # running | success | failed
    raw_fetched = Column(Integer, default=0)
    extracted_count = Column(Integer, default=0)
    themes_count = Column(Integer, default=0)
    error = Column(Text, nullable=True)


class RawRequest(Base):
    __tablename__ = "raw_requests"

    id = Column(Integer, primary_key=True)
    source = Column(String(100), nullable=False)
    source_id = Column(String(255), nullable=False)
    text = Column(Text, nullable=False)
    author = Column(String(255), nullable=True)
    created_at = Column(DateTime, nullable=True)
    votes = Column(Integer, default=0)
    metadata_ = Column("metadata", JSON, nullable=True)
    fetched_at = Column(DateTime, default=datetime.utcnow)
    pipeline_run_id = Column(Integer, ForeignKey("pipeline_runs.id"), nullable=True)

    extracted_requests = relationship("ExtractedRequest", back_populates="raw_request")


class ExtractedRequest(Base):
    __tablename__ = "extracted_requests"

    id = Column(Integer, primary_key=True)
    raw_request_id = Column(Integer, ForeignKey("raw_requests.id"), nullable=False)
    feature_request = Column(Text, nullable=False)
    user_pain = Column(Text, nullable=True)
    confidence = Column(Float, default=0.5)
    pipeline_run_id = Column(Integer, ForeignKey("pipeline_runs.id"), nullable=True)

    raw_request = relationship("RawRequest", back_populates="extracted_requests")
    theme_links = relationship("ThemeRequest", back_populates="extracted_request")


class Theme(Base):
    __tablename__ = "themes"

    id = Column(Integer, primary_key=True)
    title = Column(String(500), nullable=False)
    description = Column(Text, nullable=True)
    summary = Column(Text, nullable=True)
    priority_signal = Column(String(20), default="medium")  # high | medium | low
    request_count = Column(Integer, default=0)
    source_breakdown = Column(JSON, nullable=True)  # {"outlook": 3, "teams": 2}
    pipeline_run_id = Column(Integer, ForeignKey("pipeline_runs.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    # RICE scoring (AI-estimated)
    rice_reach = Column(Float, nullable=True)
    rice_impact = Column(Float, nullable=True)
    rice_confidence = Column(Float, nullable=True)
    rice_effort = Column(Float, nullable=True)
    rice_score = Column(Float, nullable=True)

    theme_requests = relationship("ThemeRequest", back_populates="theme")
    ado_stories = relationship("ADOStory", back_populates="theme")
    mockups = relationship("Mockup", back_populates="theme")


class ThemeRequest(Base):
    __tablename__ = "theme_requests"

    id = Column(Integer, primary_key=True)
    theme_id = Column(Integer, ForeignKey("themes.id"), nullable=False)
    extracted_request_id = Column(Integer, ForeignKey("extracted_requests.id"), nullable=False)

    theme = relationship("Theme", back_populates="theme_requests")
    extracted_request = relationship("ExtractedRequest", back_populates="theme_links")


class ADOStory(Base):
    __tablename__ = "ado_stories"

    id = Column(Integer, primary_key=True)
    theme_id = Column(Integer, ForeignKey("themes.id"), nullable=False)
    title = Column(String(500), nullable=False)
    description = Column(Text, nullable=True)
    acceptance_criteria = Column(Text, nullable=True)
    story_points = Column(Integer, nullable=True)
    ado_work_item_id = Column(Integer, nullable=True)
    ado_url = Column(String(1000), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    theme = relationship("Theme", back_populates="ado_stories")
    mockups = relationship("Mockup", back_populates="story")


class Mockup(Base):
    __tablename__ = "mockups"

    id = Column(Integer, primary_key=True)
    theme_id = Column(Integer, ForeignKey("themes.id"), nullable=False)
    story_id = Column(Integer, ForeignKey("ado_stories.id"), nullable=True)
    html_content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    theme = relationship("Theme", back_populates="mockups")
    story = relationship("ADOStory", back_populates="mockups")


class DefectSnapshot(Base):
    __tablename__ = "defect_snapshots"

    id = Column(Integer, primary_key=True)
    pipeline_run_id = Column(Integer, ForeignKey("pipeline_runs.id"), nullable=True)
    work_item_id = Column(Integer, nullable=False)
    title = Column(String(500), nullable=False)
    state = Column(String(100), nullable=True)
    severity = Column(String(100), nullable=True)
    priority = Column(String(50), nullable=True)
    assigned_to = Column(String(255), nullable=True)
    created_date = Column(DateTime, nullable=True)
    ado_url = Column(String(1000), nullable=True)
    fetched_at = Column(DateTime, default=datetime.utcnow)


class EmailSummary(Base):
    __tablename__ = "email_summaries"

    id = Column(Integer, primary_key=True)
    pipeline_run_id = Column(Integer, ForeignKey("pipeline_runs.id"), nullable=True)
    source_id = Column(String(255), nullable=False)   # Graph message id
    subject = Column(String(500), nullable=True)
    from_address = Column(String(255), nullable=True)
    received_at = Column(DateTime, nullable=True)
    summary = Column(Text, nullable=True)
    needs_response = Column(Boolean, default=False)
    response_reason = Column(Text, nullable=True)
    fetched_at = Column(DateTime, default=datetime.utcnow)


class TeamsSummary(Base):
    __tablename__ = "teams_summaries"

    id = Column(Integer, primary_key=True)
    pipeline_run_id = Column(Integer, ForeignKey("pipeline_runs.id"), nullable=True)
    channel_display_name = Column(String(255), nullable=False)
    summary = Column(Text, nullable=True)
    message_count = Column(Integer, default=0)
    period_start = Column(DateTime, nullable=True)
    period_end = Column(DateTime, nullable=True)
    fetched_at = Column(DateTime, default=datetime.utcnow)


class AppSetting(Base):
    """Global key/value settings (Anthropic API key, etc). Values are encrypted at rest."""
    __tablename__ = "app_settings"

    key = Column(String(100), primary_key=True)
    value_encrypted = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ConnectorConfig(Base):
    """One row per configured data source. config_json_encrypted holds the type-specific settings."""
    __tablename__ = "connector_configs"

    id = Column(Integer, primary_key=True)
    connector_type = Column(String(50), nullable=False)
    name = Column(String(255), nullable=False)
    enabled = Column(Boolean, default=True)
    config_json_encrypted = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
