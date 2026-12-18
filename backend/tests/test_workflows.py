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
    assert first["model_id"] == "mango-v4"
    assert client.post("/api/generations/manga", json=data).json()["id"] == first["id"]
    assert client.post("/api/generations/manga", json={**data,"user_prompt":"Another story"}).status_code == 409
    manga = finish(client,first)
    response = client.post("/api/generations/anime",json={"project_id":project,"source_manga_id":manga["id"]})
    assert response.status_code == 202, response.text
    anime = finish(client,response.json())
    assert anime["model_id"] == "melon-pro"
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
    invalid = client.post("/api/generations/manga",json={"project_id":project,"action":"refine","parent_id":manga["id"],"user_prompt":"Rain","selection_mode":"custom","architecture":"anima","model_id":"anima"})
    assert invalid.status_code == 422
    with TestClient(app) as stranger:
        assert stranger.get("/api/projects/"+project).status_code == 404
        assert stranger.get("/api/generations/"+manga["id"]).status_code == 404
    models = client.get("/api/models").json()["models"]
    assert any(m["model_id"] == "anima" and not m["supports_image_edit"] for m in models)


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
    monkeypatch.setattr(main, "LIMITS", {key: 0 for key in main.LIMITS})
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


def test_health_alias_and_independent_limits(client, monkeypatch):
    import main
    from fastapi import HTTPException
    assert client.get("/health").json() == client.get("/api/health").json() == {"status": "ok"}
    project = new_project(client)
    monkeypatch.setattr(main, "MOCK", False)
    monkeypatch.setattr(main, "LIMITS", {
        "SESSION_DAILY_IMAGE_LIMIT": 1,
        "GLOBAL_DAILY_IMAGE_LIMIT": 1000,
        "SESSION_DAILY_VIDEO_LIMIT": 0,
        "GLOBAL_DAILY_VIDEO_LIMIT": 0,
        "GLOBAL_DAILY_GEM_THRESHOLD": 100000,
    })
    # Exercise admission with the test database, without calling the provider.
    with Session() as db:
        owner = db.get(main.Project, project).owner
        main.reserve(db, owner, "manga")
        with pytest.raises(HTTPException) as disabled:
            main.reserve(db, owner, "anime")
        assert disabled.value.status_code == 503
    monkeypatch.setattr(main, "MOCK", True)
    finish(client, client.post("/api/generations/manga", json={
        "project_id":project, "user_prompt":"A cat"
    }).json())
    monkeypatch.setattr(main, "MOCK", False)
    exhausted = client.post("/api/generations/manga", json={
        "project_id":project, "user_prompt":"Another cat"
    })
    assert exhausted.status_code == 429
    assert "allowance" in exhausted.json()["detail"]
