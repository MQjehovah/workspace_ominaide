"""Persistence for deep research tasks."""

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, JSON, String, Text, func

from core.database.base import Base


class ResearchTask(Base):
    __tablename__ = "research_tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    query = Column(String(500), nullable=False)
    depth = Column(String(20), nullable=False, default="standard")
    status = Column(String(20), nullable=False, default="queued", index=True)
    progress = Column(Integer, nullable=False, default=0)
    stage = Column(String(120), nullable=True)
    plan = Column(JSON, nullable=True)
    sources = Column(JSON, nullable=True)
    report = Column(Text, nullable=True)
    save_note = Column(Boolean, nullable=False, default=True)
    note_id = Column(Integer, nullable=True, index=True)
    error = Column(Text, nullable=True)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
