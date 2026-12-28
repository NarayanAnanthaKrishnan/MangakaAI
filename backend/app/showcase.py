"""Public example copied from the Midnight Train run, without private row IDs."""

import json
from pathlib import Path

_RECORDING = json.loads(Path(__file__).with_name("showcase_midnight_train.json").read_text(encoding="utf-8"))
SAVED_CONFIG = {kind: row["config"] for kind, row in _RECORDING.items()}


def showcase():
    project = {"id": "sample-midnight-train", "title": "Midnight Train", "created_at": _RECORDING["manga"]["created_at"]}
    base = dict(project_id=project["id"], parent_id=None, source_manga_id=None,
                reference_asset_id=None, origin="showcase", action="create", selection_mode="custom",
                status="completed", expired=False, submission_pending=False, gems_charged=0,
                gems_refunded=0, error_message=None)
    generations = []
    for kind, filename in [("manga", "midnight-train-manga.jpg"), ("anime", "midnight-train-anime.mp4")]:
        recording = _RECORDING[kind]
        generations.append(dict(base, id=f"sample-midnight-train-{kind}", type=kind,
                                source_manga_id="sample-midnight-train-manga" if kind == "anime" else None,
                                architecture=recording["architecture"], model_id=recording["model_id"],
                                user_prompt=recording["user_prompt"], created_at=recording["created_at"],
                                model_params_json={k: v for k, v in recording["config"].items() if k not in {"prompt", "model_id"}},
                                output_url=f"/examples/{filename}"))
    return {"stories": [{"project": project, "generations": generations, "cast": [
        {"name": "Sora", "description": "A determined traveler carrying a glowing hourglass lantern filled with blue fireflies."},
        {"name": "Kip", "description": "Her tiny brass-and-fur clockwork fox companion, wearing a teal scarf."},
    ]}]}
