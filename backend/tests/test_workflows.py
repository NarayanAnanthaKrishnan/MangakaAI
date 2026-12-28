import os
from pathlib import Path
import sys
from uuid import uuid4
from datetime import datetime, timedelta, timezone

import pytest


@pytest.fixture
def sponsored(byok, monkeypatch):
    import main
    from app import config, trial
    for module in (main, config, trial):
        monkeypatch.setattr(module, "SPONSORED_TRIAL_ENABLED", True)
    monkeypatch.setattr(trial, "ip_key", lambda request: "test-network")
    return trial


def test_sponsored_slot_idempotency_and_recovery(client, sponsored):
    project = client.post("/api/projects", json={"title":"Free trial"}).json()
    data = {"project_id":project["id"],"funding":"trial","user_prompt":"A cat in the rain","idempotency_key":str(uuid4())}
    first = client.post("/api/generations/manga", json=data)
    assert first.status_code == 202, first.text
    job = first.json()
    assert job["funding_source"] == "trial"
    assert client.post("/api/generations/manga", json=data).json()["id"] == job["id"]
    assert client.get("/api/generations/"+job["id"]).status_code == 200
    assert not client.get("/api/trial").json()["available"]["manga"]
    data["idempotency_key"] = str(uuid4())
    assert client.post("/api/generations/manga",json=data).status_code == 401


def test_trial_cannot_forge_custom_or_overrun_budget(client, sponsored, monkeypatch):
    project = client.post("/api/projects", json={"title":"Trial limits"}).json()
    data = {"project_id":project["id"],"funding":"trial","user_prompt":"A cat","idempotency_key":str(uuid4()),"selection_mode":"custom"}
    assert client.post("/api/generations/manga",json=data).status_code == 401
    data["selection_mode"] = "auto"
    monkeypatch.setattr(sponsored,"TRIAL_TOTAL_GEMS",0)
    assert client.post("/api/generations/manga",json=data).status_code == 401


def test_trial_unknown_billing_keeps_reservation(client, sponsored):
    from types import SimpleNamespace
    job = SimpleNamespace(status="cancelled",gems_charged=0,gems_refunded=0,trial_reserve=2250,trial_settled=0)
    assert sponsored.committed([job]) == 2250
    job.trial_settled = 1
    assert sponsored.committed([job]) == 0


def test_completed_media_survives_billing_only_update(client, sponsored):
    import main
    from types import SimpleNamespace
    job=SimpleNamespace(status="completed",funding_source="trial",trial_settled=0,updated_at="",mage_request_id="test",gems_charged=0,gems_refunded=0,type="manga",output_url="https://cdn3.mage.space/test.png",expires_at=None,error_message=None)
    main.apply_status(job,{"status":"completed","billing":{"gems_charged":76}})
    assert job.status=="completed" and job.output_url.endswith("test.png") and job.trial_settled


def test_failed_challenges_are_throttled_before_network(client,sponsored,monkeypatch):
    import httpx
    monkeypatch.setattr(sponsored,"MOCK",False)
    for name in ("TURNSTILE_SITE_KEY","TURNSTILE_SECRET_KEY","TURNSTILE_HOSTNAME"):
        monkeypatch.setenv(name,"test-value")
    calls=[]
    def verify(*args,**kwargs):
        from app.db import AdmissionLock
        # A separate writer can acquire admission while the external call runs.
        with Session.begin() as db:
            db.execute(update(AdmissionLock).where(AdmissionLock.id==1).values(counter=AdmissionLock.counter+1))
        calls.append(1)
        return type("Response",(),{"raise_for_status":lambda self:None,"json":lambda self:{"success":False}})()
    monkeypatch.setattr(httpx,"post",verify)
    assert [client.post("/api/trial/claim",json={"trial_token":"forged"}).status_code for _ in range(6)]==[403]*5+[429]
    assert len(calls)==5


