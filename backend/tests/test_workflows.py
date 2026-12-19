import os
from pathlib import Path
import sys
from uuid import uuid4
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

test_db = Path(__file__).parents[2] / ("test-" + uuid4().hex + ".sqlite3")
os.environ["DATABASE_URL"] = "sqlite:///" + test_db.as_posix()
os.environ["MANGAKA_TEST_MODE"] = "true"
os.environ["AUTO_VIDEO_DURATION"] = "8"
sys.path.insert(0, str(Path(__file__).parents[1]))

from main import app
from app.db import Session, Generation, engine


@pytest.fixture(scope="session", autouse=True)
def cleanup_db():
    yield
    engine.dispose()
    test_db.unlink(missing_ok=True)


@pytest.fixture
def client():
    with TestClient(app) as client:
        yield client


def new_project(client):
    response = client.post("/api/projects", json={"title":"Rainy cat"})
    assert response.status_code == 201
    return response.json()["id"]


def finish(client, job):
    with Session.begin() as db:
        db.get(Generation, job["id"]).created_at = (datetime.now(timezone.utc)-timedelta(seconds=12)).isoformat()
    result = client.get("/api/generations/"+job["id"]).json()
    assert result["status"] == "completed", result
    return result


def create_manga(client, project):
    response = client.post("/api/generations/manga", json={"project_id":project,"user_prompt":"A cat in rain"})
    assert response.status_code == 202, response.text
    return finish(client, response.json())


def test_auto_branching_and_retry(client):
    project = new_project(client)
    data = {"project_id":project,"user_prompt":"Rain","idempotency_key":"same-request-123"}
    first = client.post("/api/generations/manga", json=data).json()
    assert first["model_id"] == "nano-banana-v3"
    assert client.post("/api/generations/manga", json=data).json()["id"] == first["id"]
    assert client.post("/api/generations/manga", json={**data,"user_prompt":"Another story"}).status_code == 409
    manga = finish(client,first)
    response = client.post("/api/generations/anime",json={"project_id":project,"source_manga_id":manga["id"]})
    assert response.status_code == 202, response.text
    anime = finish(client,response.json())
    assert anime["model_id"] == "lemon-2"
    assert anime["model_params_json"]["duration"] == "8"
    refine = client.post("/api/generations/anime",json={"project_id":project,"parent_id":anime["id"],"action":"refine","user_prompt":"Slower","selection_mode":"custom","architecture":"cherry","model_id":"cherry-2-pro"})
    assert refine.status_code == 202, refine.text
    edited = finish(client,refine.json())
    assert edited["source_manga_id"] == manga["id"]
    with Session() as db:
        assert db.get(Generation,edited["id"]).submitted_config["videos"] == [anime["output_url"]]
    assert client.get("/api/generations/"+anime["id"]+"/download").headers["content-type"] == "video/mp4"
    assert len(client.get("/api/projects/"+project).json()["generations"]) == 3


def test_upload_reference_and_isolation(client):
    project = new_project(client)
    content = (Path(__file__).parents[1]/"media/mock.png").read_bytes()
    ticket = client.post("/api/uploads/sign",json={"content_type":"image/png","size":len(content)}).json()
    assert client.put(ticket["upload_url"],content=content,headers=ticket["headers"]).status_code == 204
    response = client.post("/api/generations/upload-manga",json={"project_id":project,"asset_id":ticket["asset_id"]})
    assert response.status_code == 201, response.text
    manga = response.json()
    assert manga["origin"] == "uploaded"
    assert client.get("/api/generations/"+manga["id"]+"/download").content == content
    invalid = client.post("/api/generations/manga",json={"project_id":project,"action":"refine","parent_id":manga["id"],"user_prompt":"Rain","selection_mode":"custom","architecture":"anima","model_id":"anima-v1"})
    assert invalid.status_code == 422
    with TestClient(app) as stranger:
        assert stranger.get("/api/projects/"+project).status_code == 404
        assert stranger.get("/api/generations/"+manga["id"]).status_code == 404
    models = client.get("/api/models").json()["models"]
    assert any(m["model_id"] == "anima-v1" and not m["supports_image_edit"] for m in models)


def test_upload_sign_rejects_oversized_image(client):
    response = client.post("/api/uploads/sign", json={"content_type": "image/png", "size": 100 * 1024 * 1024 + 1})
    assert response.status_code == 413
    assert "100 MB" in response.json()["detail"]


def test_manga_edit_regenerate(client):
    project = new_project(client)
    root = create_manga(client,project)
    refined = client.post("/api/generations/manga",json={"project_id":project,"action":"refine","parent_id":root["id"],"user_prompt":"Add rain"})
    assert refined.status_code == 202, refined.text
    refined = finish(client, refined.json())
    edit = client.post("/api/generations/manga",json={"project_id":project,"action":"edit_prompt","parent_id":refined["id"],"user_prompt":"Add snow"})
    assert edit.status_code == 202, edit.text
    regenerate = client.post("/api/generations/manga",json={"project_id":project,"action":"regenerate","parent_id":refined["id"]})
    assert regenerate.status_code == 202, regenerate.text
    with Session() as db:
        assert db.get(Generation,edit.json()["id"]).submitted_config["image"] == root["output_url"]
        assert db.get(Generation,regenerate.json()["id"]).submitted_config == db.get(Generation,refined["id"]).submitted_config


