import hashlib
import logging
from io import BytesIO
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
from tempfile import SpooledTemporaryFile
from typing import Literal
from urllib.parse import urlparse, quote

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse, JSONResponse
from itsdangerous import URLSafeSerializer, BadSignature
from mage_space import MageAPIError, MageError
from app.credentials import Mage, request_key, require_key, identifier, check_identifier, provider_auth_error
from app.config import REQUIRE_USER_API_KEY, SPONSORED_TRIAL_ENABLED
from app.credentials import funding_source
from app import trial
from PIL import Image
from pydantic import BaseModel, Field
from sqlalchemy import select, func, update, delete, or_

from app.config import (MOCK, AUTO, SECRET, SHOW_GEM_BALANCE, MAX_CONCURRENT_JOBS_PER_SESSION,
                        MAX_CONCURRENT_JOBS_GLOBAL, MAX_GENERATIONS_PER_SESSION_PER_MINUTE,
                        MAX_UPLOAD_SIGNS_PER_SESSION_PER_MINUTE, MAX_UPLOAD_SIGNS_GLOBAL_PER_MINUTE)
from app.db import Session, Project, Asset, Character, Generation, AdmissionLock, UploadSignEvent, initialize_local, now, uid
from app.catalog import catalog
from app.model_router import route, resolve_model, auto_settings
from app.prompts import manga_prompt, anime_prompt, with_audio_cue, without_audio_cue, story_language, LANGUAGE_PIN

MEDIA = Path(__file__).parent / "media"
TERMINAL = {"completed", "failed", "cancelled"}
MAX_UPLOAD = 100 * 1024 * 1024

def fallback_upload_limit():
    return 4 * 1024 * 1024 if os.getenv("VERCEL") else MAX_UPLOAD
signer = URLSafeSerializer(SECRET, salt="mangaka-session")

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_app):
    initialize_local()
    yield


app = FastAPI(title="Mangaka AI", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def session_middleware(request: Request, call_next):
    cookie = request.cookies.get("mangaka_session")
    owner = None
    if cookie:
        try:
            owner = signer.loads(cookie)
        except BadSignature:
            pass
    request.state.owner = owner or uid()
    funding_token = funding_source.set(None)
    raw_key = request.headers.get("X-Mage-Api-Key", "").strip() if REQUIRE_USER_API_KEY else ""
    valid = not raw_key or (raw_key.startswith("mage_sk_") and 8 < len(raw_key) <= 512 and all(33 <= ord(c) <= 126 for c in raw_key))
    token = request_key.set(raw_key if valid and raw_key else None)
    try:
        if request.method in {"POST","PUT","PATCH","DELETE"} and request.headers.get("sec-fetch-site")=="cross-site":
            response = JSONResponse({"detail":"Cross-site changes are not allowed."}, status_code=403)
        elif not valid:
            response = JSONResponse({"detail": "Enter a valid Mage API key beginning with mage_sk_."}, status_code=401)
        else:
            try:
                response = await call_next(request)
            except Exception:
                # Do not serialize exception objects, request headers, or traceback locals.
                logger.warning("Studio request failed.")
                response = JSONResponse({"detail": "The request could not finish. Please try again."}, status_code=500)
    finally:
        request_key.reset(token)
        funding_source.reset(funding_token)
    if not owner:
        response.set_cookie("mangaka_session", signer.dumps(request.state.owner), httponly=True,
                            secure=bool(os.getenv("VERCEL")), samesite="strict", max_age=60 * 60 * 24 * 365)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def owned_project(db, owner, project_id):
    project = db.get(Project, project_id)
    if not project or project.owner != owner:
        raise HTTPException(404, "Story not found.")
    return project


def owned_job(db, owner, job_id):
    job = db.get(Generation, job_id)
    if not job:
        raise HTTPException(404, "Creation not found.")
    owned_project(db, owner, job.project_id)
    return job


def owned_asset(db, owner, asset_id):
    asset = db.get(Asset, asset_id)
    if not asset or asset.owner != owner:
        raise HTTPException(404, "Upload not found.")
    return asset


def public_project(project):
    return {key: getattr(project, key) for key in ("id", "title", "created_at")}


def public_job(job):
    data = {column.name: getattr(job, column.name) for column in Generation.__table__.columns
            if column.name not in {"trial_reserve", "trial_settled", "credential_id", "request_payload", "submitted_config", "idempotency_key", "character_snapshot_json"}}
    data["characters_used"] = [{**{k: member[k] for k in ("id", "name", "description")},
                                "portrait_used": member.get("portrait_used", bool(member.get("asset_id")))}
                               for member in (job.character_snapshot_json or {}).get("members", [])]
    data["pdf_import_id"] = (job.request_payload or {}).get("pdf_import_id")
    data["pdf_page_number"] = (job.request_payload or {}).get("pdf_page_number")
    data["expired"] = expired(job.expires_at)
    data["billing_pending"] = job.funding_source == "trial" and job.status in TERMINAL and not job.trial_settled
    data["submission_pending"] = job.status == "queued" and not job.mage_request_id
    data["recovery_message"] = "This older trial video was never confirmed. It will not be resubmitted; its funding reservation remains protected." if data["submission_pending"] and job.funding_source == "trial" and job.type == "anime" else None
    return data


def expired(value):
    return bool(value and datetime.fromisoformat(value.replace("Z", "+00:00")) <= datetime.now(timezone.utc))


def media_url(url):
    origin = os.getenv("SHOWCASE_PUBLIC_ORIGIN", "").rstrip("/")
    sample_paths = ("finished-manga.jpg", "finished-anime.mp4",
                    "midnight-train-manga.jpg", "midnight-train-anime.mp4")
    if origin.startswith("https://") and url in {origin+"/examples/"+name for name in sample_paths}:
        return url
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or not (
        parsed.hostname == "mage.space" or parsed.hostname.endswith(".mage.space")
    ) or parsed.username or parsed.password or parsed.port not in (None, 443):
        raise HTTPException(502, "Media is temporarily unavailable.")
    return url


def validate_image(file, content_type):
    try:
        with Image.open(file) as image:
            if image.format != {"image/png": "PNG", "image/jpeg": "JPEG"}[content_type]:
                raise ValueError("format")
            image.verify()
        # Decode the complete image too. JPEG verify alone can miss truncated data.
        file.seek(0)
        with Image.open(file) as image:
            image.load()
        file.seek(0)
    except (OSError, ValueError, KeyError, Image.DecompressionBombError, SyntaxError):
        raise HTTPException(422, "Choose a valid JPEG or PNG image.")


def check_asset(asset):
    if expired(asset.expires_at):
        raise HTTPException(410, "This upload expired. Upload it again.")
    if asset.verified_at:
        return asset.url if MOCK else media_url(asset.url)
    if MOCK:
        if asset.bytes is None:
            raise HTTPException(409, "Complete your upload first.")
        from io import BytesIO
        validate_image(BytesIO(asset.bytes), asset.content_type)
        asset.verified_at = now()
        return asset.url
    try:
        with httpx.stream("GET", media_url(asset.url), timeout=30, follow_redirects=False) as response:
            if response.status_code != 200:
                raise HTTPException(409, "Complete your upload first.")
            with SpooledTemporaryFile(max_size=1024*1024) as file:
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > asset.size or size > MAX_UPLOAD:
                        raise HTTPException(413, "The image is larger than declared.")
                    file.write(chunk)
                file.seek(0)
                validate_image(file, asset.content_type)
                if size != asset.size:
                    logger.info("Verified valid CDN image rendition (%d bytes; upload declared %d).", size, asset.size)
    except httpx.HTTPError:
        raise HTTPException(503, "Could not verify your upload. Try again.")
    asset.verified_at = now()
    return asset.url


@app.get("/health", include_in_schema=False)
@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/models")
def models():
    if SPONSORED_TRIAL_ENABLED and not request_key.get(): funding_source.set("trial")
    snapshot = catalog.get()
    return {"models": [
        {**{k:m[k] for k in ("architecture","model_id","name","description","type","estimates","supports_image_edit",
                               "supports_image_to_video","supports_video_edit","supports_reference_images","supports_additional_references","max_references","default_gems","supports_audio_toggle","audio_default","supports_draft","is_new")},
         "durations":m["options"].get("duration", []), "resolutions":m["options"].get("resolution", []),
         "aspect_ratios":m["options"].get("aspect_ratio", []),
         "defaults":{k:v for k,v in m["defaults"].items() if k in {"duration","resolution","aspect_ratio"}}}
        for m in snapshot], "auto": {**AUTO, "manga": auto_settings("manga")}, "custom_available": bool(snapshot)}


@app.get("/api/trial")
def trial_status(request: Request):
    with Session() as db:
        return trial.state(db, request.state.owner)


class TrialClaimInput(BaseModel):
    trial_token: str = Field(default="", max_length=2048)


@app.post("/api/trial/claim")
def claim_trial(data: TrialClaimInput, request: Request):
    trial.ensure_claim(request, data.trial_token)
    with Session() as db:
        return trial.state(db, request.state.owner)


def upload_funding(request, asset_id=None):
    with Session() as db:
        if asset_id:
            asset = owned_asset(db, request.state.owner, asset_id)
            funding_source.set(asset.funding_source)
        elif SPONSORED_TRIAL_ENABLED and not request_key.get() and any(trial.state(db,request.state.owner)["available"].values()):
            if not db.get(trial.TrialClaim,request.state.owner):
                raise HTTPException(403, "Verify your free trial before uploading.")
            funding_source.set("trial")
        elif request_key.get():
            funding_source.set("byok")
    require_key()


class ProjectInput(BaseModel):
    title: str = Field(default="Untitled story", min_length=1, max_length=200)


@app.post("/api/projects", status_code=201)
def create_project(data: ProjectInput, request: Request):
    with Session.begin() as db:
        project = Project(owner=request.state.owner, title=data.title.strip() or "Untitled story")
        db.add(project)
        db.flush()
        return public_project(project)


@app.get("/api/projects")
def projects(request: Request):
    with Session() as db:
        thumbnail = select(Generation.output_url).where(
            Generation.project_id == Project.id, Generation.type == "manga",
            Generation.status == "completed", Generation.output_url.is_not(None),
            (Generation.expires_at.is_(None)) | (Generation.expires_at > now()),
        ).order_by(Generation.created_at.desc(), Generation.id.desc()).limit(1).scalar_subquery()
        rows = db.execute(select(Project, thumbnail).where(Project.owner == request.state.owner)
                          .order_by(Project.created_at.desc()))
        return {"projects": [{**public_project(project), "thumbnail_url": url} for project, url in rows]}


@app.get("/api/projects/{project_id}")
def project_detail(project_id: str, request: Request):
    with Session() as db:
        project = owned_project(db, request.state.owner, project_id)
        jobs = db.scalars(select(Generation).where(Generation.project_id == project_id).order_by(Generation.created_at, Generation.id))
        return {"project": public_project(project), "generations": [public_job(j) for j in jobs]}


class UploadInput(BaseModel):
    content_type: Literal["image/jpeg", "image/png"]
    size: int = Field(gt=0)


def reserve_upload_sign(owner):
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=60)
    with Session.begin() as db:
        db.execute(update(AdmissionLock).where(AdmissionLock.id == 1).values(counter=AdmissionLock.counter + 1))
        db.execute(delete(UploadSignEvent).where(UploadSignEvent.created_at < cutoff))
        recent = select(func.count()).select_from(UploadSignEvent).where(UploadSignEvent.created_at >= cutoff)
        if db.scalar(recent) >= MAX_UPLOAD_SIGNS_GLOBAL_PER_MINUTE or db.scalar(
            recent.where(UploadSignEvent.session_id == owner)
        ) >= MAX_UPLOAD_SIGNS_PER_SESSION_PER_MINUTE:
            raise HTTPException(429, "Too many upload requests. Please try again in a minute.")
        db.add(UploadSignEvent(session_id=owner, created_at=datetime.now(timezone.utc)))