def test_sponsored_concurrent_claims_share_one_slot(client, sponsored, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setattr(sponsored,"TRIAL_IP_SESSIONS",100)
    project = client.post("/api/projects",json={"title":"Concurrent trial"}).json()
    def start(_):
        return client.post("/api/generations/manga",json={"project_id":project["id"],"funding":"trial","user_prompt":"A cat","idempotency_key":str(uuid4())}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(start, range(2)))
    assert sorted(statuses) == [202,401]


def test_trial_challenge_fails_closed(client, sponsored, monkeypatch):
    import httpx
    monkeypatch.setattr(sponsored,"MOCK",False)
    monkeypatch.setattr(sponsored,"TRIAL_IP_SESSIONS",100)
    for name in ("TURNSTILE_SITE_KEY","TURNSTILE_SECRET_KEY","TURNSTILE_HOSTNAME"):
        monkeypatch.setenv(name,"test-value")
    monkeypatch.setattr(httpx,"post",lambda *args,**kwargs: type("Response",(),{"json":lambda self:{"success":False}})())
    project=client.post("/api/projects",json={"title":"Challenge"}).json()
    response=client.post("/api/generations/manga",json={"project_id":project["id"],"funding":"trial","user_prompt":"Cat","idempotency_key":str(uuid4()),"trial_token":"forged"})
    assert response.status_code==403


def test_sponsored_upload_requires_claim_and_preserves_source(client, sponsored, monkeypatch):
    monkeypatch.setattr(sponsored,"TRIAL_IP_SESSIONS",100)
    payload={"content_type":"image/png","size":100}
    assert client.post("/api/uploads/sign",json=payload).status_code==403
    assert client.post("/api/trial/claim",json={}).status_code==200
    response=client.post("/api/uploads/sign",json=payload)
    assert response.status_code==200
    from app.db import Asset
    with Session() as db:
        asset=db.get(Asset,response.json()["asset_id"])
        assert asset.funding_source=="trial"
        assert asset.credential_id


def test_trial_ip_quota_blocks_new_claims(client, sponsored, monkeypatch):
    monkeypatch.setattr(sponsored,"TRIAL_IP_SESSIONS",0)
    response=client.post("/api/trial/claim",json={})
    assert response.status_code==429


def test_sponsored_terminal_billing_reconciliation_preserves_status(client, sponsored):
    import main
    project=client.post("/api/projects",json={"title":"Reconciliation"}).json()
    with Session.begin() as db:
        job=Generation(project_id=project["id"],type="manga",action="create",selection_mode="auto",funding_source="trial",trial_reserve=250,status="cancelled",idempotency_key=str(uuid4()))
        db.add(job)
        db.flush()
        main.apply_status(job,{"status":"in_progress","billing":{"gems_charged":76}})
        assert job.status=="cancelled" and not job.trial_settled
        main.apply_status(job,{"status":"completed","billing":{"gems_charged":76,"gems_refunded":0}})
        assert job.status=="cancelled" and job.trial_settled
        assert job.gems_charged==76


def test_concurrent_sessions_cannot_overreserve_shared_cap(client, sponsored, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    with Session() as db:
        already_reserved=sponsored.committed(sponsored.rows(db))
    monkeypatch.setattr(sponsored,"TRIAL_TOTAL_GEMS",already_reserved+250)
    monkeypatch.setattr(sponsored,"TRIAL_IP_SESSIONS",100)
    visitors=[TestClient(app),TestClient(app)]
    projects=[visitor.post("/api/projects",json={"title":"Last trial budget"}).json() for visitor in visitors]
    def start(index):
        return visitors[index].post("/api/generations/manga",json={"project_id":projects[index]["id"],"funding":"trial","user_prompt":"Cat","idempotency_key":str(uuid4())}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses=list(pool.map(start,range(2)))
    assert sorted(statuses)==[202,401]


@pytest.fixture
def byok(monkeypatch):
    import main
    import app.credentials as credentials
    import app.catalog as catalog_module
    for module in (main, credentials, catalog_module):
        monkeypatch.setattr(module, "REQUIRE_USER_API_KEY", True)
    monkeypatch.setenv("MAGE_API_KEY", "mage_sk_server_never_use")
    monkeypatch.setenv("SHOWCASE_PUBLIC_ORIGIN", "https://sample.invalid")
    return credentials


def test_byok_missing_key_and_public_showcase(client, byok):
    assert client.post("/api/byok/verify").status_code == 401
    assert client.post("/api/byok/verify", headers={"X-Mage-Api-Key": "bad"}).status_code == 401
    assert client.get("/api/balance").status_code == 401
    assert client.post("/api/uploads/sign", json={"content_type": "image/png", "size": 100}).status_code == 401
    response = client.get("/api/showcase")
    assert response.status_code == 200
    assert "session_id" not in response.text and "owner" not in response.text
    sample = response.json()["stories"][0]
    assert sample["project"]["title"] == "Midnight Train"
    manga, anime = sample["generations"]
    assert anime["source_manga_id"] == manga["id"]
    assert anime["model_id"] == "muse-video-2.0"
    assert anime["model_params_json"]["duration"] == "12"
    assert manga["output_url"] == "/examples/midnight-train-manga.jpg"
    assert anime["output_url"] == "/examples/midnight-train-anime.mp4"


def test_byok_isolation_and_no_key_persistence(client, byok, monkeypatch, caplog):
    import main
    from concurrent.futures import ThreadPoolExecutor
    seen = []
    class Fake:
        def __init__(self, *, api_key, **kwargs):
            self.key = api_key
            self.account = self
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def get(self):
            seen.append(self.key)
            return {"gems": {"balance": 12 if self.key.endswith("one") else 34}}
    monkeypatch.setattr(byok, "SDKMage", Fake)
    monkeypatch.setattr(main, "MOCK", False)
    keys = ["mage_sk_canary_one", "mage_sk_canary_two"]
    def verify(key):
        return client.post("/api/byok/verify", headers={"X-Mage-Api-Key": key}).json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(verify, keys))
    assert [r["remaining_gems"] for r in results] == [12, 34]
    assert set(seen) == set(keys)
    with engine.connect() as connection:
        dump = "\n".join(connection.connection.driver_connection.iterdump())
    for key in keys:
        assert key not in dump and key not in caplog.text


def test_byok_exception_sanitized(client, byok, monkeypatch, caplog):
    import main
    key = "mage_sk_exception_canary"
    class Broken:
        def __init__(self, **kwargs): raise RuntimeError(key)
    monkeypatch.setattr(byok, "SDKMage", Broken)
    monkeypatch.setattr(main, "MOCK", False)
    response = client.post("/api/byok/verify", headers={"X-Mage-Api-Key": key})
    assert response.status_code == 503
    assert key not in response.text and key not in caplog.text


def test_showcase_clone_idempotent(client, byok):
    import main
    headers = {"X-Mage-Api-Key": "mage_sk_clone_test"}
    payload = {"idempotency_key": "sample-clone-unique"}
    first = client.post("/api/showcase/sample-midnight-train/clone", json=payload, headers=headers)
    assert first.status_code == 200, first.text
    second = client.post("/api/showcase/sample-midnight-train/clone", json=payload, headers=headers)
    assert second.json()["id"] == first.json()["id"]
    story = client.get("/api/projects/"+first.json()["id"]).json()
    assert len(story["generations"]) == 2
    assert first.json()["title"] == "Midnight Train"
    manga = next(row for row in story["generations"] if row["type"] == "manga")
    anime = next(row for row in story["generations"] if row["type"] == "anime")
    assert anime["source_manga_id"] == manga["id"]
    assert anime["model_id"] == "muse-video-2.0"
    assert main.media_url(manga["output_url"]) == manga["output_url"]
    assert main.media_url(anime["output_url"]) == anime["output_url"]
    assert all(row["gems_charged"] == 0 for row in story["generations"])
    assert "credential_id" not in str(story)


def test_byok_recovery_requires_original_key(client, byok):
    key = "mage_sk_recovery_canary"
    headers = {"X-Mage-Api-Key": key}
    project = client.post("/api/projects", json={"title": "BYOK recovery"}).json()
    payload = {"project_id": project["id"], "user_prompt": "A cat in the rain", "idempotency_key": str(uuid4())}
    response = client.post("/api/generations/manga", json=payload, headers=headers)
    assert response.status_code == 202, response.text
    job_id = response.json()["id"]
    assert client.get("/api/generations/"+job_id).status_code == 401
    wrong = client.get("/api/generations/"+job_id, headers={"X-Mage-Api-Key": "mage_sk_other_key"})
    assert wrong.status_code == 409
    assert wrong.json()["detail"]["code"] == "mage_key_mismatch"
    assert client.get("/api/generations/"+job_id, headers=headers).status_code == 200
    with engine.connect() as connection:
        dump = "\n".join(connection.connection.driver_connection.iterdump())
    assert key not in dump


@pytest.mark.parametrize("status", [401, 402, 403])
def test_byok_verification_failure_is_friendly(client, byok, monkeypatch, caplog, status):
    import main
    import httpx
    from mage_space import MageAPIError
    key = "mage_sk_rejection_canary"
    class Fake:
        def __init__(self, **kwargs): self.account = self
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def get(self):
            raise MageAPIError(key, status=status, code="test", request_id=None, body={"key":key}, headers=httpx.Headers())
    monkeypatch.setattr(byok, "SDKMage", Fake)
    monkeypatch.setattr(main, "MOCK", False)
    response = client.post("/api/byok/verify", headers={"X-Mage-Api-Key":key})
    assert response.status_code == (401 if status == 401 else 402)
    assert key not in response.text and key not in caplog.text
from fastapi.testclient import TestClient

test_db = Path(__file__).parents[2] / ("test-" + uuid4().hex + ".sqlite3")
os.environ["DATABASE_URL"] = "sqlite:///" + test_db.as_posix()
os.environ["MANGAKA_TEST_MODE"] = "true"
os.environ["SPONSORED_TRIAL_ENABLED"] = "false"
os.environ["REQUIRE_USER_API_KEY"] = "false"
os.environ["AUTO_VIDEO_DURATION"] = "8"
os.environ["SHOW_GEM_BALANCE"] = "false"
os.environ["MAX_CONCURRENT_JOBS_PER_SESSION"] = "3"
os.environ["MAX_CONCURRENT_JOBS_GLOBAL"] = "6"
os.environ["MAX_GENERATIONS_PER_SESSION_PER_MINUTE"] = "10"
os.environ["MAX_UPLOAD_SIGNS_PER_SESSION_PER_MINUTE"] = "20"
os.environ["MAX_UPLOAD_SIGNS_GLOBAL_PER_MINUTE"] = "120"
sys.path.insert(0, str(Path(__file__).parents[1]))

from main import app
from app.db import Session, Generation, UploadSignEvent, engine
from sqlalchemy import delete, update, select, func


@pytest.fixture(scope="session", autouse=True)
def cleanup_db():
    yield
    engine.dispose()
    test_db.unlink(missing_ok=True)


def reset_admission_state():
    old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    with Session.begin() as db:
        db.execute(update(Generation).where(Generation.status.in_(["queued", "in_progress"])).values(status="cancelled"))
        db.execute(update(Generation).values(created_at=old, updated_at=old))
        db.execute(delete(UploadSignEvent))
        from app.db import TrialVerificationAttempt, CredentialRequestEvent
        db.execute(delete(TrialVerificationAttempt))
        db.execute(delete(CredentialRequestEvent))


def use_live_fake_mage(monkeypatch):
    import main

    calls = []

    class FakeMage:
        def __init__(self, **kwargs):
            self.requests = self
            self.uploads = self
            self.account = self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def generate(self, architecture, config, *, idempotency_key):
            calls.append((architecture, idempotency_key))
            return {"request_id": f"req-{len(calls)}", "status": "in_progress",
                    "billing": {"gems_charged": 10}}

    monkeypatch.setattr(main, "MOCK", False)
    monkeypatch.setattr(main, "Mage", FakeMage)
    return calls


def use_upload_provider(monkeypatch, calls, fail=False):
    import main
    from mage_space import MageError

    class Uploads:
        def create(self, **kwargs):
            calls.append(kwargs)
            if fail:
                raise MageError("offline")
            now = datetime.now(timezone.utc)
            return {"upload_url": "https://uploads.mage.space/put/test", "method": "PUT",
                    "headers": {"Content-Type": kwargs["content_type"]},
                    "url": "https://cdn3.mage.space/uploads/test.png", "max_bytes": 1000,
                    "url_expires_at": (now + timedelta(days=1)).isoformat(),
                    "upload_url_expires_at": (now + timedelta(minutes=15)).isoformat()}

    class Provider:
        def __init__(self, **kwargs):
            self.uploads = Uploads()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(main, "MOCK", False)
    monkeypatch.setattr(main, "Mage", Provider)


@pytest.fixture
def client(monkeypatch):
    import main
    for name in ("MAX_CONCURRENT_JOBS_PER_SESSION", "MAX_CONCURRENT_JOBS_GLOBAL",
                 "MAX_GENERATIONS_PER_SESSION_PER_MINUTE", "MAX_UPLOAD_SIGNS_PER_SESSION_PER_MINUTE",
                 "MAX_UPLOAD_SIGNS_GLOBAL_PER_MINUTE"):
        monkeypatch.setattr(main, name, 1000)
    with TestClient(app) as client:
        reset_admission_state()
        yield client
        reset_admission_state()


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
    assert client.post("/api/uploads/sign", json={"content_type":"image/webp", "size":100}).status_code == 422
    for content_type in ("image/png", "image/jpeg"):
        assert client.post("/api/uploads/sign", json={"content_type": content_type, "size": 100}).status_code == 200


def test_security_headers_on_api_responses(client):
    for path in ("/api/health", "/api/projects"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
        assert response.headers["x-frame-options"] == "DENY"


def test_admission_defaults_and_upload_timestamp_type():
    from app import config
    from sqlalchemy import DateTime
    from app.db import UploadSignEvent
    assert (config.MAX_CONCURRENT_JOBS_PER_SESSION, config.MAX_CONCURRENT_JOBS_GLOBAL) == (3, 6)
    assert config.MAX_GENERATIONS_PER_SESSION_PER_MINUTE == 10
    assert (config.MAX_UPLOAD_SIGNS_PER_SESSION_PER_MINUTE,
            config.MAX_UPLOAD_SIGNS_GLOBAL_PER_MINUTE) == (20, 120)
    column = UploadSignEvent.__table__.c.created_at
    assert isinstance(column.type, DateTime) and column.type.timezone is True
    assert column.nullable is False


def test_upload_sign_rate_and_committed_reservation(client, monkeypatch):
    import main
    monkeypatch.setattr(main, "MAX_UPLOAD_SIGNS_PER_SESSION_PER_MINUTE", 2)
    owner = client.post("/api/projects", json={}).cookies.get("mangaka_session")
    assert owner
    for _ in range(2):
        assert client.post("/api/uploads/sign", json={"content_type":"image/png", "size":100}).status_code == 200
    assert client.post("/api/uploads/sign", json={"content_type":"image/png", "size":100}).status_code == 429
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(UploadSignEvent)) >= 2


def test_upload_sign_releases_lock_before_provider(client, monkeypatch):
    import main
    observed = []
    class Uploads:
        def create(self, **kwargs):
            with Session() as db:
                observed.append(db.scalar(select(func.count()).select_from(UploadSignEvent)))
            return {"upload_url":"https://uploads.example.test/put", "method":"PUT", "headers":{},
                    "url":"https://cdn3.mage.space/uploads/test.png", "max_bytes":1000,
                    "url_expires_at":(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()}
    class Provider:
        uploads = Uploads()
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
    monkeypatch.setattr(main, "MOCK", False)
    monkeypatch.setattr(main, "Mage", Provider)
    response = client.post("/api/uploads/sign", json={"content_type":"image/png", "size":100})
    assert response.status_code == 200, response.text
    assert observed and observed[0] >= 1


def test_upload_sign_default_session_limit(client, monkeypatch):
    import main
    monkeypatch.setattr(main, "MAX_UPLOAD_SIGNS_PER_SESSION_PER_MINUTE", 20)
    monkeypatch.setattr(main, "MAX_UPLOAD_SIGNS_GLOBAL_PER_MINUTE", 120)
    calls = []
    use_upload_provider(monkeypatch, calls)
    for index in range(20):
        response = client.post("/api/uploads/sign", json={"content_type": "image/png", "size": 100})
        assert response.status_code == 200, (index, response.text)
    rejected = client.post("/api/uploads/sign", json={"content_type": "image/png", "size": 100})
    assert rejected.status_code == 429 and "Too many upload requests" in rejected.json()["detail"]
    assert len(calls) == 20
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(UploadSignEvent)) == 20


def test_upload_sign_global_limit_and_window_pruning(client, monkeypatch):
    import main
    monkeypatch.setattr(main, "MAX_UPLOAD_SIGNS_PER_SESSION_PER_MINUTE", 20)
    monkeypatch.setattr(main, "MAX_UPLOAD_SIGNS_GLOBAL_PER_MINUTE", 2)
    calls = []
    use_upload_provider(monkeypatch, calls)
    assert client.post("/api/uploads/sign", json={"content_type": "image/png", "size": 100}).status_code == 200
    with TestClient(app) as second:
        assert second.post("/api/uploads/sign", json={"content_type": "image/png", "size": 100}).status_code == 200
        with TestClient(app) as third:
            rejected = third.post("/api/uploads/sign", json={"content_type": "image/png", "size": 100})
            assert rejected.status_code == 429
    assert len(calls) == 2
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(UploadSignEvent)) == 2
    with Session.begin() as db:
        db.execute(update(UploadSignEvent).values(
            created_at=datetime.now(timezone.utc) - timedelta(seconds=61)))
    with TestClient(app) as fourth:
        ok = fourth.post("/api/uploads/sign", json={"content_type": "image/png", "size": 100})
        assert ok.status_code == 200, ok.text
    assert len(calls) == 3
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(UploadSignEvent)) == 1


