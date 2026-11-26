from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class Source(BaseModel):
    name: str
    url: HttpUrl

class StartupRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schemaVersion: str = "1.0"
    recordType: Literal["STARTUP"] = "STARTUP"
    source: Source
    content: dict[str, Any]
    collectedAt: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class ProductRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schemaVersion: str = "1.0"
    recordType: Literal["PRODUCT"] = "PRODUCT"
    source: Source
    content: dict[str, Any]
    collectedAt: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class ResearchPaperRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schemaVersion: str = "1.0"
    recordType: Literal["RESEARCH_PAPER"] = "RESEARCH_PAPER"
    source: Source
    content: dict[str, Any]
    collectedAt: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class SignalRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schemaVersion: str = "1.0"
    recordType: Literal["JOB", "NEWS"]
    source: Source
    content: dict[str, Any]
    collectedAt: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("content")
    @classmethod
    def require_source_evidence(cls, value):
        if not value.get("url"):
            raise ValueError("content.url is required for traceability")
        return value