@app.post("/api/uploads/sign")
def sign_upload(data: UploadInput, request: Request):
    upload_funding(request)
    if data.size > MAX_UPLOAD:
        raise HTTPException(413, "This image is too large. Please choose one up to 100 MB.")
    reserve_upload_sign(request.state.owner)
    asset_id = uid()
    if MOCK:
        ticket = {"upload_url": f"/api/uploads/{asset_id}", "method": "PUT",
                  "headers": {"Content-Type": data.content_type}, "url": f"/api/uploads/{asset_id}",
                  "max_bytes": MAX_UPLOAD, "url_expires_at": (datetime.now(timezone.utc)+timedelta(days=30)).isoformat(),
                  "upload_url_expires_at": (datetime.now(timezone.utc)+timedelta(minutes=15)).isoformat()}
    else:
        try:
            with Mage(timeout=20) as mage:
                ticket = mage.uploads.create(content_type=data.content_type)
        except MageError as error:
            provider_auth_error(error)
            raise HTTPException(503, "Uploads are temporarily unavailable.")
        media_url(ticket["url"])
        if data.size > ticket["max_bytes"]:
            limit_mb = ticket["max_bytes"] / (1024 * 1024)
            raise HTTPException(413, f"This image is too large for this upload. Please choose one up to {limit_mb:g} MB.")
    with Session.begin() as db:
        db.add(Asset(funding_source=funding_source.get(), credential_id=identifier(), id=asset_id, owner=request.state.owner, content_type=data.content_type,
                     size=data.size, url=ticket["url"], expires_at=ticket["url_expires_at"]))
    return {**ticket, "asset_id": asset_id, "fallback_url": f"/api/uploads/{asset_id}",
            "fallback_max_bytes": fallback_upload_limit(),
            "storage_fallback_url": f"/api/uploads/{asset_id}/storage-ticket" if upload_storage() else None}


def upload_storage():
    origin = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    if MOCK or not origin or not key:
        return None
    bucket = quote(os.getenv("SUPABASE_UPLOAD_BUCKET") or "mangaka-uploads", safe="")
    return f"{origin}/storage/v1", bucket, {"Authorization": f"Bearer {key}", "apikey": key}


def staging_path(asset):
    return quote(f"{asset.owner}/{asset.id}", safe="/")


@app.post("/api/uploads/{asset_id}/storage-ticket")
def storage_upload_ticket(asset_id: str, request: Request):
    upload_funding(request, asset_id)
    storage = upload_storage()
    if not storage:
        raise HTTPException(503, "Backup image storage is unavailable.")
    base, bucket, headers = storage
    with Session() as db:
        asset = owned_asset(db, request.state.owner, asset_id)
        check_identifier(asset.credential_id)
        if expired(asset.expires_at) or asset.verified_at or asset.size <= fallback_upload_limit():
            raise HTTPException(409, "This upload is no longer awaiting a file.")
        path = staging_path(asset)
        content_type = asset.content_type
    try:
        response = httpx.post(f"{base}/object/upload/sign/{bucket}/{path}",
                              headers={**headers, "x-upsert": "false"}, json={}, timeout=15)
        response.raise_for_status()
        signed = response.json()["url"]
        if not signed.startswith(f"/object/upload/sign/{bucket}/{path}?"):
            raise ValueError("Unexpected upload URL")
    except (httpx.HTTPError, KeyError, ValueError):
        raise HTTPException(503, "Backup image storage is temporarily unavailable.")
    return {"upload_url": base + signed, "method": "PUT",
            "headers": {"Content-Type": content_type, "x-upsert": "false"}}


