import hashlib
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
from tempfile import SpooledTemporaryFile
from typing import Literal
from urllib.parse import urlparse, quote

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from itsdangerous import URLSafeSerializer, BadSignature
from mage_space import Mage, MageAPIError, MageError
from PIL import Image
from pydantic import BaseModel, Field
from sqlalchemy import select, func, update

from app.config import MOCK, AUTO, LIMITS, SECRET
from app.db import Session, Project, Asset, Generation, AdmissionLock, initialize_local, now, uid
from app.catalog import catalog
from app.model_router import route
from app.prompts import manga_prompt, anime_prompt

MEDIA = Path(__file__).parent / "media"
TERMINAL = {"completed", "failed", "cancelled"}
MAX_UPLOAD = 100 * 1024 * 1024
signer = URLSafeSerializer(SECRET, salt="mangaka-session")

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_app):
    initialize_local()
    if not MOCK:
        for kind in ("manga", "anime"):
            missing = unavailable_limits(kind)
            if missing:
                logger.warning("%s generation is disabled. Configure positive values for %s.",
                               kind.capitalize(), ", ".join(missing))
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
    response = await call_next(request)
    if not owner:
        response.set_cookie("mangaka_session", signer.dumps(request.state.owner), httponly=True,
                            secure=bool(os.getenv("VERCEL")), samesite="strict", max_age=60 * 60 * 24 * 365)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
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
            if column.name not in {"request_payload", "submitted_config", "idempotency_key"}}
    data["expired"] = expired(job.expires_at)
    data["submission_pending"] = job.status == "queued" and not job.mage_request_id
    return data


def expired(value):
    return bool(value and datetime.fromisoformat(value.replace("Z", "+00:00")) <= datetime.now(timezone.utc))


def media_url(url):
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
        file.seek(0)
    except (OSError, ValueError, KeyError, Image.DecompressionBombError, SyntaxError):
        raise HTTPException(422, "Choose a valid JPEG or PNG image.")


def check_asset(asset):
    if expired(asset.expires_at):
        raise HTTPException(410, "This upload expired. Upload it again.")
    if MOCK:
        if asset.bytes is None:
            raise HTTPException(409, "Complete your upload first.")
        from io import BytesIO
        validate_image(BytesIO(asset.bytes), asset.content_type)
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
                if size != asset.size:
                    raise HTTPException(422, "The uploaded file size does not match.")
                file.seek(0)
                validate_image(file, asset.content_type)
    except httpx.HTTPError:
        raise HTTPException(503, "Could not verify your upload. Try again.")
    return asset.url


@app.get("/health", include_in_schema=False)
@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/models")
def models():
    return {"models": [
        {**{k:m[k] for k in ("architecture","model_id","name","description","type","supports_image_edit",
                               "supports_image_to_video","supports_video_edit","max_references","default_gems")},
         "durations":m["options"].get("duration", []), "resolutions":m["options"].get("resolution", []),
         "aspect_ratios":m["options"].get("aspect_ratio", []),
         "defaults":{k:v for k,v in m["defaults"].items() if k in {"duration","resolution","aspect_ratio"}}}
        for m in catalog.get()], "auto": AUTO}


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
        return {"projects": [public_project(p) for p in db.scalars(select(Project).where(Project.owner == request.state.owner).order_by(Project.created_at.desc()))]}


@app.get("/api/projects/{project_id}")
def project_detail(project_id: str, request: Request):
    with Session() as db:
        project = owned_project(db, request.state.owner, project_id)
        jobs = db.scalars(select(Generation).where(Generation.project_id == project_id).order_by(Generation.created_at, Generation.id))
        return {"project": public_project(project), "generations": [public_job(j) for j in jobs]}


class UploadInput(BaseModel):
    content_type: Literal["image/jpeg", "image/png"]
    size: int = Field(gt=0, le=MAX_UPLOAD)


@app.post("/api/uploads/sign")
def sign_upload(data: UploadInput, request: Request):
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
        except MageError:
            raise HTTPException(503, "Uploads are temporarily unavailable.")
        media_url(ticket["url"])
        if data.size > ticket["max_bytes"]:
            raise HTTPException(413, "The image is too large.")
    with Session.begin() as db:
        db.add(Asset(id=asset_id, owner=request.state.owner, content_type=data.content_type,
                     size=data.size, url=ticket["url"], expires_at=ticket["url_expires_at"]))
    return {**ticket, "asset_id": asset_id}


@app.put("/api/uploads/{asset_id}")
async def mock_put(asset_id: str, request: Request):
    if not MOCK:
        raise HTTPException(404)
    with Session.begin() as db:
        asset = owned_asset(db, request.state.owner, asset_id)
        if asset.bytes is not None:
            raise HTTPException(409, "Upload already completed.")
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > asset.size:
                raise HTTPException(413, "Image too large.")
        if len(body) != asset.size:
            raise HTTPException(422, "Image size does not match.")
        from io import BytesIO
        validate_image(BytesIO(body), asset.content_type)
        asset.bytes = bytes(body)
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
    with Session() as db:
        asset = owned_asset(db, request.state.owner, asset_id)
        check_asset(asset)
        return asset_metadata(asset)


