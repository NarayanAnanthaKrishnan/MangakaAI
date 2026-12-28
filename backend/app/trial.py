"""Durable sponsored admission. Call reserve inside the existing admission lock."""
import os
import hmac
import ipaddress
from datetime import datetime, timezone, timedelta
import httpx
from fastapi import HTTPException
from sqlalchemy import select, func, update, delete, or_, case, and_
from .config import SPONSORED_TRIAL_ENABLED, TRIAL_TOTAL_GEMS, TRIAL_SESSION_GEMS, TRIAL_IP_SESSIONS, MOCK, SECRET
from .db import Generation, Project, TrialClaim, TrialVerificationAttempt, AdmissionLock, Session
TERMINAL = {'failed', 'cancelled', 'completed'}
RESERVE = {'manga': 250}

def rows(db, owner=None):
    query = select(Generation).where(Generation.funding_source == 'trial')
    if owner:
        query = query.join(Project).where(Project.owner == owner)
    return list(db.scalars(query))

def committed(jobs):
    return sum((max(0, j.gems_charged - j.gems_refunded) if j.status in TERMINAL and j.trial_settled else max(j.trial_reserve, j.gems_charged - j.gems_refunded) for j in jobs))

def state(db, owner):
    net = Generation.gems_charged - Generation.gems_refunded
    positive = case((net > 0, net), else_=0)
    contribution = case((and_(Generation.status.in_(TERMINAL), Generation.trial_settled == 1), positive), else_=case((Generation.trial_reserve > positive, Generation.trial_reserve), else_=positive))
    base = select(func.coalesce(func.sum(contribution), 0)).where(Generation.funding_source == 'trial')
    global_commitment = db.scalar(base)
    own_commitment = db.scalar(base.join(Project).where(Project.owner == owner, Generation.type == "manga"))
    configured = bool(MOCK or all(os.getenv(name) for name in ('TURNSTILE_SECRET_KEY', 'TURNSTILE_SITE_KEY', 'TURNSTILE_HOSTNAME')))
    ready = SPONSORED_TRIAL_ENABLED and configured
    paused = bool(db.scalar(select(Generation.id).where(Generation.funding_source == 'trial', Generation.gems_charged > Generation.trial_reserve).limit(1)))
    result = {'enabled': SPONSORED_TRIAL_ENABLED, 'configured': configured, 'challenge_required': not MOCK and (not bool(db.get(TrialClaim, owner))), 'site_key': os.getenv('TURNSTILE_SITE_KEY', ''), 'available': {}, 'states': {}}
    for kind in RESERVE:
        query = select(func.count(), func.coalesce(func.sum(case((or_(Generation.status.not_in(TERMINAL), Generation.trial_settled == 0), 1), else_=0)), 0), func.coalesce(func.sum(case((or_(Generation.status == 'completed', Generation.gems_charged > Generation.gems_refunded), 1), else_=0)), 0)).select_from(Generation).join(Project).where(Generation.funding_source == 'trial', Project.owner == owner, Generation.type == kind)
        count, running, used = db.execute(query).one()
        available = ready and not paused and not running and not used and count < 3 and own_commitment + RESERVE[kind] <= TRIAL_SESSION_GEMS and global_commitment + RESERVE[kind] <= TRIAL_TOTAL_GEMS
        result['available'][kind] = available
        result['states'][kind] = 'running' if running else 'used' if used else 'available' if available else 'unavailable'
    result['available']['anime'] = False
    result['states']['anime'] = 'requires_key'
    return result

def ip_key(request):
    # Trust the forwarded address only at the Vercel edge; otherwise use the socket peer.
    raw = request.headers.get('x-forwarded-for', '') if os.getenv('VERCEL') else request.client.host
    try:
        address = ipaddress.ip_address(raw.strip())
        bucket = str(ipaddress.ip_network(str(address) + '/64', strict=False)) if address.version == 6 else str(address)
    except ValueError:
        raise HTTPException(403, 'Could not verify trial eligibility.') from None
    return hmac.new(SECRET.encode(), ('trial-ip:' + bucket).encode(), 'sha256').hexdigest()

def claim(db, request, token=None):
    if not db.get(TrialClaim, request.state.owner):
        raise HTTPException(403, {'code': 'trial_challenge', 'message': 'Verify your free trial before continuing.'})

def ensure_claim(request, token):
    """No network operation is performed while a database lock is held."""
    owner = request.state.owner
    with Session() as db:
        if db.get(TrialClaim, owner):
            return
        if not any(state(db, owner)['available'].values()):
            raise HTTPException(401, 'Connect your Mage key to continue.')
    ip_hash = ip_key(request)
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    with Session.begin() as db:
        db.execute(update(AdmissionLock).where(AdmissionLock.id == 1).values(counter=AdmissionLock.counter + 1))
        db.execute(delete(TrialVerificationAttempt).where(TrialVerificationAttempt.created_at < cutoff))
        attempts = select(func.count()).select_from(TrialVerificationAttempt)
        if db.scalar(attempts) >= 120 or db.scalar(attempts.where(or_(TrialVerificationAttempt.owner == owner, TrialVerificationAttempt.ip_hash == ip_hash))) >= 5:
            raise HTTPException(429, 'Too many verification attempts. Try again in a minute.')
        db.add(TrialVerificationAttempt(owner=owner, ip_hash=ip_hash))
    if not MOCK:
        try:
            response = httpx.post('https://challenges.cloudflare.com/turnstile/v0/siteverify', data={'secret': os.getenv('TURNSTILE_SECRET_KEY'), 'response': token}, timeout=5)
            response.raise_for_status()
            data = response.json()
            expected = os.getenv('TURNSTILE_HOSTNAME', '')
            if not expected or not data.get('success') or data.get('hostname') != expected or (data.get('action') != 'sponsored-trial'):
                raise ValueError()
        except Exception:
            raise HTTPException(403, {'code': 'trial_challenge', 'message': 'Complete the trial verification and try again.'}) from None
    with Session.begin() as db:
        db.execute(update(AdmissionLock).where(AdmissionLock.id == 1).values(counter=AdmissionLock.counter + 1))
        if db.get(TrialClaim, owner):
            return
        day_cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        count = db.scalar(select(func.count()).select_from(TrialClaim).where(TrialClaim.ip_hash == ip_hash, TrialClaim.created_at >= day_cutoff))
        if count >= TRIAL_IP_SESSIONS:
            raise HTTPException(429, 'Free trials are temporarily unavailable on this network. You can connect your Mage key.')
        if not any(state(db, owner)['available'].values()):
            raise HTTPException(401, 'Connect your Mage key to continue.')
        db.add(TrialClaim(owner=owner, ip_hash=ip_hash))

def reserve(db, request, data, kind):
    if kind != "manga":
        raise HTTPException(401, "Connect your Mage key to generate videos.")
    if data.action != 'create' or data.selection_mode != 'auto' or data.model_params or data.architecture or data.model_id:
        raise HTTPException(401, 'Connect your Mage key for custom settings or additional changes.')
    if not state(db, request.state.owner)['available'][kind]:
        raise HTTPException(401, 'The free trial for this creation is unavailable. Connect your Mage key to continue.')
    claim(db, request, data.trial_token)
    return RESERVE[kind]