def recover_staged_upload(asset_id, owner):
    storage = upload_storage()
    if not storage:
        return False
    base, bucket, headers = storage
    with Session() as db:
        asset = owned_asset(db, owner, asset_id)
        path, size = staging_path(asset), asset.size
        if size <= fallback_upload_limit():
            return False
    try:
        with httpx.stream("GET", f"{base}/object/authenticated/{bucket}/{path}",
                          headers=headers, timeout=60, follow_redirects=False) as response:
            if response.status_code in {400, 404}:
                return False
            response.raise_for_status()
            raw = bytearray()
            for chunk in response.iter_bytes():
                if len(raw) + len(chunk) > size:
                    raise HTTPException(413, "The image is larger than declared.")
                raw.extend(chunk)
        upload_via_backend(asset_id, owner, bytes(raw))
        return True
    except httpx.HTTPError:
        raise HTTPException(503, "Could not retrieve the backup image. Try again.")


def upload_via_backend(asset_id, owner, body):
    require_key()
    with Session.begin() as db:
        asset = db.scalar(select(Asset).where(Asset.id == asset_id, Asset.owner == owner).with_for_update())
        if not asset:
            raise HTTPException(404, "Upload not found.")
        check_identifier(asset.credential_id)
        if len(body) != asset.size:
            raise HTTPException(422, "Image size does not match.")
        validate_image(BytesIO(body), asset.content_type)
        if MOCK:
            if asset.bytes is not None and asset.bytes != body:
                raise HTTPException(409, "This image is already saved. Start a new upload.")
            asset.bytes = body
            asset.verified_at = now()
            return
        # A browser may have completed the PUT even though its CORS response failed.
        try:
            check_asset(asset)
            return
        except HTTPException as error:
            if error.status_code not in {409, 503}:
                raise
        # Never change the source image of an existing creation or saved character.
        linked = db.scalar(select(func.count()).select_from(Generation).where(Generation.reference_asset_id == asset_id))
        saved = db.scalar(select(func.count()).select_from(Character).where(Character.asset_id == asset_id))
        historical = any(
            member.get("asset_id") == asset_id
            for snapshot in db.scalars(select(Generation.character_snapshot_json).join(Project).where(Project.owner == owner))
            for member in (snapshot or {}).get("members", [])
        )
        if linked or saved or historical or asset.storage_object_key:
            raise HTTPException(409, "This image is already in use. Start a new upload.")
        try:
            with Mage(timeout=45, max_retries=1) as mage:
                ticket = mage.uploads.upload(body, content_type=asset.content_type)
            asset.url = media_url(ticket["url"])
            asset.expires_at = ticket["url_expires_at"]
            asset.verified_at = None
        except MageError as error:
            provider_auth_error(error)
            logger.warning("Server-side image upload failed (%s).", type(error).__name__)
            raise HTTPException(503, "Could not transfer your image to Mage. Please try again.")


@app.put("/api/uploads/{asset_id}")
async def put_upload(asset_id: str, request: Request):
    upload_funding(request, asset_id)
    with Session() as db:
        asset = owned_asset(db, request.state.owner, asset_id)
        expected_size, content_type = asset.size, asset.content_type
    if expected_size > fallback_upload_limit():
        raise HTTPException(413, "This image is too large for the backup upload. Choose a smaller image.")
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != content_type:
        raise HTTPException(422, "The image type does not match the upload.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > expected_size:
            raise HTTPException(413, "Image too large.")
        body.extend(chunk)
    if len(body) != expected_size:
        raise HTTPException(422, "Image size does not match.")
    await run_in_threadpool(upload_via_backend, asset_id, request.state.owner, bytes(body))
    return Response(status_code=204)


@app.get("/api/uploads/{asset_id}")
def mock_media(asset_id: str, request: Request):
    if not MOCK:
        raise HTTPException(404)
    with Session() as db:
        asset = owned_asset(db, request.state.owner, asset_id)
        if asset.bytes is None or expired(asset.expires_at):
            raise HTTPException(404)
        return Response(asset.bytes, media_type=asset.content_type)


def asset_metadata(asset):
    return {"asset_id": asset.id, "url": asset.url, "content_type": asset.content_type,
            "size": asset.size, "expires_at": asset.expires_at}


@app.post("/api/uploads/{asset_id}/complete")
def complete_upload(asset_id: str, request: Request):
    upload_funding(request, asset_id)
    owner = request.state.owner
    try:
        with Session.begin() as db:
            asset = owned_asset(db, owner, asset_id)
            check_asset(asset)
            return asset_metadata(asset)
    except HTTPException as error:
        if error.status_code not in {409, 503} or not recover_staged_upload(asset_id, owner):
            raise
    with Session.begin() as db:
        asset = owned_asset(db, owner, asset_id)
        check_asset(asset)
        result = asset_metadata(asset)
        path = staging_path(asset)
    base, bucket, headers = upload_storage()
    try:
        httpx.delete(f"{base}/object/{bucket}/{path}", headers=headers, timeout=10).raise_for_status()
    except httpx.HTTPError:
        logger.warning("Could not remove completed staging upload.")
    return result


@app.get("/api/assets/{asset_id}")
def asset_details(asset_id: str, request: Request):
    return complete_upload(asset_id, request)


def character_storage():
    origin = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    if MOCK or not origin or not key:
        return None
    bucket = quote(os.getenv("SUPABASE_CHARACTER_BUCKET") or "mangaka-characters", safe="")
    return origin, bucket, {"Authorization":f"Bearer {key}", "apikey":key}


def read_character_image(url, content_type=None):
    if MOCK:
        if url == "/api/mock-media/manga":
            raw = (MEDIA / "mock.png").read_bytes()
            content_type = "image/png"
        else:
            raise HTTPException(422, "Choose a valid manga page.")
    else:
        try:
            with httpx.stream("GET", media_url(url), timeout=30, follow_redirects=False) as response:
                response.raise_for_status()
                content_type = content_type or response.headers.get("content-type", "").split(";")[0]
                raw = bytearray()
                for chunk in response.iter_bytes():
                    raw.extend(chunk)
                    if len(raw) > MAX_UPLOAD:
                        raise HTTPException(413, "The character image is too large.")
                raw = bytes(raw)
        except httpx.HTTPError:
            raise HTTPException(503, "Could not retrieve the character image. Try again.")
    validate_image(BytesIO(raw), content_type)
    return raw, content_type


def promote_character_asset(asset, raw=None):
    storage = character_storage()
    if not storage or asset.storage_object_key or expired(asset.expires_at):
        return
    origin, bucket, headers = storage
    if raw is None:
        raw, _ = read_character_image(asset.url, asset.content_type)
    path = f"{asset.owner}/{asset.id}"
    try:
        with httpx.Client(timeout=60) as client:
            response = client.post(f"{origin}/storage/v1/object/{bucket}/{quote(path, safe='/')}",
                                   headers={**headers, "Content-Type":asset.content_type, "x-upsert":"true"},
                                   content=raw)
            response.raise_for_status()
        asset.storage_object_key = path
    except httpx.HTTPError:
        logger.warning("Character storage copy unavailable; retaining the temporary image.")


def character_image_url(asset, *, submission=False):
    if MOCK:
        if expired(asset.expires_at):
            raise HTTPException(410, "A character image expired. Replace it before creating.")
        return asset.url
    if asset.storage_object_key:
        storage = character_storage()
        if storage:
            origin, bucket, headers = storage
            try:
                response = httpx.post(f"{origin}/storage/v1/object/sign/{bucket}/{quote(asset.storage_object_key, safe='/')}",
                                      headers=headers, json={"expiresIn":86400 if submission else 3600}, timeout=15)
                response.raise_for_status()
                path = response.json()["signedURL"]
                if not path.startswith("/"):
                    raise ValueError("Unexpected storage URL")
                return origin + ("/storage/v1" if path.startswith("/object/") else "") + path
            except (httpx.HTTPError, KeyError, ValueError):
                if expired(asset.expires_at):
                    raise HTTPException(503, "Saved character storage is temporarily unavailable.")
    if expired(asset.expires_at):
        raise HTTPException(410, "A character image expired. Replace it before creating.")
    return asset.url


def owned_character(db, owner, character_id):
    character = db.get(Character, character_id)
    if not character or character.deleted_at:
        raise HTTPException(404, "Character not found.")
    owned_project(db, owner, character.project_id)
    return character


def public_character(db, character):
    asset = db.get(Asset, character.asset_id) if character.asset_id else None
    url, status = None, "expired" if character.asset_id else "description_only"
    if asset:
        try:
            url = character_image_url(asset)
            status = "durable" if asset.storage_object_key and url != asset.url else "temporary"
        except HTTPException as error:
            status = "unavailable" if error.status_code == 503 else "expired"
    return {"id":character.id, "project_id":character.project_id, "name":character.name,
            "description":character.description, "asset_id":character.asset_id, "image_url":url,
            "source_generation_id":character.source_generation_id, "storage_status":status,
            "expires_at":asset.expires_at if asset and status != "durable" else None,
            "created_at":character.created_at, "updated_at":character.updated_at}


def character_asset(db, owner, project_id, asset_id, source_id):
    if bool(asset_id) == bool(source_id):
        raise HTTPException(400, "Choose one portrait or manga page.")
    if source_id:
        source = completed(db.get(Generation, source_id), project_id, "manga")
        if source.origin == "uploaded" and source.reference_asset_id:
            asset_id = source.reference_asset_id
        else:
            asset = db.scalar(select(Asset).where(Asset.owner == owner, Asset.url == source.output_url))
            if not asset:
                raw, content_type = read_character_image(source.output_url)
                asset = Asset(owner=owner, url=source.output_url, content_type=content_type,
                              size=len(raw), expires_at=source.expires_at, bytes=raw if MOCK else None,
                              verified_at=now())
                db.add(asset)
                db.flush()
                promote_character_asset(asset, raw)
                return asset
            asset_id = asset.id
    asset = owned_asset(db, owner, asset_id)
    if not asset.storage_object_key:
        check_asset(asset)
        promote_character_asset(asset)
    return asset


class CharacterCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=300)
    asset_id: str | None = None
    source_generation_id: str | None = None


class CharacterUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=300)
    asset_id: str | None = None
    source_generation_id: str | None = None
    remove_portrait: bool = False


@app.get("/api/projects/{project_id}/characters")
def list_characters(project_id: str, request: Request):
    with Session() as db:
        owned_project(db, request.state.owner, project_id)
        characters = db.scalars(select(Character).where(Character.project_id == project_id, Character.deleted_at.is_(None)).order_by(Character.created_at, Character.id))
        return {"characters":[public_character(db, c) for c in characters]}


@app.post("/api/projects/{project_id}/characters", status_code=201)
def create_character(project_id: str, data: CharacterCreate, request: Request):
    with Session.begin() as db:
        owned_project(db, request.state.owner, project_id)
        name, description = data.name.strip(), data.description.strip()
        if not name or (data.source_generation_id and not description):
            raise HTTPException(400, "Enter a name and describe the character if saving from manga.")
        if not (description or data.asset_id or data.source_generation_id):
            raise HTTPException(400, "Describe your character or upload a portrait.")
        asset = (character_asset(db, request.state.owner, project_id, data.asset_id, data.source_generation_id)
                 if data.asset_id or data.source_generation_id else None)
        character = Character(project_id=project_id, name=name, description=description,
                              asset_id=asset.id if asset else None, image_url=asset.url if asset else None,
                              source_generation_id=data.source_generation_id)
        db.add(character)
        db.flush()
        return public_character(db, character)


@app.patch("/api/characters/{character_id}")
def update_character(character_id: str, data: CharacterUpdate, request: Request):
    with Session.begin() as db:
        character = owned_character(db, request.state.owner, character_id)
        name = data.name.strip() if data.name is not None else character.name
        description = data.description.strip() if data.description is not None else character.description
        replacing = bool(data.asset_id or data.source_generation_id)
        if data.remove_portrait and replacing:
            raise HTTPException(400, "Choose whether to remove or replace the portrait.")
        source = character.source_generation_id
        if replacing:
            source = data.source_generation_id
        elif data.remove_portrait:
            source = None
        if not name or (source and not description):
            raise HTTPException(400, "Enter a name and describe the character if saving from manga.")
        if not (description or replacing or (character.asset_id and not data.remove_portrait)):
            raise HTTPException(400, "Describe your character or upload a portrait.")
        if replacing:
            asset = character_asset(db, request.state.owner, character.project_id, data.asset_id, data.source_generation_id)
            character.asset_id, character.image_url = asset.id, asset.url
            character.source_generation_id = data.source_generation_id
        elif data.remove_portrait:
            # Keep the owned Asset intact for historical generation snapshots.
            character.asset_id = character.image_url = character.source_generation_id = None
        character.name, character.description, character.updated_at = name, description, now()
        return public_character(db, character)


@app.delete("/api/characters/{character_id}", status_code=204)
def delete_character(character_id: str, request: Request):
    with Session.begin() as db:
        character = owned_character(db, request.state.owner, character_id)
        character.deleted_at = character.updated_at = now()
    return Response(status_code=204)


class UploadedManga(BaseModel):
    pdf_import_id: str | None = Field(default=None, min_length=8, max_length=64)
    pdf_page_number: int | None = Field(default=None, ge=1)
    project_id: str
    asset_id: str
    idempotency_key: str = Field(default_factory=uid, min_length=8, max_length=64)


@app.post("/api/generations/upload-manga", status_code=201)
def upload_manga(data: UploadedManga, request: Request):
    with Session.begin() as db:
        project = owned_project(db, request.state.owner, data.project_id)
        key = hashlib.sha256(f"{request.state.owner}:{data.idempotency_key}".encode()).hexdigest()
        db.execute(update(AdmissionLock).where(AdmissionLock.id == 1).values(counter=AdmissionLock.counter+1))
        existing = db.scalar(select(Generation).where(Generation.idempotency_key == key))
        if existing:
            if existing.origin != "uploaded" or existing.project_id != data.project_id or existing.reference_asset_id != data.asset_id or (existing.request_payload or {}).get("pdf_import_id") != data.pdf_import_id or (existing.request_payload or {}).get("pdf_page_number") != data.pdf_page_number:
                raise HTTPException(409, "This submission key was already used.")
            return public_job(existing)
        if bool(data.pdf_import_id) != bool(data.pdf_page_number):
            raise HTTPException(422, "PDF import ID and page number are required together.")
        if data.pdf_import_id and db.scalar(select(func.count()).select_from(Generation).where(
            Generation.project_id == data.project_id, Generation.origin == "uploaded",
            Generation.request_payload["pdf_import_id"].as_string().is_not(None))) >= 10:
            raise HTTPException(409, "This story already has 10 PDF-imported pages.")
        asset = owned_asset(db, request.state.owner, data.asset_id)
        url = check_asset(asset)
        assign_draft_title(db, project, "Uploaded manga")
        job = Generation(project_id=data.project_id, type="manga", origin="uploaded",
                         action="create", selection_mode="auto", reference_asset_id=asset.id,
                         request_payload={"pdf_import_id":data.pdf_import_id,"pdf_page_number":data.pdf_page_number},
                         status="completed", output_url=url, expires_at=asset.expires_at, idempotency_key=key)
        db.add(job)
        db.flush()
        return public_job(job)