@app.get("/api/assets/{asset_id}")
def asset_details(asset_id: str, request: Request):
    return complete_upload(asset_id, request)


class UploadedManga(BaseModel):
    project_id: str
    asset_id: str
    idempotency_key: str = Field(default_factory=uid, min_length=8, max_length=64)


@app.post("/api/generations/upload-manga", status_code=201)
def upload_manga(data: UploadedManga, request: Request):
    with Session.begin() as db:
        owned_project(db, request.state.owner, data.project_id)
        key = hashlib.sha256(f"{request.state.owner}:{data.idempotency_key}".encode()).hexdigest()
        db.execute(update(AdmissionLock).where(AdmissionLock.id == 1).values(counter=AdmissionLock.counter+1))
        existing = db.scalar(select(Generation).where(Generation.idempotency_key == key))
        if existing:
            if existing.origin != "uploaded" or existing.project_id != data.project_id or existing.reference_asset_id != data.asset_id:
                raise HTTPException(409, "This submission key was already used.")
            return public_job(existing)
        asset = owned_asset(db, request.state.owner, data.asset_id)
        url = check_asset(asset)
        job = Generation(project_id=data.project_id, type="manga", origin="uploaded",
                         action="create", selection_mode="auto", reference_asset_id=asset.id,
                         status="completed", output_url=url, expires_at=asset.expires_at, idempotency_key=key)
        db.add(job)
        db.flush()
        return public_job(job)


class GenerationInput(BaseModel):
    project_id: str
    user_prompt: str = Field(default="", max_length=6000)
    action: Literal["create", "regenerate", "edit_prompt", "refine"] = "create"
    selection_mode: Literal["auto", "custom"] = "auto"
    architecture: str | None = None
    model_id: str | None = None
    model_params: dict = Field(default_factory=dict)
    parent_id: str | None = None
    source_manga_id: str | None = None
    reference_asset_id: str | None = None
    reference_image_url: str | None = None
    style: Literal["shonen", "cozy", "seinen", "classic"] | None = None
    idempotency_key: str = Field(default_factory=uid, min_length=8, max_length=64)


def completed(job, project_id, kind):
    if not job or job.project_id != project_id or job.type != kind or job.status != "completed" or not job.output_url:
        raise HTTPException(422, "Select a completed creation from this story.")
    if expired(job.expires_at):
        raise HTTPException(410, "The source expired. Upload or create it again.")
    return job


def quota_start():
    if os.getenv("DEMO_LIMIT_WINDOW", "daily") == "review":
        return os.getenv("DEMO_REVIEW_START", "1970-01-01")
    return datetime.now(timezone.utc).date().isoformat()


def unavailable_limits(kind):
    label = "IMAGE" if kind == "manga" else "VIDEO"
    keys = (f"SESSION_DAILY_{label}_LIMIT", f"GLOBAL_DAILY_{label}_LIMIT",
            "GLOBAL_DAILY_GEM_THRESHOLD")
    return [key for key in keys if LIMITS[key] <= 0]


def reserve(db, owner, kind):
    if MOCK:
        return
    if unavailable_limits(kind):
        raise HTTPException(503, detail={
            "code": "creation_limits_unconfigured",
            "message": f"{kind.capitalize()} creation is currently unavailable. The demo's spending limits have not been configured.",
        })
    today = quota_start()
    base = select(Generation).where(Generation.origin == "generated", Generation.created_at >= today)
    # Unknown submissions conservatively block new spending until recovered.
    if db.scalar(select(func.count()).select_from(select(Generation).where(Generation.origin == "generated", Generation.mage_request_id.is_(None), Generation.status == "queued").subquery())):
        raise HTTPException(409, "A previous submission is being recovered. Try again shortly.")
    label = "IMAGE" if kind == "manga" else "VIDEO"
    scoped = base.where(Generation.type == kind)
    personal = scoped.join(Project).where(Project.owner == owner)
    for query, limit in ((scoped, LIMITS[f"GLOBAL_DAILY_{label}_LIMIT"]), (personal, LIMITS[f"SESSION_DAILY_{label}_LIMIT"])):
        if db.scalar(select(func.count()).select_from(query.subquery())) >= limit:
            raise HTTPException(429, "The creation allowance has been reached for this period.")
    spend = db.scalar(select(func.coalesce(func.sum(Generation.gems_charged), 0)).where(Generation.created_at >= today))
    if spend >= LIMITS["GLOBAL_DAILY_GEM_THRESHOLD"]:
        raise HTTPException(429, "The creation budget has been reached for this period.")