def test_failed_upload_ticket_counts_and_reuse_rejection_skips_provider(client, monkeypatch):
    import main
    monkeypatch.setattr(main, "MAX_UPLOAD_SIGNS_PER_SESSION_PER_MINUTE", 1)
    calls = []
    use_upload_provider(monkeypatch, calls, fail=True)
    first = client.post("/api/uploads/sign", json={"content_type": "image/png", "size": 100})
    assert first.status_code == 503
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(UploadSignEvent)) == 1
    second = client.post("/api/uploads/sign", json={"content_type": "image/png", "size": 100})
    assert second.status_code == 429
    assert len(calls) == 1
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(UploadSignEvent)) == 1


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


def test_paid_admission_caps_and_retry(client, monkeypatch):
    import main
    project = new_project(client)
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_PER_SESSION", 2)
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_GLOBAL", 3)
    body = {"project_id": project, "user_prompt": "A cat", "idempotency_key": "admission-retry-001"}
    first = client.post("/api/generations/manga", json=body)
    assert first.status_code == 202
    assert client.post("/api/generations/manga", json=body).json()["id"] == first.json()["id"]
    second = client.post("/api/generations/manga", json={**body, "idempotency_key": "admission-retry-002"})
    assert second.status_code == 202
    with monkeypatch.context() as guard:
        guard.setattr(main, "submit", lambda *_: pytest.fail("Rejected request reached Mage submission"))
        rejected = client.post("/api/generations/manga", json={**body, "idempotency_key": "admission-retry-003"})
    assert rejected.status_code == 429 and "creations" in rejected.json()["detail"]
    with TestClient(app) as stranger:
        other = new_project(stranger)
        assert stranger.post("/api/generations/manga", json={"project_id": other, "user_prompt": "Rain"}).status_code == 202
        assert stranger.post("/api/generations/manga", json={"project_id": other, "user_prompt": "Snow"}).status_code == 429