class GenerationInput(BaseModel):
    funding: Literal["trial", "byok"] = "byok"
    trial_token: str = Field(default="", max_length=2048)
    project_id: str
    user_prompt: str = Field(default="", max_length=6000)
    action: Literal["create", "regenerate", "edit_prompt", "refine", "reanimate"] = "create"
    selection_mode: Literal["auto", "custom"] = "auto"
    architecture: str | None = None
    model_id: str | None = None
    model_params: dict = Field(default_factory=dict)
    parent_id: str | None = None
    source_manga_id: str | None = None
    reanimate_from_id: str | None = None
    reference_asset_id: str | None = None
    reference_image_url: str | None = None
    style: Literal["shonen", "cozy", "seinen", "classic"] | None = None
    character_ids: list[str] | None = Field(default=None, max_length=100)
    idempotency_key: str = Field(default_factory=uid, min_length=8, max_length=64)


def completed(job, project_id, kind):
    if not job or job.project_id != project_id or job.type != kind or job.status != "completed" or not job.output_url:
        raise HTTPException(422, "Select a completed creation from this story.")
    if expired(job.expires_at):
        raise HTTPException(410, "The source expired. Upload or create it again.")
    return job


@app.get("/api/showcase")
def public_showcase():
    from app.showcase import showcase
    return showcase()


class CloneInput(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=100)


@app.post("/api/showcase/{sample_id}/clone")
def clone_showcase(sample_id: str, data: CloneInput, request: Request):
    upload_funding(request)
    if sample_id not in {"sample-midnight-train", "sample-rooftop"}:
        raise HTTPException(404, "Sample not found.")
    origin = os.getenv("SHOWCASE_PUBLIC_ORIGIN", "").rstrip("/")
    if not origin.startswith("https://") and not MOCK:
        raise HTTPException(503, "Sample cloning is temporarily unavailable.")
    from app.showcase import showcase, SAVED_CONFIG
    sample = showcase()["stories"][0]
    project_id = hashlib.sha256(f"showcase:{request.state.owner}:{data.idempotency_key}".encode()).hexdigest()[:36]
    with Session.begin() as db:
        db.execute(update(AdmissionLock).where(AdmissionLock.id == 1).values(counter=AdmissionLock.counter+1))
        project = db.get(Project, project_id)
        if not project:
            project = Project(id=project_id, owner=request.state.owner, title=sample["project"]["title"])
            db.add(project)
            db.flush()
            source_id = None
            for row in sample["generations"]:
                config = dict(SAVED_CONFIG[row["type"]])
                if row["type"] == "anime":
                    config["image"] = origin+sample["generations"][0]["output_url"]
                job = Generation(project_id=project.id, type=row["type"], origin="showcase", action="create",
                                 user_prompt=row["user_prompt"], status="completed", selection_mode=row["selection_mode"],
                                 architecture=row["architecture"], model_id=row["model_id"],
                                 model_prompt=config["prompt"], submitted_config=config,
                                 model_params_json={k:v for k,v in config.items() if k in {"resolution","aspect_ratio","duration","generate_audio","audio"}},
                                 source_manga_id=source_id, output_url=origin+row["output_url"],
                                 idempotency_key=uid(), credential_id=identifier())
                db.add(job)
                db.flush()
                if row["type"] == "manga":
                    source_id = job.id
            for member in sample["cast"]:
                db.add(Character(project_id=project.id, name=member["name"], description=member["description"]))
        owned_project(db, request.state.owner, project.id)
        return public_project(project)


@app.post("/api/byok/verify")
def verify_byok(request: Request):
    if not REQUIRE_USER_API_KEY:
        raise HTTPException(404, "Not found.")
    require_key()
    from app.credential_limits import admit
    admit(request)
    if MOCK:
        return {"valid": True, "remaining_gems": 5000}
    try:
        with Mage(timeout=3, max_retries=0) as mage:
            balance = mage.account.get()["gems"]["balance"]
        return {"valid": True, "remaining_gems": max(0, balance)}
    except MageAPIError as error:
        status = 402 if error.status in {402, 403} else 401 if error.status == 401 else 503
        message = "API access requires a Gem pack or membership; free web-app Gems do not apply." if status == 402 else "Check your Mage API key." if status == 401 else "Mage is temporarily unavailable. Try again."
        raise HTTPException(status, message) from None
    except Exception:
        raise HTTPException(503, "Mage is temporarily unavailable. Try again.") from None


@app.get("/api/balance")
def demo_balance(request: Request):
    if REQUIRE_USER_API_KEY:
        require_key()
        return verify_byok(request)
    if not SHOW_GEM_BALANCE:
        raise HTTPException(404, "Not found.")
    if MOCK:
        return {"remaining_gems": None}
    try:
        with Mage(timeout=3, max_retries=0) as mage:
            available = mage.account.get()["gems"]["balance"]
        return {"remaining_gems": max(0, available)}
    except MageError as error:
        provider_auth_error(error)
        return {"remaining_gems": None}


def reserve(db, owner=None):
    identity = identifier() if REQUIRE_USER_API_KEY else None
    principal = or_(Project.owner == owner, Generation.credential_id == identity) if identity else Project.owner == owner
    # An uncertain submission must not block unrelated visitor credentials.
    if not MOCK and owner and db.scalar(select(func.count()).select_from(Generation).join(Project).where(
        principal,
        Generation.origin == "generated", Generation.status.in_(["queued", "in_progress"]),
        (Generation.mage_request_id.is_(None) | (Generation.gems_charged <= 0)),
    )):
        raise HTTPException(409, "A previous submission is being recovered. Try again shortly.")
    active_cutoff = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    active = select(func.count()).select_from(Generation).where(
        Generation.origin == "generated", Generation.status.in_(["queued", "in_progress"]),
        or_(Generation.mage_request_id.is_(None), Generation.created_at >= active_cutoff, Generation.updated_at >= active_cutoff))
    if db.scalar(active) >= MAX_CONCURRENT_JOBS_GLOBAL:
        raise HTTPException(429, "Too many creations are running. Try again when one finishes.")
    if owner:
        if db.scalar(active.join(Project, Generation.project_id == Project.id).where(
            Project.owner == owner)) >= MAX_CONCURRENT_JOBS_PER_SESSION:
            raise HTTPException(429, "You have several creations running. Try again when one finishes.")
        recent_cutoff = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()
        recent = select(func.count()).select_from(Generation).join(Project).where(
            Project.owner == owner, Generation.origin == "generated", Generation.created_at >= recent_cutoff)
        if db.scalar(recent) >= MAX_GENERATIONS_PER_SESSION_PER_MINUTE:
            raise HTTPException(429, "Too many creations started recently. Please try again in a minute.")


def character_members(db, data, parent, owner, supports_portraits=True):
    if parent and data.action in {"regenerate", "edit_prompt", "reanimate"}:
        members = [dict(m) for m in (parent.character_snapshot_json or {}).get("members", [])]
        if data.character_ids is not None and data.character_ids != [m["id"] for m in members]:
            raise HTTPException(400, "This action uses the original cast. Refine to use your current cast.")
    else:
        members = []
        for character_id in dict.fromkeys(data.character_ids or []):
            character = owned_character(db, owner, character_id)
            if character.project_id != data.project_id:
                raise HTTPException(404, "Character not found in this story.")
            members.append({"id":character.id, "name":character.name, "description":character.description,
                            "asset_id":character.asset_id})
    for member in members:
        # Older snapshots contain only asset_id and reference positions. New
        # snapshots also record whether the model actually used the portrait.
        portrait_used = member.get("portrait_used", bool(member.get("asset_id")))
        if portrait_used and not supports_portraits:
            if not member["description"].strip():
                raise HTTPException(400, "This model can't use character images. Add a description or choose another model.")
            portrait_used = False
        member["portrait_used"] = portrait_used
        if not portrait_used:
            member.pop("image_url", None)
            member.pop("field", None)
            member.pop("index", None)
            continue
        asset = owned_asset(db, owner, member["asset_id"])
        if not asset.storage_object_key and character_storage() and not expired(asset.expires_at):
            promote_character_asset(asset)
        member["image_url"] = character_image_url(asset, submission=True)
    return members


