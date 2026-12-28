from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, LargeBinary, String, Text, Float, Integer, Index, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import NullPool

from .config import DATABASE_URL


def now():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner: Mapped[str] = mapped_column(String(36), index=True)
    title: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Asset(Base):
    funding_source: Mapped[str | None] = mapped_column(String(16))
    credential_id: Mapped[str | None] = mapped_column(String(64))
    __tablename__ = "assets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner: Mapped[str] = mapped_column(String(36), index=True)
    content_type: Mapped[str] = mapped_column(String(40))
    size: Mapped[int] = mapped_column(Integer)
    url: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[str | None] = mapped_column(String(40))
    bytes: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    storage_object_key: Mapped[str | None] = mapped_column(Text)
    verified_at: Mapped[str | None] = mapped_column(String(40))


class Character(Base):
    __tablename__ = "characters"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    asset_id: Mapped[str | None] = mapped_column(ForeignKey("assets.id"))
    image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_generation_id: Mapped[str | None] = mapped_column(ForeignKey("generations.id"))
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)
    deleted_at: Mapped[str | None] = mapped_column(String(40))


class Generation(Base):
    funding_source: Mapped[str | None] = mapped_column(String(16))
    trial_settled: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    trial_reserve: Mapped[float] = mapped_column(Float, default=0, server_default="0")
    credential_id: Mapped[str | None] = mapped_column(String(64))
    __tablename__ = "generations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("generations.id"))
    source_manga_id: Mapped[str | None] = mapped_column(ForeignKey("generations.id"))
    reference_asset_id: Mapped[str | None] = mapped_column(ForeignKey("assets.id"))
    type: Mapped[str] = mapped_column(String(10))
    origin: Mapped[str] = mapped_column(String(10), default="generated")
    action: Mapped[str] = mapped_column(String(20))
    selection_mode: Mapped[str] = mapped_column(String(10))
    user_prompt: Mapped[str] = mapped_column(Text, default="")
    model_prompt: Mapped[str] = mapped_column(Text, default="")
    architecture: Mapped[str | None] = mapped_column(String(100))
    model_id: Mapped[str | None] = mapped_column(String(100))
    model_params_json: Mapped[dict] = mapped_column(JSON, default=dict)
    submitted_config: Mapped[dict] = mapped_column(JSON, default=dict)
    request_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    character_ids_json: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    character_snapshot_json: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True)
    mage_request_id: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    output_url: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[str | None] = mapped_column(String(40))
    gems_charged: Mapped[float] = mapped_column(Float, default=0)
    gems_refunded: Mapped[float] = mapped_column(Float, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), default=now, index=True)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class AdmissionLock(Base):
    __tablename__ = "admission_lock"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    counter: Mapped[int] = mapped_column(Integer, default=0)


class UploadSignEvent(Base):
    __tablename__ = "upload_sign_events"
    __table_args__ = (Index("ix_upload_sign_events_session_created", "session_id", "created_at"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    session_id: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                  default=lambda: datetime.now(timezone.utc), index=True)


def make_engine(url):
    if url.startswith("sqlite"):
        result = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})
        @event.listens_for(result, "connect")
        def foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
        return result
    parsed = make_url(url)
    connect_args = {"prepare_threshold": None}
    if parsed.host and parsed.host.endswith((".supabase.co", ".pooler.supabase.com")):
        sslmode = parsed.query.get("sslmode", "require")
        connect_args["sslmode"] = sslmode if sslmode in {"verify-ca", "verify-full"} else "require"
    return create_engine(url, poolclass=NullPool, connect_args=connect_args)


engine = make_engine(DATABASE_URL)
Session = sessionmaker(engine, expire_on_commit=False)


def initialize_local():
    if DATABASE_URL.startswith("sqlite"):
        Base.metadata.create_all(engine)
        with Session.begin() as db:
            if db.get(AdmissionLock, 1) is None:
                db.add(AdmissionLock(id=1, counter=0))



class TrialClaim(Base):
    __tablename__ = "trial_claims"
    owner: Mapped[str] = mapped_column(String(36), primary_key=True)
    ip_hash: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class TrialVerificationAttempt(Base):
    __tablename__ = "trial_verification_attempts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner: Mapped[str] = mapped_column(String(36), index=True)
    ip_hash: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now, index=True)


class CredentialRequestEvent(Base):
    __tablename__ = "credential_request_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner: Mapped[str] = mapped_column(String(36), index=True)
    ip_hash: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now, index=True)