def test_paid_rate_and_stale_jobs(client, monkeypatch):
    import main
    project = new_project(client)
    monkeypatch.setattr(main, "MAX_GENERATIONS_PER_SESSION_PER_MINUTE", 2)
    jobs = []
    for index in range(2):
        response = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": "Cat", "idempotency_key": f"rate-{index}-12345"})
        assert response.status_code == 202
        jobs.append(response.json()["id"])
    with Session.begin() as db:
        for job_id in jobs:
            row = db.get(Generation, job_id)
            row.status = "completed"
    with monkeypatch.context() as guard:
        guard.setattr(main, "submit", lambda *_: pytest.fail("Rejected request reached Mage submission"))
        rejected = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": "Cat"})
    assert rejected.status_code == 429 and "recently" in rejected.json()["detail"]
    monkeypatch.setattr(main, "MAX_GENERATIONS_PER_SESSION_PER_MINUTE", 10)
    with Session.begin() as db:
        for job_id in jobs:
            row = db.get(Generation, job_id)
            row.status = "in_progress"
            row.created_at = row.updated_at = (datetime.now(timezone.utc)-timedelta(minutes=31)).isoformat()
    assert client.post("/api/generations/manga", json={"project_id": project, "user_prompt": "New"}).status_code == 202


def test_default_concurrency_limits_per_session_and_global(client, monkeypatch):
    import main
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_PER_SESSION", 3)
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_GLOBAL", 6)
    monkeypatch.setattr(main, "MAX_GENERATIONS_PER_SESSION_PER_MINUTE", 10)
    calls = use_live_fake_mage(monkeypatch)
    project = new_project(client)
    for index in range(3):
        response = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": f"Page {index}"})
        assert response.status_code == 202, response.text
    assert len(calls) == 3
    rejected = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": "Too many"})
    assert rejected.status_code == 429 and "several creations" in rejected.json()["detail"]
    assert len(calls) == 3
    with TestClient(app) as second:
        second_project = new_project(second)
        for index in range(3):
            response = second.post("/api/generations/manga", json={"project_id": second_project, "user_prompt": f"Second {index}"})
            assert response.status_code == 202, response.text
        assert len(calls) == 6
        assert second.post("/api/generations/manga", json={"project_id": second_project, "user_prompt": "Over"}).status_code == 429
        with TestClient(app) as third:
            third_project = new_project(third)
            blocked = third.post("/api/generations/manga", json={"project_id": third_project, "user_prompt": "Global"})
            assert blocked.status_code == 429 and "Too many creations are running" in blocked.json()["detail"]
    assert len(calls) == 6