def cast_suffix(members, base_count):
    if not members:
        return ""
    lines = ["Maintain the following characters' faces, hair, outfits and distinguishing details. Follow their visual descriptions and match labeled portraits where supplied. Include them where the story calls for them."]
    reference_number = base_count
    for member in members:
        name = member["name"].replace("@", "")
        description = member["description"].replace("@", "")
        if member["portrait_used"]:
            reference_number += 1
            lines.append(f"Reference {reference_number}: {name}. {description}")
        else:
            lines.append(f"Character: {name}. {description}")
    return "\n\n" + "\n".join(lines)


def inherited_language(job):
    if not job:
        return None
    pins = LANGUAGE_PIN.findall(without_cast_prompt(job))
    return pins[-1] if pins else story_language(job.user_prompt or "") if job.user_prompt else None


def without_cast_prompt(job):
    suffix = (job.character_snapshot_json or {}).get("prompt_suffix", "")
    return job.model_prompt[:-len(suffix)] if suffix and job.model_prompt.endswith(suffix) else job.model_prompt


def prepare(db, data, kind, owner):
    owned_project(db, owner, data.project_id)
    parent = db.get(Generation, data.parent_id) if data.parent_id else None
    reanimate_from = db.get(Generation, data.reanimate_from_id) if data.reanimate_from_id else None
    if data.action == "reanimate":
        if kind != "anime" or not reanimate_from or reanimate_from.project_id != data.project_id or reanimate_from.type != "anime" or reanimate_from.status != "completed":
            raise HTTPException(422, "Select an anime cut from this story.")
        completed(parent, data.project_id, "manga")
        if reanimate_from.source_manga_id != parent.id:
            raise HTTPException(422, "Choose the original source manga.")
    elif data.action != "create":
        completed(parent, data.project_id, kind)
    elif data.parent_id:
        raise HTTPException(422, "A new creation cannot have a parent.")
    source = None
    if kind == "anime":
        source_id = parent.id if data.action == "reanimate" else parent.source_manga_id if parent else data.source_manga_id
        if parent and data.source_manga_id and data.source_manga_id != source_id:
            raise HTTPException(422, "Choose the original source manga.")
        source = completed(db.get(Generation, source_id) if source_id else None, data.project_id, "manga")
    reference_id = data.reference_asset_id
    if data.reference_image_url:
        asset = db.scalar(select(Asset).where(Asset.owner == owner, Asset.url == data.reference_image_url))
        if not asset or (reference_id and reference_id != asset.id):
            raise HTTPException(422, "Use an uploaded reference.")
        reference_id = asset.id
    if parent and data.action in {"regenerate", "edit_prompt"}:
        reference_id = parent.reference_asset_id
    reference = check_asset(owned_asset(db, owner, reference_id)) if reference_id else None
    instruction = data.user_prompt.strip()
    if parent and data.action == "regenerate":
        if parent.origin == "uploaded":
            raise HTTPException(422, "Refine the uploaded page or create a new manga.")
        if not any(m["architecture"] == parent.architecture and m["model_id"] == parent.model_id for m in catalog.get()):
            raise HTTPException(422, "This model is no longer offered. Choose a model for a new version.")
        import copy
        config = copy.deepcopy(parent.submitted_config)
        config.pop("seed", None)
        snapshot = parent.character_snapshot_json or {}
        members = character_members(db, data, parent, owner)
        for old, fresh in zip(snapshot.get("members", []), members):
            if not fresh["portrait_used"]:
                continue
            field, index = old["field"], old["index"]
            if index is None:
                config[field] = fresh["image_url"]
            else:
                config[field][index] = fresh["image_url"]
            fresh.update(field=field, index=index)
        return parent.user_prompt, parent.architecture, parent.model_id, config, reference_id, source, parent.selection_mode, {"members":members,"prompt_suffix":snapshot.get("prompt_suffix","")}
    if kind == "manga" and not instruction:
        raise HTTPException(422, "Describe your story or change.")
    if parent and data.action == "refine" and not instruction:
        raise HTTPException(422, "Describe what to change.")
    style = data.style
    if parent and data.action == "edit_prompt":
        basis = parent
        while basis.action in {"regenerate", "edit_prompt"} and basis.parent_id:
            basis = db.get(Generation, basis.parent_id)
        original = basis.request_payload
        style = style or original.get("style")
        if basis.action == "refine":
            original_parent = db.get(Generation, basis.parent_id)
            if not original_parent:
                raise HTTPException(422, "Original version unavailable.")
        else:
            original_parent = None
    else:
        original_parent = parent if data.action == "refine" else None
    routing_mode = "custom" if data.action == "reanimate" else data.selection_mode
    model = resolve_model(kind, routing_mode, data.architecture, data.model_id)
    members = character_members(db, data, reanimate_from if reanimate_from else parent, owner, model["supports_reference_images"])
    portrait_members = [member for member in members if member["portrait_used"]]
    language = story_language(instruction, inherited_language(original_parent) or inherited_language(source))
    # Editing an earlier refinement reuses that refinement's original source, not its output.
    if kind == "manga":
        image = original_parent.output_url if original_parent else None
        prompt = manga_prompt(instruction, style, bool(original_parent), bool(original_parent and original_parent.origin == "uploaded"), language)
        video = None
    else:
        image = source.output_url
        video = original_parent.output_url if original_parent else None
        if data.action == "refine" and parent:
            directions = [instruction]
            ancestor = parent
            seen = set()
            while ancestor and ancestor.type == "anime" and ancestor.id not in seen:
                seen.add(ancestor.id)
                if ancestor.action != "regenerate" and ancestor.user_prompt:
                    directions.insert(0, ancestor.user_prompt)
                if ancestor.action == "edit_prompt":
                    basis = ancestor
                    while basis.action in {"regenerate", "edit_prompt"} and basis.parent_id:
                        basis = db.get(Generation, basis.parent_id)
                    ancestor = db.get(Generation, basis.parent_id) if basis.action == "refine" and basis.parent_id else None
                else:
                    ancestor = db.get(Generation, ancestor.parent_id) if ancestor.parent_id else None
            instruction_for_model = "\nAdditional direction: ".join(directions)
        else:
            instruction_for_model = instruction
        prompt = anime_prompt(instruction_for_model, source.origin == "uploaded", language=language)
    architecture, model_id, config = route(kind, routing_mode, data.architecture, data.model_id, data.model_params, prompt, image, video, reference, [m["image_url"] for m in portrait_members])
    if video and any(value == video or value == [video] for key, value in config.items() if key != "prompt"):
        config["prompt"] = anime_prompt(instruction, editing=True, language=language)
    if kind == "anime":
        config["prompt"] = with_audio_cue(config["prompt"], any(config.get(key) is True for key in ("generate_audio", "audio")))
    suffix = ""
    if members:
        primary, additional = model["reference_field"], model["additional_reference_field"]
        positions = ([(primary, None)] if primary in config else []) + [(additional, i) for i in range(len(config.get(additional, [])))]
        base_count = len(positions) - len(portrait_members)
        for member, (field, index) in zip(portrait_members, positions[base_count:]):
            member.update(field=field, index=index)
        suffix = cast_suffix(members, base_count)
        config["prompt"] += suffix
    if members or kind == "anime":
        from jsonschema import Draft202012Validator
        if (architecture == "melon" and len(config["prompt"]) > 5000) or not Draft202012Validator(model["schema"]).is_valid(config):
            raise HTTPException(400, "Shorten your story or character descriptions.")
    return instruction, architecture, model_id, config, reference_id, source, data.selection_mode, {"members":members,"prompt_suffix":suffix}