def test_live_guard_and_provider_status(client, monkeypatch):
    import main
    from app.db import Generation
    project = new_project(client)
    monkeypatch.setattr(main, "MOCK", False)
    monkeypatch.setattr(main, "REVIEW_GEM_BUDGET", 0)
    response = client.post("/api/generations/manga", json={"project_id":project,"user_prompt":"No credit"})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "creation_limits_unconfigured"
    monkeypatch.setattr(main, "MOCK", True)
    job = client.post("/api/generations/manga", json={"project_id":project,"user_prompt":"Cat"}).json()
    with Session.begin() as db:
        row = db.get(Generation, job["id"])
        main.apply_status(row, {"status":"in_progress","billing":{"gems_charged":50}})
        main.apply_status(row, {"status":"queued"})
        assert row.status == "in_progress"
        main.apply_status(row, {"status":"failed","billing":{"gems_refunded":50}})
        assert row.status == "failed" and row.gems_charged == 50 and row.gems_refunded == 50
        main.apply_status(row, {"status":"completed"})
        assert row.status == "failed"

def test_phase_three_upload_recovery_cancel_and_catalog(client):
    project = new_project(client)
    content = (Path(__file__).parents[1]/"media/mock.png").read_bytes()
    ticket = client.post("/api/uploads/sign",json={"content_type":"image/png","size":len(content)}).json()
    asset_id = ticket["asset_id"]
    assert client.get("/api/assets/"+asset_id).status_code == 409
    assert client.put(ticket["upload_url"],content=content,headers=ticket["headers"]).status_code == 204
    assert client.post("/api/uploads/"+asset_id+"/complete").json()["asset_id"] == asset_id
    assert client.get("/api/assets/"+asset_id).json()["url"] == ticket["url"]
    body = {"project_id":project,"asset_id":asset_id,"idempotency_key":"upload-stable-123"}
    node = client.post("/api/generations/upload-manga",json=body).json()
    assert client.post("/api/generations/upload-manga",json=body).json()["id"] == node["id"]
    video = client.post("/api/generations/anime",json={"project_id":project,"source_manga_id":node["id"]}).json()
    assert video["id"] in [j["id"] for j in client.get("/api/generations/active").json()["generations"]]
    cancelled = client.post("/api/generations/"+video["id"]+"/cancel").json()
    assert cancelled["status"] == "cancelled"
    assert client.get("/api/generations/"+video["id"]).json()["status"] == "cancelled"
    assert video["id"] not in [j["id"] for j in client.get("/api/generations/active").json()["generations"]]
    model = client.get("/api/models").json()["models"][0]
    assert "schema" not in model and "durations" in model and "resolutions" in model
    assert client.get("/api/health").json()["status"] == "ok"


def test_shared_review_budget(client, monkeypatch):
    import main
    from fastapi import HTTPException
    assert client.get("/health").json() == client.get("/api/health").json() == {"status": "ok"}
    project = new_project(client)
    image_payload = {"project_id":project, "user_prompt":"A cat", "idempotency_key":"review-existing-image"}
    manga = finish(client, client.post("/api/generations/manga", json=image_payload).json())
    anime = finish(client, client.post("/api/generations/anime", json={
        "project_id":project, "source_manga_id":manga["id"]
    }).json())
    start = datetime.now(timezone.utc).isoformat()
    monkeypatch.setattr(main, "REVIEW_BUDGET_START", start)
    monkeypatch.setattr(main, "REVIEW_GEM_BUDGET", 50000)
    with Session.begin() as db:
        image_row = db.get(Generation, manga["id"])
        video_row = db.get(Generation, anime["id"])
        image_row.created_at = video_row.created_at = start
        image_row.gems_charged = 49000
        video_row.gems_charged = 999
    monkeypatch.setattr(main, "MOCK", False)
    with Session.begin() as db:
        main.reserve(db)
        db.get(Generation, anime["id"]).gems_charged = 1000
    exhausted = client.post("/api/generations/manga", json={
        "project_id":project, "user_prompt":"Another cat"
    })
    assert exhausted.status_code == 429
    assert "shared creation budget" in exhausted.json()["detail"]
    assert client.post("/api/generations/manga", json=image_payload).json()["id"] == manga["id"]
    with TestClient(app) as stranger:
        other = new_project(stranger)
        assert stranger.post("/api/generations/manga", json={"project_id":other,"user_prompt":"Rain"}).status_code == 429
    assert client.post("/api/generations/anime", json={"project_id":project,"source_manga_id":manga["id"]}).status_code == 429
    assert client.get("/api/projects/" + project).status_code == 200
    with Session.begin() as db:
        db.get(Generation, anime["id"]).gems_refunded = 1
        db.flush()
        main.reserve(db)
        row = db.get(Generation, anime["id"])
        row.status, row.gems_charged, row.gems_refunded = "in_progress", 0, 0
        db.flush()
        with pytest.raises(HTTPException) as pending:
            main.reserve(db)
        assert pending.value.status_code == 409
        row.status = "completed"

