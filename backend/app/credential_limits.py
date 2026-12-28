"""Shared admission for credential checks; never store raw keys or IP addresses."""
from datetime import datetime, timezone, timedelta
from fastapi import HTTPException
from sqlalchemy import select, func, update, delete, or_
from .db import Session, AdmissionLock, CredentialRequestEvent
from .trial import ip_key
from .config import MOCK


def admit(request):
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    ip_hash = "mock-network" if MOCK else ip_key(request)
    with Session.begin() as db:
        db.execute(update(AdmissionLock).where(AdmissionLock.id == 1).values(counter=AdmissionLock.counter + 1))
        db.execute(delete(CredentialRequestEvent).where(CredentialRequestEvent.created_at < cutoff))
        count = select(func.count()).select_from(CredentialRequestEvent)
        if db.scalar(count) >= 300 or db.scalar(count.where(or_(CredentialRequestEvent.owner == request.state.owner, CredentialRequestEvent.ip_hash == ip_hash))) >= 30:
            raise HTTPException(429, "Too many key checks. Try again in a minute.", headers={"Retry-After": "60"})
        db.add(CredentialRequestEvent(owner=request.state.owner, ip_hash=ip_hash))