def test_paid_rate_limit_and_free_upload_exclusion(client, monkeypatch):
    import main
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_PER_SESSION", 3)
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_GLOBAL", 6)
    monkeypatch.setattr(main, "MAX_GENERATIONS_PER_SESSION_PER_MINUTE", 10)
    project = new_project(client)
    raw = (Path(__file__).parents[1] / "media/mock.png").read_bytes()

    def upload_page():
        ticket = client.post("/api/uploads/sign", json={"content_type": "image/png", "size": len(raw)}).json()
        assert client.put(ticket["upload_url"], content=raw, headers=ticket["headers"]).status_code == 204
        response = client.post("/api/generations/upload-manga", json={"project_id": project, "asset_id": ticket["asset_id"]})
        assert response.status_code == 201, response.text
        return response.json()

    upload_page()
    active = []
    for index in range(3):
        response = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": f"Paid {index}"})
        assert response.status_code == 202, response.text
        active.append(response.json()["id"])
    over = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": "Over concurrency"})
    assert over.status_code == 429 and "several creations" in over.json()["detail"]
    upload_page()
    with Session.begin() as db:
        for job_id in active:
            db.get(Generation, job_id).status = "completed"
    for index in range(3, 10):
        response = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": f"Paid {index}"})
        assert response.status_code == 202, response.text
        with Session.begin() as db:
            db.get(Generation, response.json()["id"]).status = "completed"
    prevented = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": "Paid 10"})
    assert prevented.status_code == 429 and "recently" in prevented.json()["detail"]
    upload_page()


def test_paid_rate_limit_rejection_skips_provider(client, monkeypatch):
    import main
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_PER_SESSION", 3)
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_GLOBAL", 6)
    monkeypatch.setattr(main, "MAX_GENERATIONS_PER_SESSION_PER_MINUTE", 10)
    calls = use_live_fake_mage(monkeypatch)
    project = new_project(client)
    for index in range(10):
        response = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": f"Rate {index}"})
        assert response.status_code == 202, response.text
        with Session.begin() as db:
            db.get(Generation, response.json()["id"]).status = "completed"
    assert len(calls) == 10
    rejected = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": "Rate 10"})
    assert rejected.status_code == 429 and "recently" in rejected.json()["detail"]
    assert len(calls) == 10


def test_unresolved_old_submission_blocks_admission(client, monkeypatch):
    project = new_project(client)
    created = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": "Old"}).json()
    old = (datetime.now(timezone.utc) - timedelta(minutes=31)).isoformat()
    with Session.begin() as db:
        row = db.get(Generation, created["id"])
        row.status = "queued"
        row.mage_request_id = None
        row.gems_charged = 0
        row.created_at = row.updated_at = old
    calls = use_live_fake_mage(monkeypatch)
    blocked = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": "New"})
    assert blocked.status_code == 409 and "being recovered" in blocked.json()["detail"]
    assert calls == []


def test_stale_known_active_job_does_not_count_toward_concurrency(client, monkeypatch):
    import main
    project = new_project(client)
    calls = use_live_fake_mage(monkeypatch)
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_PER_SESSION", 1)
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_GLOBAL", 1)
    first = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": "First"})
    assert first.status_code == 202, first.text
    old = (datetime.now(timezone.utc) - timedelta(minutes=31)).isoformat()
    with Session.begin() as db:
        row = db.get(Generation, first.json()["id"])
        row.status = "in_progress"
        row.mage_request_id = "req-old"
        row.gems_charged = 10
        row.created_at = row.updated_at = old
    second = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": "Second"})
    assert second.status_code == 202, second.text
    assert len(calls) == 2