def apply_status(job, result):
    if job.status in TERMINAL and result.get("status") not in TERMINAL:
        return
    status = job.status if job.status in TERMINAL else result.get("status")
    if status not in {"queued", "in_progress", *TERMINAL} or (job.status in TERMINAL and not (job.funding_source=="trial" and not job.trial_settled)):
        return
    if job.status == "in_progress" and status == "queued":
        return
    job.status = status
    job.updated_at = now()
    job.mage_request_id = result.get("request_id") or job.mage_request_id
    billing = result.get("billing") or {}
    if job.funding_source == "trial" and job.status in TERMINAL and "gems_charged" in billing:
        job.trial_settled = 1
    job.gems_charged = billing.get("gems_charged", job.gems_charged)
    job.gems_refunded = billing.get("gems_refunded", job.gems_refunded)
    if status == "completed":
        expected = "image" if job.type == "manga" else "video"
        item = next((r for r in [result.get("result"), *(result.get("results") or [])] if r and r.get("type") == expected and r.get("url")), None)
        if item:
            job.output_url = item["url"] if MOCK else media_url(item["url"])
            job.expires_at = item.get("expires_at")
        elif not job.output_url:
            job.status = "failed"
            job.error_message = "No usable media was returned. Try creating another version."
    elif status in {"failed", "cancelled"}:
        job.error_message = "This creation could not finish. Try a different instruction."


def submit(job_id):
    with Session() as db:
        job = db.get(Generation, job_id)
        funding_source.set(job.funding_source)
        require_key()
        check_identifier(job.credential_id)
        if job.mage_request_id or job.status in TERMINAL:
            return public_job(job)
        if job.funding_source == "trial" and job.type == "anime":
            raise HTTPException(409, "This old trial video was not confirmed. No new free video will be submitted; its reservation remains protected.")
        if MOCK:
            result = {"request_id": job.id, "status": "queued", "billing": {"gems_charged": 0}}
        else:
            try:
                with Mage(timeout=20, max_retries=1) as mage:
                    result = mage.generate(job.architecture, job.submitted_config, idempotency_key=job.idempotency_key)
            except MageAPIError as error:
                provider_auth_error(error)
                if error.request_id:
                    result = {"request_id": error.request_id, "status": "queued"}
                elif 400 <= error.status < 500 and error.status != 408:
                    result = {"status": "failed", "billing":{"gems_charged":0,"gems_refunded":0}}
                else:
                    return public_job(job)
            except MageError as error:
                provider_auth_error(error)
                return public_job(job)
        if MOCK and job.funding_source=="trial" and result.get("status") in TERMINAL:
            result["billing"]={"gems_charged":0,"gems_refunded":0}
        db.refresh(job, with_for_update=True)
        apply_status(job, result)
        db.commit()
        return public_job(job)


def assign_draft_title(db, project, title):
    if project.title == "Untitled story" and not db.scalar(
        select(Generation.id).where(Generation.project_id == project.id).limit(1)
    ):
        project.title = title.strip()[:80] or "Untitled story"


def create_generation(data, request, kind):
    funding_source.set("trial" if data.funding == "trial" else None)
    require_key()
    owner = request.state.owner
    if data.funding == "trial":
        if kind != "manga":
            raise HTTPException(401, "Connect your Mage key to generate videos.")
        if request_key.get():
            raise HTTPException(400, "Use your connected Mage key for new creations.")
        if data.action != "create" or data.selection_mode != "auto" or data.model_params or data.architecture or data.model_id:
            raise HTTPException(401,"Connect your Mage key for custom settings or additional changes.")
        with Session() as db:
            owned_project(db, owner, data.project_id)
        trial.ensure_claim(request, data.trial_token)
    payload = data.model_dump(mode="json")
    payload.pop("trial_token", None)
    key = hashlib.sha256(f"{owner}:{data.idempotency_key}".encode()).hexdigest()
    prepared = None
    with Session.begin() as preparation_db:
        if not preparation_db.scalar(select(Generation.id).where(Generation.idempotency_key == key)):
            prepared = prepare(preparation_db, data, kind, owner)
    with Session.begin() as db:
        # Lock before lookup so concurrent identical submissions share the same durable row.
        db.execute(update(AdmissionLock).where(AdmissionLock.id == 1).values(counter=AdmissionLock.counter+1))
        existing = db.scalar(select(Generation).where(Generation.idempotency_key == key))
        if existing:
            previous = {**existing.request_payload}
            previous.setdefault("funding", "byok")
            previous.setdefault("character_ids", None)
            previous.setdefault("reanimate_from_id", None)
            if previous != payload or existing.type != kind:
                raise HTTPException(409, "This submission key was already used.")
            job_id = existing.id
        else:
            reservation = trial.reserve(db, request, data, kind) if data.funding == "trial" else 0
            reserve(db, owner)
            instruction, architecture, model_id, config, ref, source, mode, cast = prepared
            owned_project(db, owner, data.project_id)
            if source:
                completed(db.get(Generation, source.id), data.project_id, "manga")
            if data.action in {"create", "refine"}:
                for member in cast["members"]:
                    current = owned_character(db, owner, member["id"])
                    if (current.name, current.description, current.asset_id) != (member["name"], member["description"], member.get("asset_id")):
                        raise HTTPException(409, "Your cast changed. Please try again.")
            if kind == "manga":
                assign_draft_title(db, owned_project(db, owner, data.project_id), instruction)
            job = Generation(funding_source="trial" if data.funding=="trial" else "byok" if REQUIRE_USER_API_KEY else "server", trial_reserve=reservation, credential_id=identifier(), project_id=data.project_id, parent_id=data.parent_id, source_manga_id=source.id if source else None,
                             reference_asset_id=ref, type=kind, action=data.action, selection_mode=mode, user_prompt=instruction,
                             model_prompt=config["prompt"], architecture=architecture, model_id=model_id,
                             model_params_json={k:v for k,v in config.items() if k in {"aspect_ratio","duration","resolution","audio","generate_audio","draft"}},
                             submitted_config=config, request_payload=payload, idempotency_key=key,
                             character_ids_json=[m["id"] for m in cast["members"]], character_snapshot_json=cast)
            db.add(job)
            db.flush()
            job_id = job.id
    return submit(job_id)


@app.post("/api/generations/manga", status_code=202)
def manga(data: GenerationInput, request: Request):
    return create_generation(data, request, "manga")


@app.post("/api/generations/anime", status_code=202)
def anime(data: GenerationInput, request: Request):
    return create_generation(data, request, "anime")


class ReanimateInput(BaseModel):
    prompt: str | None = Field(default=None, max_length=6000)
    generate_audio: bool | None = None
    selection_mode: Literal["auto", "custom"] | None = None
    architecture: str | None = None
    model_id: str | None = None
    duration: str | None = None
    resolution: str | None = None
    aspect_ratio: str | None = None
    draft: bool | None = None
    idempotency_key: str = Field(default_factory=uid, min_length=8, max_length=64)