def prepare(db, data, kind, owner):
    owned_project(db, owner, data.project_id)
    parent = db.get(Generation, data.parent_id) if data.parent_id else None
    if data.action != "create":
        completed(parent, data.project_id, kind)
    elif data.parent_id:
        raise HTTPException(422, "A new creation cannot have a parent.")
    source = None
    if kind == "anime":
        source_id = parent.source_manga_id if parent else data.source_manga_id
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
        config = dict(parent.submitted_config)
        config.pop("seed", None)
        return parent.user_prompt, parent.architecture, parent.model_id, config, reference_id, source, parent.selection_mode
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
    # Editing an earlier refinement reuses that refinement's original source, not its output.
    if kind == "manga":
        image = original_parent.output_url if original_parent else None
        prompt = manga_prompt(instruction, style, bool(original_parent), bool(original_parent and original_parent.origin == "uploaded"))
        video = None
    else:
        image = source.output_url
        video = original_parent.output_url if original_parent else None
        if data.action == "refine" and parent:
            instruction_for_model = parent.model_prompt + "\nAdditional direction: " + instruction
        else:
            instruction_for_model = instruction
        prompt = anime_prompt(instruction_for_model, source.origin == "uploaded")
    architecture, model_id, config = route(kind, data.selection_mode, data.architecture, data.model_id, data.model_params, prompt, image, video, reference)
    if video and any(value == video or value == [video] for key, value in config.items() if key != "prompt"):
        config["prompt"] = anime_prompt(instruction, editing=True)
    return instruction, architecture, model_id, config, reference_id, source, data.selection_mode


def apply_status(job, result):
    status = result.get("status")
    if status not in {"queued", "in_progress", *TERMINAL} or job.status in TERMINAL:
        return
    if job.status == "in_progress" and status == "queued":
        return
    job.status = status
    job.updated_at = now()
    job.mage_request_id = result.get("request_id") or job.mage_request_id
    billing = result.get("billing") or {}
    job.gems_charged = billing.get("gems_charged", job.gems_charged)
    job.gems_refunded = billing.get("gems_refunded", job.gems_refunded)
    if status == "completed":
        expected = "image" if job.type == "manga" else "video"
        item = next((r for r in [result.get("result"), *(result.get("results") or [])] if r and r.get("type") == expected and r.get("url")), None)
        if item:
            job.output_url = item["url"] if MOCK else media_url(item["url"])
            job.expires_at = item.get("expires_at")
        else:
            job.status = "failed"
            job.error_message = "No usable media was returned. Try creating another version."
    elif status in {"failed", "cancelled"}:
        job.error_message = "This creation could not finish. Try a different instruction."


def submit(job_id):
    with Session() as db:
        job = db.get(Generation, job_id)
        if job.mage_request_id or job.status in TERMINAL:
            return public_job(job)
        if MOCK:
            result = {"request_id": job.id, "status": "queued", "billing": {"gems_charged": 0}}
        else:
            try:
                with Mage(timeout=20, max_retries=1) as mage:
                    result = mage.generate(job.architecture, job.submitted_config, idempotency_key=job.idempotency_key)
            except MageAPIError as error:
                if error.request_id:
                    result = {"request_id": error.request_id, "status": "queued"}
                elif 400 <= error.status < 500 and error.status != 408:
                    result = {"status": "failed"}
                else:
                    return public_job(job)
            except MageError:
                return public_job(job)
        db.refresh(job, with_for_update=True)
        apply_status(job, result)
        db.commit()
        return public_job(job)


def create_generation(data, request, kind):
    owner = request.state.owner
    payload = data.model_dump(mode="json")
    key = hashlib.sha256(f"{owner}:{data.idempotency_key}".encode()).hexdigest()
    with Session.begin() as db:
        # Lock before lookup so concurrent identical submissions share the same durable row.
        db.execute(update(AdmissionLock).where(AdmissionLock.id == 1).values(counter=AdmissionLock.counter+1))
        existing = db.scalar(select(Generation).where(Generation.idempotency_key == key))
        if existing:
            if existing.request_payload != payload or existing.type != kind:
                raise HTTPException(409, "This submission key was already used.")
            job_id = existing.id
        else:
            reserve(db, owner, kind)
            instruction, architecture, model_id, config, ref, source, mode = prepare(db, data, kind, owner)
            job = Generation(project_id=data.project_id, parent_id=data.parent_id, source_manga_id=source.id if source else None,
                             reference_asset_id=ref, type=kind, action=data.action, selection_mode=mode, user_prompt=instruction,
                             model_prompt=config["prompt"], architecture=architecture, model_id=model_id,
                             model_params_json={k:v for k,v in config.items() if k in {"aspect_ratio","duration","resolution","audio","generate_audio"}},
                             submitted_config=config, request_payload=payload, idempotency_key=key)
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
        if job.status in TERMINAL:
            return public_job(job)
        if not job.mage_request_id:
            raise HTTPException(409, "The submission is still being confirmed. Try again shortly.")
        if MOCK:
            result = {"status":"cancelled","request_id":job.mage_request_id}
        else:
            try:
                with Mage(timeout=15, max_retries=1) as mage:
                    result = mage.requests.cancel(job.mage_request_id)
            except MageError:
                raise HTTPException(503, "Could not stop the creation. Check its status again.")
        db.refresh(job, with_for_update=True)
        apply_status(job, result)
        db.commit()
        return public_job(job)


@app.get("/api/generations/{job_id}")
def generation(job_id: str, request: Request):
    with Session() as db:
        job = owned_job(db, request.state.owner, job_id)
        if job.status in TERMINAL:
            return public_job(job)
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
            except MageError:
                return public_job(job)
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
