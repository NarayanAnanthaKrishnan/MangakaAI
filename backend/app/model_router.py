from fastapi import HTTPException
from jsonschema import Draft202012Validator

from .catalog import catalog
from .config import AUTO

def route(kind, mode, architecture, model_id, params, prompt, image=None, video=None, reference=None):
    if mode == "auto":
        default = AUTO[kind]
        architecture, model_id, params = default["architecture"], default["model_id"], default["params"]
    model = next((m for m in catalog.get() if m["architecture"] == architecture and m["model_id"] == model_id), None)
    if not model or model["type"] != ("image" if kind == "manga" else "video"):
        raise HTTPException(422, "Choose a compatible model.")
    config = {"prompt": prompt}
    if model["has_model_id"]:
        config["model_id"] = model_id
    for key, value in params.items():
        if key not in {"aspect_ratio", "resolution", "duration", "generate_audio", "audio"} or value not in model["options"].get(key, []):
            raise HTTPException(422, f"Unsupported option: {key}")
        config[key] = value
    if video and model["supports_video_edit"] and mode == "custom":
        field = model["video_field"]
        prop = model["schema"].get("properties", {}).get(field, {})
        config[field] = [video] if prop.get("type") == "array" or field.endswith("s") else video
    elif image or reference:
        field = model["reference_field"] or (model["first_frame_field"] if kind == "anime" else None)
        if not field:
            raise HTTPException(422, "This model cannot use the selected image.")
        config[field] = image or reference
        if image and reference and image != reference:
            if model["max_references"] < 2 or not model["additional_reference_field"]:
                raise HTTPException(422, "This model cannot use two references.")
            config[model["additional_reference_field"]] = [reference]
    elif kind == "anime":
        raise HTTPException(422, "Select a manga page.")
    schema = model["schema"]
    if schema:
        # Required non-media inputs can inherit documented provider defaults.
        media_fields = {model.get(k) for k in ("reference_field","additional_reference_field","first_frame_field","video_field")}
        for field in schema.get("required", []):
            if field in config or field in media_fields or field in {"prompt","model_id"}:
                continue
            prop = schema.get("properties", {}).get(field, {})
            if "default" in prop:
                config[field] = prop["default"]
            elif field in model.get("provider_defaults", {}):
                config[field] = model["provider_defaults"][field]
        errors = list(Draft202012Validator(schema).iter_errors(config))
        if errors:
            raise HTTPException(422, "The selected model does not support these inputs.")
    return architecture, model_id, config