def test_idempotent_retry_at_cap_does_not_consume_allowance(client, monkeypatch):
    import main
    calls = use_live_fake_mage(monkeypatch)
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_PER_SESSION", 1)
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_GLOBAL", 1)
    monkeypatch.setattr(main, "MAX_GENERATIONS_PER_SESSION_PER_MINUTE", 1)
    project = new_project(client)
    body = {"project_id": project, "user_prompt": "Only one", "idempotency_key": "stable-retry-001"}
    first = client.post("/api/generations/manga", json=body)
    assert first.status_code == 202, first.text
    assert len(calls) == 1
    for _ in range(2):
        retry = client.post("/api/generations/manga", json=body)
        assert retry.status_code == 202 and retry.json()["id"] == first.json()["id"]
    assert len(calls) == 1
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Generation).where(Generation.project_id == project)) == 1
    rejected = client.post("/api/generations/manga", json={**body, "idempotency_key": "different-key-001"})
    assert rejected.status_code == 429
    assert len(calls) == 1


def test_paid_admission_wiring_across_routes(client, monkeypatch):
    import main
    project = new_project(client)
    manga = create_manga(client, project)
    anime = finish(client, client.post("/api/generations/anime", json={
        "project_id": project, "source_manga_id": manga["id"]}).json())
    calls = use_live_fake_mage(monkeypatch)
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_PER_SESSION", 1)
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_GLOBAL", 6)
    blocker = client.post("/api/generations/manga", json={"project_id": project, "user_prompt": "Blocker"})
    assert blocker.status_code == 202, blocker.text
    assert len(calls) == 1
    attempts = [
        ("/api/generations/manga", {"project_id": project, "user_prompt": "New page"}),
        ("/api/generations/manga", {"project_id": project, "action": "refine", "parent_id": manga["id"], "user_prompt": "Rain"}),
        ("/api/generations/manga", {"project_id": project, "action": "regenerate", "parent_id": manga["id"]}),
        ("/api/generations/manga", {"project_id": project, "action": "edit_prompt", "parent_id": manga["id"], "user_prompt": "Rewrite"}),
        ("/api/generations/anime", {"project_id": project, "source_manga_id": manga["id"]}),
        ("/api/generations/anime", {"project_id": project, "action": "refine", "parent_id": anime["id"], "user_prompt": "Slower"}),
        ("/api/generations/anime", {"project_id": project, "action": "regenerate", "parent_id": anime["id"]}),
        (f"/api/generations/{anime['id']}/reanimate", {"prompt": "Another cut"}),
    ]
    for path, body in attempts:
        response = client.post(path, json=body)
        assert response.status_code == 429, (path, response.text)
    assert len(calls) == 1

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

def test_story_driven_prompt_contracts():
    from app.prompts import manga_prompt, anime_prompt, with_audio_cue, without_audio_cue, AUDIO_CUE, NO_DIALOGUE_CUE, PREVIOUS_AUDIO_CUE, PREVIOUS_NO_DIALOGUE_CUE

    page = manga_prompt("A courier catches a falling parcel. Read right to left.")
    assert "exactly four panels" in page and "an equal grid is optional" in page
    assert "2x2" not in page and "unless the story explicitly requests another reading direction" in page
    assert "Read right to left" in page and "one focal action" in page
    assert "close-ups" in page and "coherent settings" in page and "silent panels" in page
    cozy = manga_prompt("A quiet cafe", "cozy")
    assert "warm pastel" in cozy and "rich palette" not in cozy
    assert "vivid contrasting" in manga_prompt("A chase", "shonen")
    assert "muted" in manga_prompt("A mystery", "seinen")
    for style in (None, "shonen", "cozy", "seinen", "classic"):
        mono = manga_prompt("Draw in monochrome", style)
        assert "full-color" not in mono and "pastel" not in mono and "vivid" not in mono
    for uploaded in (False, True):
        edit = manga_prompt("Use a close-up in the final panel", refine=True, uploaded=uploaded, language="Japanese")
        assert "original panel layout" in edit and "when explicitly requested" in edit
        assert "exactly four" not in edit and "2x2" not in edit
        assert edit.endswith("Story language: Japanese.")
        clip = anime_prompt("No dialogue", uploaded=uploaded, language="Japanese")
        assert "intended reading order" in clip and "do not assume equal quadrants" in clip
        assert "including monochrome" in clip and "motivated cuts" in clip
        assert "depicted actions" in clip and "printed speech balloons" in clip
        assert "continuous" not in clip
        silent = with_audio_cue(clip, True)
        assert silent.endswith(NO_DIALOGUE_CUE) and AUDIO_CUE not in silent
        assert with_audio_cue(silent, True) == silent
        assert with_audio_cue(silent, False) == clip
    edit = anime_prompt("Closer framing", editing=True)
    assert "only when requested" in edit and "shot sequence" in edit
    assert "motivated cuts" not in edit
    for cue in (AUDIO_CUE, NO_DIALOGUE_CUE, PREVIOUS_AUDIO_CUE, PREVIOUS_NO_DIALOGUE_CUE):
        assert without_audio_cue("Story" + cue) == "Story"
        assert with_audio_cue("Story" + cue, True) == "Story" + AUDIO_CUE


def test_historical_prompt_replay_after_template_change(client):
    pid = new_project(client)
    manga = finish(client, client.post("/api/generations/manga", json={"project_id": pid, "user_prompt": "A quiet cafe"}).json())
    legacy_prompt = "Create exactly four panels in a 2x2 layout. Story language: English."
    with Session.begin() as db:
        saved = db.get(Generation, manga["id"])
        saved.model_prompt = legacy_prompt
        saved.submitted_config = {**saved.submitted_config, "prompt": legacy_prompt}
        original_config = dict(saved.submitted_config)
    replay = client.post("/api/generations/manga", json={"project_id": pid, "parent_id": manga["id"], "action": "regenerate"})
    assert replay.status_code == 202
    assert replay.json()["model_prompt"] == legacy_prompt
    with Session() as db:
        assert db.get(Generation, replay.json()["id"]).submitted_config == original_config
    edited = client.post("/api/generations/manga", json={"project_id": pid, "parent_id": manga["id"], "action": "edit_prompt", "user_prompt": "An exciting cafe"})
    assert edited.status_code == 202
    assert "an equal grid is optional" in edited.json()["model_prompt"]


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
    assert len({m["description"] for m in models}) == len(models)
    assert {(m["architecture"], m["model_id"]) for m in models if m["is_new"]} == {
        ("cherry", "cherry-2-pro"), ("lemon", "lemon-2"),
        ("seedance", "seedance-2.6"), ("seedance", "seedance-2.6-flash"),
        ("muse_video", "muse-video-2.0")}
    assert all(m["estimates"] for m in models if m["model_id"] not in {"seedance-2.6", "seedance-2.6-flash", "muse-video-2.0"})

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


