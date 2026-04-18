import uuid
from datetime import datetime, timezone

from sqlalchemy import String, Integer, Text, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


def _uuid() -> str:
    return str(uuid.uuid4())

def _now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id:               Mapped[str]      = mapped_column(String, primary_key=True, default=_uuid)
    email:            Mapped[str]      = mapped_column(String, unique=True, nullable=False, index=True)
    hashed_password:  Mapped[str]      = mapped_column(String, nullable=False)
    created_at:       Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    resumes: Mapped[list["Resume"]] = relationship("Resume", back_populates="user")


class Resume(Base):
    __tablename__ = "resumes"

    id:             Mapped[str]      = mapped_column(String, primary_key=True, default=_uuid)
    user_id:        Mapped[str]      = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    filename:       Mapped[str]      = mapped_column(String, nullable=False)
    size_bytes:     Mapped[int]      = mapped_column(Integer, nullable=False)
    page_count:     Mapped[int]      = mapped_column(Integer, nullable=True)
    extracted_text: Mapped[str]      = mapped_column(Text, nullable=True)
    created_at:     Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    user:     Mapped["User"]          = relationship("User", back_populates="resumes")
    analyses: Mapped[list["Analysis"]] = relationship("Analysis", back_populates="resume")


class Analysis(Base):
    __tablename__ = "analyses"

    id:             Mapped[str]           = mapped_column(String, primary_key=True, default=_uuid)
    resume_id:      Mapped[str]           = mapped_column(String, ForeignKey("resumes.id"), nullable=False, index=True)
    status:         Mapped[str]           = mapped_column(String, nullable=False, default="pending")  # pending | done | failed
    model:          Mapped[str]           = mapped_column(String, nullable=False)
    prompt_version: Mapped[str]           = mapped_column(String, nullable=False, default="v1")
    result:         Mapped[str | None]    = mapped_column(Text, nullable=True)   # JSON blob
    error:          Mapped[str | None]    = mapped_column(Text, nullable=True)
    created_at:     Mapped[datetime]      = mapped_column(DateTime(timezone=True), default=_now)
    completed_at:   Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True)

    resume: Mapped["Resume"] = relationship("Resume", back_populates="analyses")