def test_story_cast_lineage_and_compatibility(client):
    project = new_project(client)
    root = create_manga(client, project)
    assert root["character_ids_json"] == []
    response = client.post(f"/api/projects/{project}/characters", json={
        "name":"Akira","description":"Scar on left eye","source_generation_id":root["id"]})
    assert response.status_code == 201, response.text
    char = response.json()
    raw = (Path(__file__).parents[1]/"media/mock.png").read_bytes()
    ticket = client.post("/api/uploads/sign",json={"content_type":"image/png","size":len(raw)}).json()
    assert client.put(ticket["upload_url"],content=raw,headers=ticket["headers"]).status_code == 204
    second = client.post(f"/api/projects/{project}/characters",json={"name":"Hana","asset_id":ticket["asset_id"]})
    assert second.status_code == 201, second.text
    hana = second.json()
    ids = [char["id"],hana["id"]]
    assert len(client.get(f"/api/projects/{project}/characters").json()["characters"]) == 2
    payload = {"project_id":project,"user_prompt":"Walk together","character_ids":ids,
               "idempotency_key":"cast-test-key-1"}
    first = client.post("/api/generations/manga",json=payload)
    assert first.status_code == 202, first.text
    generated = finish(client, first.json())
    assert generated["character_ids_json"] == ids
    assert generated["characters_used"][0]["name"] == "Akira"
    assert client.post("/api/generations/manga",json=payload).json()["id"] == generated["id"]
    with Session() as db:
        config = db.get(Generation,generated["id"]).submitted_config
        assert config["image"] == char["image_url"]
        assert config["additional_images"] == [hana["image_url"]]
        assert "Akira" in config["prompt"]
    assert client.patch("/api/characters/"+char["id"],json={"name":"Ren"}).status_code == 200
    assert client.delete("/api/characters/"+hana["id"]).status_code == 204
    assert len(client.get(f"/api/projects/{project}/characters").json()["characters"]) == 1
    retry = client.post("/api/generations/manga",json={"project_id":project,"action":"regenerate","parent_id":generated["id"]})
    assert retry.status_code == 202,retry.text
    assert retry.json()["characters_used"][0]["name"] == "Akira"
    assert retry.json()["character_ids_json"] == ids
    edited = client.post("/api/generations/manga",json={"project_id":project,"action":"edit_prompt","parent_id":generated["id"],"user_prompt":"Walk at night"})
    assert edited.status_code == 202,edited.text
    assert edited.json()["characters_used"][0]["name"] == "Akira"
    animated = client.post("/api/generations/anime",json={"project_id":project,"source_manga_id":generated["id"],"character_ids":[char["id"]]})
    assert animated.status_code == 202,animated.text
    with Session() as db:
        config = db.get(Generation,animated.json()["id"]).submitted_config
        assert config["image"] == generated["output_url"]
        assert config["additional_images"] == [char["image_url"]]
        assert "Ren" in config["prompt"]
        assert "first_image" not in config and "last_image" not in config
    text_fallback=client.post("/api/generations/manga",json={"project_id":project,"user_prompt":"A cat","character_ids":[char["id"]],"selection_mode":"custom","architecture":"anima","model_id":"anima-v1"})
    assert text_fallback.status_code == 202,text_fallback.text
    assert text_fallback.json()["characters_used"][0]["portrait_used"] is False
    with Session() as db:
        config = db.get(Generation,text_fallback.json()["id"]).submitted_config
        assert "image" not in config and "additional_images" not in config
        assert "Scar on left eye" in config["prompt"]
    other=new_project(client)
    assert client.post("/api/generations/manga",json={"project_id":other,"user_prompt":"Cat","character_ids":[char["id"]]}).status_code == 404
    with TestClient(app) as stranger:
        assert stranger.get(f"/api/projects/{project}/characters").status_code == 404
        assert stranger.delete("/api/characters/"+char["id"]).status_code == 404


def test_cast_reference_limits():
    from app.model_router import route
    from fastapi import HTTPException
    portraits = [f"https://example.com/{i}.png" for i in range(10)]
    _,_,config = route("manga","custom","mango","mango-v4",{},"Story",character_images=portraits)
    assert len(config["additional_images"]) == 9
    with pytest.raises(HTTPException) as error:
        route("manga","custom","mango","mango-v4",{},"Story",image="page",reference="one-off",character_images=portraits[:9])
    assert error.value.status_code == 400
    _,_,config = route("anime","custom","melon","melon-pro",{},"Story",image="page",character_images=portraits[:6])
    assert len(config["additional_images"]) == 6
    with pytest.raises(HTTPException) as error:
        route("anime","custom","melon","melon-pro",{},"Story",image="page",character_images=portraits[:7])
    assert error.value.status_code == 400