def test_balance_disabled_does_not_touch_session_or_provider(client, monkeypatch):
    import main

    def forbidden(*args, **kwargs):
        raise AssertionError("Balance-disabled endpoint must not touch the database or Mage")

    monkeypatch.setattr(main, "SHOW_GEM_BALANCE", False)
    monkeypatch.setattr(main, "Session", forbidden)
    monkeypatch.setattr(main, "Mage", forbidden)
    response = client.get("/api/balance")
    assert response.status_code == 404


def test_balance_is_gated_and_handles_provider_outage(client, monkeypatch):
    import main
    from mage_space import MageError
    class Account:
        def get(self):
            return {"gems": {"balance": 120}}
    class Provider:
        account = Account()
        def __enter__(self): return self
        def __exit__(self, *args): pass
    assert client.get("/api/balance").status_code == 404
    monkeypatch.setattr(main, "SHOW_GEM_BALANCE", True)
    monkeypatch.setattr(main, "MOCK", True)
    assert client.get("/api/balance").json() == {"remaining_gems": None}
    monkeypatch.setattr(main, "MOCK", False)
    monkeypatch.setattr(main, "Mage", lambda **kwargs: Provider())
    assert client.get("/api/balance").json() == {"remaining_gems": 120}
    monkeypatch.setattr(Account, "get", lambda self: {"gems": {"balance": -5}})
    assert client.get("/api/balance").json() == {"remaining_gems": 0}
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


def test_reanimate_and_free_upload_follow_admission_rules(client, monkeypatch):
    import main
    project = new_project(client)
    page = create_manga(client, project)
    video = finish(client, client.post("/api/generations/anime", json={
        "project_id": project, "source_manga_id": page["id"]}).json())
    monkeypatch.setattr(main, "MAX_CONCURRENT_JOBS_PER_SESSION", 1)
    first = client.post(f'/api/generations/{video["id"]}/reanimate', json={"prompt":"Rain"})
    assert first.status_code == 202
    with monkeypatch.context() as guard:
        guard.setattr(main, "submit", lambda *_: pytest.fail("Rejected re-animation reached Mage submission"))
        assert client.post(f'/api/generations/{video["id"]}/reanimate', json={"prompt":"Snow"}).status_code == 429
    with Session.begin() as db:
        db.get(Generation, first.json()["id"]).status = "completed"
    monkeypatch.setattr(main, "MAX_GENERATIONS_PER_SESSION_PER_MINUTE", 3)
    raw = (Path(__file__).parents[1]/"media/mock.png").read_bytes()
    ticket = client.post("/api/uploads/sign", json={"content_type":"image/png", "size":len(raw)}).json()
    assert client.put(ticket["upload_url"], content=raw, headers=ticket["headers"]).status_code == 204
    assert client.post("/api/generations/upload-manga", json={"project_id":project, "asset_id":ticket["asset_id"]}).status_code == 201
    assert client.post("/api/generations/manga", json={"project_id":project, "user_prompt":"Another"}).status_code == 429


def test_new_catalog_variant_options_and_draft_validation(monkeypatch):
    from app.catalog import fixture, normalize
    from app import model_router
    from fastapi import HTTPException

    cherry = fixture("cherry", "Cherry", "video", ["cherry-2-pro", "cherry-2"], video=True)
    cherry["options"]["resolution"] = ["480p", "720p", "1080p", "4k"]
    cherry["input_schema"]["properties"]["resolution"]["enum"] = cherry["options"]["resolution"]
    cherry["input_schema"]["properties"]["draft"] = {"type": "boolean"}
    cherry["options_by_model"] = {"cherry-2": {"resolution": ["480p", "720p"]}}
    lemon = fixture("lemon", "Lemon", "video", ["lemon-2"], video=True)
    lemon["options"]["resolution"] = ["720p", "1080p", "4k"]
    lemon["input_schema"]["properties"]["resolution"]["enum"] = lemon["options"]["resolution"]
    models = normalize({"architectures": [cherry, lemon]})
    monkeypatch.setattr(model_router.catalog, "get", lambda: models)
    assert models[0]["supports_draft"] is True
    assert models[1]["supports_draft"] is False
    assert "4k" in models[2]["options"]["resolution"]
    _, _, config = model_router.route("anime", "custom", "cherry", "cherry-2-pro",
        {"resolution": "480p", "draft": True}, "scene", image="https://example.com/page.png")
    assert config["draft"] is True
    assert config["resolution"] == "480p"
    with pytest.raises(HTTPException) as invalid:
        model_router.route("anime", "custom", "cherry", "cherry-2-pro",
            {"resolution": "4k", "draft": True}, "scene", image="https://example.com/page.png")
    assert invalid.value.status_code == 422
    with pytest.raises(HTTPException):
        model_router.route("anime", "custom", "lemon", "lemon-2",
            {"resolution": "4k", "draft": True}, "scene", image="https://example.com/page.png")
    _, _, config = model_router.route("anime", "custom", "lemon", "lemon-2",
        {"resolution": "4k"}, "scene", image="https://example.com/page.png")
    assert config["resolution"] == "4k"
    assert "draft" not in config


