"""Unified agent event storage."""

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, JSON, String, Text, func

from core.database.base import Base


class AgentEvent(Base):
    __tablename__ = "agent_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    event_type = Column(String(32), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="pending", index=True)
    title = Column(String(240), nullable=False)
    body = Column(Text, nullable=True)
    source = Column(String(32), nullable=False, default="system")
    source_id = Column(String(120), nullable=True, index=True)
    session_id = Column(String(120), nullable=True, index=True)
    run_id = Column(Integer, nullable=True, index=True)
    machine_id = Column(String(120), nullable=True, index=True)
    payload = Column(JSON, nullable=True)
    resolution = Column(JSON, nullable=True)
    requires_action = Column(Boolean, nullable=False, default=True)
    priority = Column(Integer, nullable=False, default=50)
    dedupe_key = Column(String(240), nullable=True, index=True)
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
    resolved_at = Column(DateTime, nullable=True)