@app.post("/api/generations/{anime_id}/reanimate", status_code=202)
def reanimate(anime_id: str, data: ReanimateInput, request: Request):
    with Session() as db:
        selected = db.get(Generation, anime_id)
        if not selected or selected.type != "anime" or selected.status != "completed":
            raise HTTPException(422, "Select a completed anime cut.")
        owned_project(db, request.state.owner, selected.project_id)
        source = completed(db.get(Generation, selected.source_manga_id), selected.project_id, "manga")
        mode = data.selection_mode or selected.selection_mode
        architecture = data.architecture or selected.architecture
        model_id = data.model_id or selected.model_id
        if mode == "auto" and (data.architecture or data.model_id):
            raise HTTPException(422, "Choose Custom to change the model.")
        params = {k: v for k, v in (selected.model_params_json or {}).items()
                  if k in {"duration", "resolution", "aspect_ratio", "audio", "generate_audio", "draft"}}
        if (architecture, model_id) != (selected.architecture, selected.model_id):
            params = {}
        for key in ("duration", "resolution", "aspect_ratio"):
            value = getattr(data, key)
            if value is not None:
                params[key] = value
        if data.generate_audio is not None:
            params.pop("audio", None)
            params["generate_audio"] = data.generate_audio
        if data.draft is not None:
            params["draft"] = data.draft
        job = GenerationInput(project_id=selected.project_id, parent_id=source.id,
                              source_manga_id=source.id, reanimate_from_id=selected.id,
                              user_prompt=data.prompt if data.prompt is not None else selected.user_prompt,
                              action="reanimate", selection_mode=mode,
                              architecture=architecture, model_id=model_id,
                              model_params=params, idempotency_key=data.idempotency_key)
    return create_generation(job, request, "anime")


@app.get("/api/generations/active")
def active_generations(request: Request):
    with Session() as db:
        jobs = db.scalars(select(Generation).join(Project).where(
            Project.owner == request.state.owner, Generation.status.in_(["queued", "in_progress"])))
        return {"generations": [public_job(j) for j in jobs]}


@app.post("/api/generations/{job_id}/cancel")
def cancel(job_id: str, request: Request):
    with Session() as db:
        job = owned_job(db, request.state.owner, job_id)
        if job.status in TERMINAL and not (job.funding_source=="trial" and not job.trial_settled):
            return public_job(job)
        funding_source.set(job.funding_source)
        require_key()
        check_identifier(job.credential_id)
        if not job.mage_request_id:
            raise HTTPException(409, "The submission is still being confirmed. Try again shortly.")
        if MOCK:
            result = {"status":"cancelled","request_id":job.mage_request_id}
        else:
            try:
                with Mage(timeout=15, max_retries=1) as mage:
                    result = mage.requests.cancel(job.mage_request_id)
            except MageError as error:
                provider_auth_error(error)
                raise HTTPException(503, "Could not stop the creation. Check its status again.")
        if MOCK and job.funding_source=="trial" and result.get("status") in TERMINAL:
            result["billing"]={"gems_charged":0,"gems_refunded":0}
        db.refresh(job, with_for_update=True)
        apply_status(job, result)
        db.commit()
        return public_job(job)


@app.get("/api/generations/{job_id}")
def generation(job_id: str, request: Request):
    with Session() as db:
        job = owned_job(db, request.state.owner, job_id)
        if job.status in TERMINAL and not (job.funding_source=="trial" and not job.trial_settled):
            return public_job(job)
        funding_source.set(job.funding_source)
        require_key()
        check_identifier(job.credential_id)
        if not job.mage_request_id:
            # Replay the durable submission with its original provider idempotency key.
            db.close()
            return submit(job_id)
        if MOCK:
            elapsed = (datetime.now(timezone.utc)-datetime.fromisoformat(job.created_at)).total_seconds()
            duration = 2 if job.type == "manga" else 5
            status = "completed" if elapsed >= duration else "in_progress"
            result = {"request_id": job.id, "status": status, "result": {
                "type": "image" if job.type == "manga" else "video", "url": f"/api/mock-media/{job.type}"
            }}
        else:
            try:
                with Mage(timeout=10, max_retries=0) as mage:
                    result = mage.requests.get(job.mage_request_id)
            except MageError as error:
                provider_auth_error(error)
                return public_job(job)
        if MOCK and job.funding_source=="trial" and result.get("status") in TERMINAL:
            result["billing"]={"gems_charged":0,"gems_refunded":0}
        db.refresh(job, with_for_update=True)
        apply_status(job, result)
        db.commit()
        return public_job(job)


@app.get("/api/mock-media/{kind}")
def mock_result(kind: Literal["manga", "anime"]):
    if not MOCK:
        raise HTTPException(404)
    return FileResponse(MEDIA / ("mock.png" if kind == "manga" else "mock.mp4"))


@app.get("/api/generations/{job_id}/download")
def download(job_id: str, request: Request, direct: bool = False):
    with Session() as db:
        job = owned_job(db, request.state.owner, job_id)
        completed(job, job.project_id, job.type)
        if MOCK:
            if job.origin == "uploaded":
                asset = owned_asset(db, request.state.owner, job.reference_asset_id)
                extension = "png" if asset.content_type == "image/png" else "jpg"
                return Response(asset.bytes, media_type=asset.content_type,
                                headers={"Content-Disposition": f'attachment; filename="manga-{job.id}.{extension}"'})
            extension = "png" if job.type == "manga" else "mp4"
            return FileResponse(MEDIA / f"mock.{extension}", filename=f"{job.type}-{job.id}.{extension}")
        if direct:
            return {"url": media_url(job.output_url), "filename": f"{job.type}-{job.id}"}
        client = httpx.Client(timeout=30, follow_redirects=False)
        try:
            upstream = client.send(client.build_request("GET", media_url(job.output_url)), stream=True)
            upstream.raise_for_status()
            content_type = upstream.headers.get("content-type", "").split(";")[0]
            extension = {"image/jpeg":"jpg", "image/png":"png", "video/mp4":"mp4"}.get(content_type)
            if not extension:
                raise HTTPException(502, "This media format is unavailable.")
            if "attachment" in upstream.headers.get("content-disposition", "").lower():
                upstream.close()
                client.close()
                return RedirectResponse(media_url(job.output_url), status_code=302)
        except (httpx.HTTPError, HTTPException):
            client.close()
            raise HTTPException(502, "Download unavailable. Try again.")
        storage_url = os.getenv("SUPABASE_URL", "").rstrip("/")
        storage_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        bucket = os.getenv("SUPABASE_DOWNLOAD_BUCKET", "mangaka-downloads")
        if storage_url and storage_key:
            object_path = quote(f"{request.state.owner}/{job.id}.{extension}", safe="/")
            storage = storage_url + "/storage/v1"
            headers = {"Authorization":f"Bearer {storage_key}", "apikey":storage_key}
            sign_url = f"{storage}/object/sign/{quote(bucket)}/{object_path}"
            try:
                with httpx.Client(timeout=60) as storage_client:
                    signed = storage_client.post(sign_url, headers=headers, json={"expiresIn":300})
                    if signed.status_code in {400,404}:
                        size = upstream.headers.get("content-length")
                        if not size or int(size) > MAX_UPLOAD:
                            raise HTTPException(502, "Media size could not be verified.")
                        uploaded = storage_client.post(f"{storage}/object/{quote(bucket)}/{object_path}",
                            headers={**headers,"Content-Type":content_type,"Content-Length":size,"x-upsert":"true"},
                            content=upstream.iter_raw())
                        uploaded.raise_for_status()
                        signed = storage_client.post(sign_url, headers=headers, json={"expiresIn":300})
                    signed.raise_for_status()
                    signed_path = signed.json()["signedURL"]
                    target = storage + signed_path if signed_path.startswith("/object/") else storage_url + signed_path
                    return RedirectResponse(target + ("&" if "?" in target else "?") + "download=" + quote(f"{job.type}-{job.id}.{extension}"), status_code=302)
            except (httpx.HTTPError, KeyError, ValueError):
                raise HTTPException(502, "Download storage is temporarily unavailable.")
            finally:
                upstream.close()
                client.close()
        if os.getenv("VERCEL"):
            upstream.close()
            client.close()
            raise HTTPException(503, "Direct download is unavailable. Please try again later.")
        def stream():
            try:
                yield from upstream.iter_bytes()
            finally:
                upstream.close()
                client.close()
        return StreamingResponse(stream(), media_type=content_type,
                                 headers={"Content-Disposition": f'attachment; filename="{job.type}-{job.id}.{extension}"'})