def test_pdf_import_provenance_capacity_and_ownership(client):
    project = new_project(client)
    content = (Path(__file__).parents[1]/"media/mock.png").read_bytes()
    ticket = client.post("/api/uploads/sign",json={"content_type":"image/png","size":len(content)}).json()
    assert client.put(ticket["upload_url"],content=content,headers=ticket["headers"]).status_code == 204
    payload = {"project_id":project,"asset_id":ticket["asset_id"],"pdf_import_id":"pdf-import-test","pdf_page_number":1,"idempotency_key":"pdf-page-0001"}
    for i in range(10):
        response = client.post("/api/generations/upload-manga",json={**payload,"pdf_page_number":i+1,"idempotency_key":f"pdf-page-{i+1:04}"})
        assert response.status_code == 201, response.text
        assert response.json()["pdf_page_number"] == i+1
        assert response.json()["gems_charged"] == 0
    assert client.post("/api/generations/upload-manga",json=payload).status_code == 201
    assert client.post("/api/generations/upload-manga",json={**payload,"pdf_page_number":11,"idempotency_key":"pdf-page-0011"}).status_code == 409
    assert client.post("/api/generations/upload-manga",json={"project_id":project,"asset_id":ticket["asset_id"]}).status_code == 201
    assert client.post("/api/uploads/sign",json={"content_type":"application/pdf","size":100}).status_code == 422
    with TestClient(app) as stranger:
        assert stranger.post("/api/generations/upload-manga",json=payload).status_code == 404


def test_trial_video_requires_visitor_key(client, sponsored, monkeypatch):
    import main
    project = new_project(client)
    monkeypatch.setattr(main, 'submit', lambda *_: (_ for _ in ()).throw(AssertionError('Video was submitted')))
    response = client.post('/api/generations/anime', json={'project_id':project,'funding':'trial'})
    assert response.status_code == 401
    state=client.get('/api/trial').json()
    assert state['available']['anime'] is False and state['states']['anime']=='requires_key'
    assert sponsored.TRIAL_SESSION_GEMS == 250


def test_uncertain_job_isolated_from_unrelated_owner(client, monkeypatch):
    import main
    project=new_project(client)
    client.post('/api/generations/manga',json={'project_id':project,'user_prompt':'Cat'})
    monkeypatch.setattr(main,'MOCK',False)
    with Session() as db: main.reserve(db,'unrelated-owner')


def test_trial_manga_config_does_not_override_paid_auto(client, sponsored, monkeypatch):
    from app.model_router import auto_settings
    from app.credentials import funding_source
    from app.config import AUTO
    original=dict(AUTO['anime'])
    funding_source.set('trial')
    try:
        assert auto_settings('manga')['params']=={'resolution':'2K','aspect_ratio':'2:3'}
        assert auto_settings('anime')==original
    finally: funding_source.set(None)


def test_visitor_key_funds_video_after_free_manga(client,sponsored,monkeypatch):
    monkeypatch.setattr(sponsored,"TRIAL_IP_SESSIONS",100)
    project=new_project(client)
    response=client.post('/api/generations/manga',json={'project_id':project,'funding':'trial','user_prompt':'A cat'})
    manga=finish(client,response.json())
    response=client.post('/api/generations/anime',json={'project_id':project,'source_manga_id':manga['id']},headers={'X-Mage-Api-Key':'mage_sk_visitor_video'})
    assert response.status_code==202,response.text
    assert response.json()['funding_source']=='byok'
    assert response.json()['model_id']=='lemon-2'


def test_credential_checks_share_durable_limit(client, byok):
    from app.db import CredentialRequestEvent
    headers = {"X-Mage-Api-Key": "mage_sk_limit_test"}
    for _ in range(30):
        assert client.post("/api/byok/verify", headers=headers).status_code == 200
    response = client.get("/api/balance", headers=headers)
    assert response.status_code == 429 and response.headers["retry-after"] == "60"
    with Session.begin() as db:
        db.execute(update(CredentialRequestEvent).values(created_at="2000-01-01T00:00:00+00:00"))
    assert client.post("/api/byok/verify", headers=headers).status_code == 200


def test_legacy_server_tracking_without_visitor_key(client, byok):
    project = client.post("/api/projects", json={"title":"Legacy"}).json()
    with Session.begin() as db:
        row = Generation(project_id=project["id"], type="manga", origin="generated", action="create",
                         selection_mode="auto", funding_source="server", status="in_progress",
                         mage_request_id="old-request", idempotency_key=str(uuid4()))
        db.add(row)
        db.flush()
        job_id = row.id
    assert client.get("/api/generations/"+job_id).status_code == 200
    headers = {"X-Mage-Api-Key":"mage_sk_new_visitor"}
    job = client.post("/api/generations/manga", headers=headers, json={"project_id":project["id"],"user_prompt":"A train","idempotency_key":str(uuid4())}).json()
    assert job["funding_source"] == "byok"
    assert client.get("/api/generations/"+job["id"]).status_code == 401


def test_credential_limit_serializes_concurrent_requests(client, byok):
    from concurrent.futures import ThreadPoolExecutor
    client.get("/api/health")
    headers = {"X-Mage-Api-Key":"mage_sk_parallel_checks"}
    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(lambda _: client.post("/api/byok/verify", headers=headers).status_code, range(35)))
    assert statuses.count(200) == 30
    assert statuses.count(429) == 5


def test_credential_global_limit(client, byok):
    from app.db import CredentialRequestEvent
    with Session.begin() as db:
        db.add_all([CredentialRequestEvent(owner=str(uuid4()),ip_hash=str(uuid4())) for _ in range(300)])
    assert client.get("/api/balance",headers={"X-Mage-Api-Key":"mage_sk_global_checks"}).status_code == 429


def test_trial_configuration_is_reported(client, sponsored, monkeypatch):
    monkeypatch.setattr(sponsored, "MOCK", False)
    for name in ("TURNSTILE_SECRET_KEY", "TURNSTILE_SITE_KEY", "TURNSTILE_HOSTNAME"):
        monkeypatch.delenv(name, raising=False)
    response=client.get("/api/trial").json()
    assert response["enabled"] and not response["configured"]
    assert not response["available"]["manga"]
    for name in ("TURNSTILE_SECRET_KEY", "TURNSTILE_SITE_KEY", "TURNSTILE_HOSTNAME"):
        monkeypatch.setenv(name,"configuration-placeholder")
    assert client.get("/api/trial").json()["configured"]