def test_expired_cast_and_replacement(client):
    from app.db import Asset
    project = new_project(client)
    root = create_manga(client,project)
    character = client.post(f"/api/projects/{project}/characters",json={
        "name":"Akira","description":"Dark cloak","source_generation_id":root["id"]}).json()
    with Session.begin() as db:
        db.get(Asset,character["asset_id"]).expires_at = (datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
    listed = client.get(f"/api/projects/{project}/characters").json()["characters"]
    assert listed[0]["storage_status"] == "expired"
    blocked = client.post("/api/generations/manga",json={"project_id":project,"user_prompt":"Walk","character_ids":[character["id"]]})
    assert blocked.status_code == 410
    raw = (Path(__file__).parents[1]/"media/mock.png").read_bytes()
    ticket = client.post("/api/uploads/sign",json={"content_type":"image/png","size":len(raw)}).json()
    assert client.put(ticket["upload_url"],content=raw,headers=ticket["headers"]).status_code == 204
    replacement = client.patch("/api/characters/"+character["id"],json={"asset_id":ticket["asset_id"]})
    assert replacement.status_code == 200,replacement.text
    assert replacement.json()["id"] == character["id"]
    assert replacement.json()["asset_id"] != character["asset_id"]
    assert replacement.json()["image_url"]

def test_native_audio_and_historical_settings(client):
    from app.prompts import AUDIO_CUE
    project = new_project(client)
    manga = create_manga(client, project)
    character = client.post(f"/api/projects/{project}/characters",json={
        "name":"Akira","description":"The cat near the window","source_generation_id":manga["id"]}).json()
    models = client.get("/api/models").json()["models"]
    melon = next(m for m in models if m["model_id"] == "melon-pro")
    assert melon["supports_audio_toggle"] is True and melon["audio_default"] is False
    assert not next(m for m in models if m["model_id"] == "anima-v1")["supports_audio_toggle"]
    base = {"project_id":project,"source_manga_id":manga["id"],"character_ids":[character["id"]]}
    response = client.post("/api/generations/anime",json=base)
    assert response.status_code == 202,response.text
    video = finish(client,response.json())
    with Session() as db:
        config = db.get(Generation,video["id"]).submitted_config
        assert config["audio"] is True
        assert config["prompt"].count(AUDIO_CUE) == 1
        assert config["image"] == manga["output_url"] and len(config["additional_images"]) == 1
    assert video["model_params_json"]["audio"] is True
    refine = {"project_id":project,"action":"refine","parent_id":video["id"],"user_prompt":"Slower motion",
              "selection_mode":"custom","architecture":"melon","model_id":"melon-pro",
              "model_params":{"generate_audio":False},"character_ids":[character["id"]]}
    silent = client.post("/api/generations/anime",json=refine)
    assert silent.status_code == 202,silent.text
    silent = finish(client,silent.json())
    with Session() as db:
        config = db.get(Generation,silent["id"]).submitted_config
        assert config["generate_audio"] is False and AUDIO_CUE not in config["prompt"]
    regen = client.post("/api/generations/anime",json={"project_id":project,"action":"regenerate","parent_id":silent["id"]})
    assert regen.status_code == 202,regen.text
    assert regen.json()["model_params_json"]["generate_audio"] is False
    with Session.begin() as db:
        legacy = db.get(Generation,video["id"])
        config = dict(legacy.submitted_config)
        config.pop("audio")
        config["prompt"] = config["prompt"].replace(AUDIO_CUE,"")
        legacy.submitted_config = config
    old = client.post("/api/generations/anime",json={"project_id":project,"action":"regenerate","parent_id":video["id"]})
    assert old.status_code == 202,old.text
    assert not {"generate_audio", "audio"}.intersection(old.json()["model_params_json"])
    invalid = client.post("/api/generations/anime",json={**base,"selection_mode":"custom","architecture":"melon",
        "model_id":"melon-pro","model_params":{"generate_audio":"true"}})
    assert invalid.status_code == 422
    unsupported = client.post("/api/generations/anime",json={**base,"selection_mode":"custom","architecture":"cherry",
        "model_id":"cherry-2-pro","model_params":{"generate_audio":True}})
    assert unsupported.status_code == 422


def test_catalog_audio_alias_and_variant_restriction(monkeypatch):
    from app.catalog import fixture, normalize
    from app.model_router import route
    from app import model_router
    architecture = fixture("other-video","Other video","video",["optional","fixed"])
    architecture["input_schema"]["properties"]["audio"] = {"type":"boolean","default":True}
    architecture["options_by_model"] = {"fixed":{"audio":["true"]}}
    models = normalize({"architectures":[architecture]})
    assert models[0]["audio_field"] == "audio" and models[0]["audio_default"] is True
    assert not models[1]["supports_audio_toggle"]
    monkeypatch.setattr(model_router.catalog,"get",lambda:models)
    _,_,config=route("anime","custom","other-video","optional",{"generate_audio":False},"Scene",image="page")
    assert config["audio"] is False and "generate_audio" not in config

def test_live_upload_fallback_reuses_asset_and_original_bytes(client, monkeypatch):
    import main
    from app.db import Asset
    from fastapi import HTTPException
    raw=(Path(__file__).parents[1]/"media/mock.png").read_bytes()
    ticket=client.post("/api/uploads/sign",json={"content_type":"image/png","size":len(raw)}).json()
    asset_id=ticket["asset_id"]
    assert ticket["fallback_url"] == "/api/uploads/"+asset_id
    assert ticket["fallback_max_bytes"] >= len(raw)
    calls=[]
    new_url="https://cdn3.mage.space/temp/30d/uploads/test.png"
    class FakeMage:
        def __init__(self,**kwargs): self.uploads=self
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def upload(self,body,*,content_type):
            calls.append((body,content_type))
            return {"url":new_url,"url_expires_at":(datetime.now(timezone.utc)+timedelta(days=30)).isoformat()}
    def verify(asset):
        if asset.url != new_url:
            raise HTTPException(409,"Complete your upload first.")
        return asset.url
    monkeypatch.setattr(main,"MOCK",False)
    monkeypatch.setattr(main,"Mage",FakeMage)
    monkeypatch.setattr(main,"check_asset",verify)
    with TestClient(app) as stranger:
        assert stranger.put(ticket["fallback_url"],content=raw,headers=ticket["headers"]).status_code == 404
    assert client.put(ticket["fallback_url"],content=raw[:-1],headers=ticket["headers"]).status_code == 422
    assert client.put(ticket["fallback_url"],content=raw,headers=ticket["headers"]).status_code == 204
    assert client.put(ticket["fallback_url"],content=raw,headers=ticket["headers"]).status_code == 204
    assert calls == [(raw,"image/png")]
    asset=client.post("/api/uploads/"+asset_id+"/complete").json()
    assert asset["asset_id"] == asset_id and asset["url"] == new_url
    project=new_project(client)
    registered=client.post("/api/generations/upload-manga",json={"project_id":project,"asset_id":asset_id})
    assert registered.status_code == 201,registered.text
    assert registered.json()["status"] == "completed" and registered.json()["gems_charged"] == 0
    with Session() as db:
        assert db.get(Asset,asset_id).url == new_url
    monkeypatch.setenv("VERCEL","1")
    assert main.fallback_upload_limit() == 4*1024*1024


def test_large_upload_storage_fallback(client, monkeypatch):
    import main
    from app.db import Asset
    from fastapi import HTTPException
    import httpx

    raw = (Path(__file__).parents[1] / "media/mock.png").read_bytes()
    ticket = client.post("/api/uploads/sign", json={"content_type": "image/png", "size": len(raw)}).json()
    asset_id = ticket["asset_id"]
    origin = "https://storage.example/storage/v1"
    new_url = "https://cdn3.mage.space/temp/30d/uploads/staged.png"
    uploads, deletions = [], []
    with Session() as db:
        path = main.staging_path(db.get(Asset, asset_id))

    def sign(url, **kwargs):
        assert url == f"{origin}/object/upload/sign/staging/{path}"
        return httpx.Response(200, json={"url": f"/object/upload/sign/staging/{path}?token=test"}, request=httpx.Request("POST", url))

    class FakeResponse:
        status_code = 200
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def raise_for_status(self): pass
        def iter_bytes(self): yield raw

    def stream(method, url, **kwargs):
        assert url == f"{origin}/object/authenticated/staging/{path}"
        return FakeResponse()

    def verify(asset):
        if asset.url != new_url:
            raise HTTPException(409, "Complete your upload first.")
        asset.verified_at = main.now()
        return asset.url

    class FakeMage:
        def __init__(self, **kwargs): self.uploads = self
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def upload(self, body, *, content_type):
            uploads.append(body)
            return {"url": new_url, "url_expires_at": (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()}

    monkeypatch.setattr(main, "MOCK", False)
    monkeypatch.setattr(main, "fallback_upload_limit", lambda: len(raw) - 1)
    monkeypatch.setattr(main, "upload_storage", lambda: (origin, "staging", {}))
    monkeypatch.setattr(main, "Mage", FakeMage)
    monkeypatch.setattr(main, "check_asset", verify)
    monkeypatch.setattr(main.httpx, "post", sign)
    monkeypatch.setattr(main.httpx, "stream", stream)
    def delete(url, **kwargs):
        deletions.append(url)
        return httpx.Response(200, request=httpx.Request("DELETE", url))
    monkeypatch.setattr(main.httpx, "delete", delete)

    endpoint = f"/api/uploads/{asset_id}"
    with TestClient(app) as stranger:
        assert stranger.post(endpoint + "/storage-ticket").status_code == 404
    assert client.put(endpoint, content=raw, headers=ticket["headers"]).status_code == 413
    signed = client.post(endpoint + "/storage-ticket")
    assert signed.status_code == 200
    assert signed.json()["upload_url"] == f"{origin}/object/upload/sign/staging/{path}?token=test"
    assert client.post(endpoint + "/complete").json()["url"] == new_url
    assert client.post(endpoint + "/complete").json()["url"] == new_url
    assert uploads == [raw]
    assert deletions == [f"{origin}/object/staging/{path}"]

def test_cdn_verification_persisted_for_manga_registration(client, monkeypatch):
    import main
    from app.db import Asset
    from io import BytesIO
    from PIL import Image
    # Same picture, different valid JPEG encodings and byte lengths.
    image=Image.new("RGB",(64,64),"white")
    original=BytesIO()
    image.save(original,"JPEG",quality=95)
    rendition=BytesIO()
    image.save(rendition,"JPEG",quality=40,optimize=True)
    raw=original.getvalue()
    smaller=rendition.getvalue()
    assert len(smaller)<len(raw)
    ticket=client.post("/api/uploads/sign",json={"content_type":"image/jpeg","size":len(raw)}).json()
    asset_id=ticket["asset_id"]
    url="https://cdn3.mage.space/temp/30d/uploads/verified-test.jpg"
    with Session.begin() as db:
        a=db.get(Asset,asset_id)
        a.url=url
    class FakeResponse:
        status_code=200
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def iter_bytes(self): yield smaller
    requests=[]
    def stream(*args,**kwargs):
        requests.append(args)
        return FakeResponse()
    monkeypatch.setattr(main,"MOCK",False)
    monkeypatch.setattr(main.httpx,"stream",stream)
    completed=client.post("/api/uploads/"+asset_id+"/complete")
    assert completed.status_code==200,completed.text
    with Session() as db:
        assert db.get(Asset,asset_id).verified_at is not None
        assert db.get(Asset,asset_id).size==len(raw)
    project=new_project(client)
    payload={"project_id":project,"asset_id":asset_id,"idempotency_key":"verified-upload-123"}
    result=client.post("/api/generations/upload-manga",json=payload)
    assert result.status_code==201,result.text
    assert result.json()["status"]=="completed" and result.json()["gems_charged"]==0
    assert client.post("/api/generations/upload-manga",json=payload).json()["id"]==result.json()["id"]
    assert len(requests)==1
    with Session.begin() as db:
        db.get(Asset,asset_id).expires_at=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
    assert client.post("/api/uploads/"+asset_id+"/complete").status_code==410


def test_cdn_recovery_of_unverified_asset_rejects_invalid_or_oversized_data(client,monkeypatch):
    import main
    from app.db import Asset
    raw=(Path(__file__).parents[1]/"media/mock.png").read_bytes()
    ticket=client.post("/api/uploads/sign",json={"content_type":"image/png","size":len(raw)+10}).json()
    asset_id=ticket["asset_id"]
    with Session.begin() as db:
        db.get(Asset,asset_id).url="https://cdn3.mage.space/temp/30d/uploads/recovery-test.png"
    payloads=[b"bad image",raw+b"x"*11,raw]
    class FakeResponse:
        status_code=200
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def iter_bytes(self): yield payloads.pop(0)
    monkeypatch.setattr(main,"MOCK",False)
    monkeypatch.setattr(main.httpx,"stream",lambda *args,**kwargs:FakeResponse())
    path="/api/uploads/"+asset_id+"/complete"
    assert client.post(path).status_code==422
    assert client.post(path).status_code==413
    project=new_project(client)
    response=client.post("/api/generations/upload-manga",json={"project_id":project,"asset_id":asset_id})
    assert response.status_code==201,response.text
    with Session() as db:
        assert db.get(Asset,asset_id).verified_at is not None


def test_cast_before_first_manga(client):
    project = client.post("/api/projects", json={}).json()["id"]
    raw = (Path(__file__).parents[1] / "media/mock.png").read_bytes()
    ticket = client.post("/api/uploads/sign", json={"content_type": "image/png", "size": len(raw)}).json()
    assert client.put(ticket["upload_url"], content=raw, headers=ticket["headers"]).status_code == 204
    character = client.post(f"/api/projects/{project}/characters", json={
        "name": "Hana", "asset_id": ticket["asset_id"]
    })
    assert character.status_code == 201, character.text
    assert client.get(f"/api/projects/{project}").json()["generations"] == []
    payload = {"project_id": project, "user_prompt": "Hana explores a shrine",
               "character_ids": [character.json()["id"]]}
    response = client.post("/api/generations/manga", json=payload)
    assert response.status_code == 202, response.text
    assert response.json()["character_ids_json"] == payload["character_ids"]
    with Session() as db:
        config = db.get(Generation, response.json()["id"]).submitted_config
        assert config["image"] == character.json()["image_url"]
        assert "Reference 1: Hana." in config["prompt"]
    assert client.get(f"/api/projects/{project}").json()["project"]["title"] == payload["user_prompt"]
    finish(client, response.json())
    assert client.post("/api/generations/manga", json={**payload, "user_prompt": "New adventure"}).status_code == 202
    assert client.get(f"/api/projects/{project}").json()["project"]["title"] == payload["user_prompt"]


def test_optional_character_portraits_and_mixed_cast(client):
    project = new_project(client)
    characters_url = f"/api/projects/{project}/characters"
    assert client.post(characters_url, json={"name": "Empty", "description": "  "}).status_code == 400
    described = client.post(characters_url, json={"name": "Akira", "description": "Dark cloak and red scarf"})
    assert described.status_code == 201, described.text
    described = described.json()
    assert described["storage_status"] == "description_only"
    assert described["asset_id"] is None and described["image_url"] is None
    raw = (Path(__file__).parents[1] / "media/mock.png").read_bytes()
    portrait_characters = []
    for name, description in (("Hana", "Short black hair"), ("Ren", "")):
        ticket = client.post("/api/uploads/sign", json={"content_type": "image/png", "size": len(raw)}).json()
        assert client.put(ticket["upload_url"], content=raw, headers=ticket["headers"]).status_code == 204
        result = client.post(characters_url, json={"name": name, "description": description, "asset_id": ticket["asset_id"]})
        assert result.status_code == 201, result.text
        portrait_characters.append(result.json())
    hana, ren = portrait_characters
    ids = [described["id"], hana["id"], ren["id"]]
    assert client.get(f"/api/projects/{project}").json()["generations"] == []
    request = {"project_id": project, "user_prompt": "Explore a shrine", "character_ids": ids}
    created = client.post("/api/generations/manga", json=request)
    assert created.status_code == 202, created.text
    manga = finish(client, created.json())
    assert manga["character_ids_json"] == ids
    assert [c["portrait_used"] for c in manga["characters_used"]] == [False, True, True]
    with Session() as db:
        config = db.get(Generation, manga["id"]).submitted_config
        assert config["image"] == hana["image_url"]
        assert config["additional_images"] == [ren["image_url"]]
        assert "Character: Akira. Dark cloak and red scarf" in config["prompt"]
        assert "Reference 1: Hana. Short black hair" in config["prompt"]
        assert "Reference 2: Ren." in config["prompt"]
    # A text-only model can use descriptions, but a portrait alone is incompatible.
    custom = {**request, "selection_mode": "custom", "architecture": "anima", "model_id": "anima-v1"}
    assert client.post("/api/generations/manga", json=custom).status_code == 400
    fallback = client.post("/api/generations/manga", json={**custom, "character_ids": ids[:2]})
    assert fallback.status_code == 202, fallback.text
    fallback = finish(client, fallback.json())
    with Session() as db:
        config = db.get(Generation, fallback["id"]).submitted_config
        assert "image" not in config and "additional_images" not in config
        assert "Character: Akira. Dark cloak and red scarf" in config["prompt"]
        assert "Character: Hana. Short black hair" in config["prompt"]
    replay = client.post("/api/generations/manga", json={"project_id": project, "parent_id": fallback["id"], "action": "regenerate"})
    assert replay.status_code == 202, replay.text
    assert [c["portrait_used"] for c in replay.json()["characters_used"]] == [False, False]
    # Replacing a portrait must not modify older generations.
    assert client.patch("/api/characters/"+ren["id"], json={"remove_portrait": True}).status_code == 400
    removed = client.patch("/api/characters/"+hana["id"], json={"remove_portrait": True, "description": "Long brown hair"})
    assert removed.status_code == 200, removed.text
    assert removed.json()["image_url"] is None and removed.json()["storage_status"] == "description_only"
    assert client.patch("/api/characters/"+described["id"], json={"description": ""}).status_code == 400
    replaced = client.patch("/api/characters/"+described["id"], json={"asset_id": ren["asset_id"]})
    assert replaced.status_code == 200, replaced.text
    replay = client.post("/api/generations/manga", json={"project_id": project, "parent_id": manga["id"], "action": "regenerate"})
    assert replay.status_code == 202, replay.text
    with Session() as db:
        config = db.get(Generation, replay.json()["id"]).submitted_config
        assert config["image"] == hana["image_url"]
        assert config["additional_images"] == [ren["image_url"]]
        assert "Short black hair" in config["prompt"]
        assert "Long brown hair" not in config["prompt"]
    # Editing an original text-only snapshot keeps the original reference usage.
    edit = client.post("/api/generations/manga", json={"project_id": project, "parent_id": fallback["id"], "action": "edit_prompt", "user_prompt": "A new shrine"})
    assert edit.status_code == 202, edit.text
    assert [c["portrait_used"] for c in edit.json()["characters_used"]] == [False, False]
    refine = client.post("/api/generations/manga", json={
        "project_id": project, "parent_id": manga["id"], "action": "refine",
        "user_prompt": "Add rain", "character_ids": ids[:2],
    })
    assert refine.status_code == 202, refine.text
    with Session() as db:
        config = db.get(Generation, refine.json()["id"]).submitted_config
        assert config["image"] == manga["output_url"]
        assert config["additional_images"] == [ren["image_url"]]
        assert "Reference 2: Akira. Dark cloak and red scarf" in config["prompt"]
        assert "Character: Hana. Long brown hair" in config["prompt"]


def test_description_cast_does_not_consume_anime_reference_slots(client):
    project = new_project(client)
    ids = []
    for index in range(8):
        response = client.post(f"/api/projects/{project}/characters", json={"name": f"Traveler {index}", "description": "Green coat"})
        assert response.status_code == 201, response.text
        ids.append(response.json()["id"])
    manga = create_manga(client, project)
    result = client.post("/api/generations/anime", json={"project_id": project, "source_manga_id": manga["id"], "character_ids": ids})
    assert result.status_code == 202, result.text
    with Session() as db:
        config = db.get(Generation, result.json()["id"]).submitted_config
        assert config["image"] == manga["output_url"]
        assert "additional_images" not in config
        assert "Character: Traveler 7. Green coat" in config["prompt"]


def test_benchmark_catalog_auto_format_and_custom_quality(client):
    from app.catalog import APPROVED_MODELS
    models = client.get("/api/models").json()["models"]
    assert [(m["architecture"], m["model_id"]) for m in models] == list(APPROVED_MODELS)
    project = new_project(client)
    response = client.post("/api/generations/manga", json={"project_id":project,"user_prompt":"A cat","model_params":{"aspect_ratio":"9:16","resolution":"1K"}})
    assert response.status_code == 202, response.text
    manga = finish(client, response.json())
    assert manga["model_params_json"] == {"aspect_ratio":"9:16","resolution":"2K"}
    body = {"project_id":project,"source_manga_id":manga["id"]}
    response = client.post("/api/generations/anime", json={**body,"model_params":{"aspect_ratio":"9:16"}})
    assert response.status_code == 202, response.text
    assert response.json()["model_params_json"] == {"aspect_ratio":"9:16","resolution":"720p","duration":"8","audio":True}
    custom = {**body,"selection_mode":"custom","architecture":"lemon","model_id":"lemon-2"}
    for resolution in ("480p","1080p"):
        response = client.post("/api/generations/anime", json={**custom,"model_params":{"resolution":resolution}})
        assert response.status_code == 202, response.text
        with Session() as db:
            assert db.get(Generation,response.json()["id"]).submitted_config["resolution"] == resolution
    assert client.post("/api/generations/anime",json={**custom,"model_params":{"resolution":"4K"}}).status_code == 422
    assert client.post("/api/generations/anime",json={**custom,"architecture":"seedance","model_id":"seedance-2.5"}).status_code == 422

def test_polished_catalog_and_prompts(client):
    from app.prompts import manga_prompt, anime_prompt, with_audio_cue, LEGACY_AUDIO_CUE
    from app.catalog import normalize, fixture

    for style in (None, "shonen", "cozy", "seinen", "classic"):
        prompt = manga_prompt("A lantern festival", style)
        assert "legible English" in prompt
        assert ("full-color" in prompt) == (style != "classic")
    assert "original panel layout" in manga_prompt("Change the light", refine=True, uploaded=True)
    assert "Story language: French." in manga_prompt("Captions in French")
    assert "full-color" not in manga_prompt("Draw in black-and-white")
    assert "monochrome" in manga_prompt("Draw in black-and-white")
    assert "English" in anime_prompt("", editing=True)
    assert with_audio_cue("Story" + LEGACY_AUDIO_CUE, False) == "Story"
    assert "dialogue in the pinned story language" in with_audio_cue("Story", True)
    for durations, expected in [(["3", "12", "10"], "10"), (["3", "12"], "12"), (["8", "5"], "8")]:
        item = fixture("melon", "Melon", "video", ["melon-pro"])
        item["options"]["duration"] = durations
        item["input_schema"]["properties"]["duration"]["enum"] = durations
        assert normalize({"architectures": [item]})[0]["defaults"]["duration"] == expected
    models = client.get("/api/models").json()["models"]
    assert len({m["description"] for m in models}) == 13
    assert all(m["estimates"] for m in models)

def test_story_thumbnail_follows_available_owned_manga(client):
    project = new_project(client)
    def thumbnail():
        return client.get("/api/projects").json()["projects"][0]["thumbnail_url"]
    assert thumbnail() is None
    def page(prompt):
        response = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": prompt})
        return finish(client, response.json())
    first = page("Sunrise")
    second = page("Nightfall")
    with Session.begin() as db:
        expired_page = db.get(Generation, second["id"])
        expired_page.output_url = "/second-image"
    assert thumbnail() == "/second-image"
    with Session.begin() as db:
        db.get(Generation, second["id"]).expires_at = (datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
    assert thumbnail() == first["output_url"]
    with TestClient(app) as visitor:
        assert visitor.get("/api/projects").json()["projects"] == []


def test_language_palette_and_audio_follow_source(client):
    from app.prompts import story_language
    assert story_language("एक बिल्ली") == "Hindi"
    assert story_language("Ek ladki baarish mein chal rahi hai") == "Hindi"
    assert story_language("A cat is sleeping in Japanese gardens near the river") == "English"
    assert story_language("Un gato mira la lluvia desde la ventana.") == "Spanish"
    pid = new_project(client)
    body = {"project_id": pid, "user_prompt": "बारिश में एक छोटी बच्ची अपनी माँ को ढूँढ रही है।", "style": "seinen"}
    manga = finish(client, client.post("/api/generations/manga", json=body).json())
    assert "legible Hindi" in manga["model_prompt"] and "muted" in manga["model_prompt"]
    change = client.post("/api/generations/manga", json={**body, "action": "refine",
                         "parent_id": manga["id"], "user_prompt": "Add rain"}).json()
    assert "legible Hindi" in change["model_prompt"] and "Keep the source palette" in change["model_prompt"]
    assert "full-color" not in change["model_prompt"]
    anime = client.post("/api/generations/anime", json={"project_id": pid, "source_manga_id": manga["id"]}).json()
    assert "Story language: Hindi." in anime["model_prompt"] and "pinned story language" in anime["model_prompt"]
    assert "English" not in anime["model_prompt"]


def test_shared_balance_is_capped_and_handles_provider_outage(client, monkeypatch):
    import main
    from mage_space import MageError
    class Account:
        def get(self):
            return {"gems": {"balance": 120}}
    class Provider:
        account = Account()
        def __enter__(self): return self
        def __exit__(self, *args): pass
    monkeypatch.setattr(main, "MOCK", False)
    monkeypatch.setattr(main, "Mage", lambda **kwargs: Provider())
    monkeypatch.setattr(main, "review_spend", lambda db: 10)
    monkeypatch.setattr(main, "REVIEW_GEM_BUDGET", 100)
    assert client.get("/api/balance").json() == {"remaining_gems": 90}
    def offline(self):
        raise MageError("offline")
    monkeypatch.setattr(Account, "get", offline)
    assert client.get("/api/balance").json() == {"remaining_gems": None}

def test_reanimate_from_manga_without_video_input(client):
    project = new_project(client)
    manga = create_manga(client, project)
    character = client.post(f"/api/projects/{project}/characters", json={
        "name": "Rain cat", "description": "Small orange cat", "source_generation_id": manga["id"]}).json()
    original = finish(client, client.post("/api/generations/anime", json={
        "project_id": project, "source_manga_id": manga["id"], "character_ids": [character["id"]]}).json())
    path = f'/api/generations/{original["id"]}/reanimate'
    body = {"prompt": "Closer camera framing", "generate_audio": False,
            "idempotency_key": "reanimate-manga-page-001"}
    response = client.post(path, json=body)
    assert response.status_code == 202, response.text
    cut = response.json()
    assert client.post(path, json=body).json()["id"] == cut["id"]
    assert cut["parent_id"] == manga["id"] and cut["source_manga_id"] == manga["id"]
    assert cut["user_prompt"] == "Closer camera framing" and cut["action"] == "reanimate"
    with Session() as db:
        saved = db.get(Generation, cut["id"])
        assert saved.submitted_config["image"] == manga["output_url"]
        assert "videos" not in saved.submitted_config
        assert saved.submitted_config["audio"] is False
        assert "audio" not in saved.submitted_config["prompt"].lower()
        assert saved.idempotency_key != db.get(Generation, original["id"]).idempotency_key
        assert saved.character_snapshot_json["members"][0]["name"] == "Rain cat"
    cut = finish(client, cut)
    assert original["id"] != cut["id"]
    other = client.post(path, json={**body, "prompt": "Slower camera", "generate_audio": True,
                                    "idempotency_key": "reanimate-manga-page-002"})
    assert other.status_code == 202, other.text
    assert other.json()["parent_id"] == manga["id"]
    assert "pinned story language" in other.json()["model_prompt"]
    custom = client.post(path, json={"prompt": "A quieter cut", "selection_mode": "custom",
        "architecture": "melon", "model_id": "melon-pro", "duration": "10",
        "resolution": "720p", "aspect_ratio": "16:9", "generate_audio": False,
        "idempotency_key": "reanimate-manga-page-004"})
    assert custom.status_code == 202, custom.text
    assert custom.json()["model_params_json"]["duration"] == "10"
    with Session() as db:
        config = db.get(Generation, custom.json()["id"]).submitted_config
        assert config["image"] == manga["output_url"] and "videos" not in config
    assert client.post(path, json={**body, "resolution": "4K",
                                    "idempotency_key": "reanimate-manga-page-003"}).status_code == 422
    with TestClient(app) as stranger:
        assert stranger.post(path, json=body).status_code in {404, 422}
