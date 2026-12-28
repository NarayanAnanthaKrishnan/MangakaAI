from fastapi import HTTPException
from jsonschema import Draft202012Validator

from .catalog import catalog
from .config import AUTO, TRIAL_MANGA
from .credentials import funding_source

def auto_settings(kind):
    return TRIAL_MANGA if kind == "manga" and funding_source.get() == "trial" else AUTO[kind]


def resolve_model(kind, mode, architecture, model_id):
    if mode == "auto":
        default = auto_settings(kind)
        architecture, model_id = default["architecture"], default["model_id"]
    model = next((m for m in catalog.get() if m["architecture"] == architecture and m["model_id"] == model_id), None)
    if not model or model["type"] != ("image" if kind == "manga" else "video"):
        raise HTTPException(422, "Choose a compatible model.")
    return model


def route(kind, mode, architecture, model_id, params, prompt, image=None, video=None, reference=None, character_images=None):
    model = resolve_model(kind, mode, architecture, model_id)
    architecture, model_id = model["architecture"], model["model_id"]
    if mode == "auto":
        params = {**auto_settings(kind)["params"], **({"aspect_ratio": params["aspect_ratio"]} if "aspect_ratio" in params else {})}
    elif kind == "anime" and "duration" in model["defaults"]:
        params = {"duration": model["defaults"]["duration"], **params}
    config = {"prompt": prompt}
    if model["has_model_id"]:
        config["model_id"] = model_id
    audio_values = [params[key] for key in ("generate_audio", "audio") if key in params]
    if any(type(value) is not bool for value in audio_values) or len(set(audio_values)) > 1:
        raise HTTPException(422, "Audio must be either enabled or disabled.")
    audio_field = model.get("audio_field")
    if audio_field:
        config[audio_field] = audio_values[0] if audio_values else model["audio_default"]
    elif audio_values and (mode == "custom" or any(audio_values)):
        raise HTTPException(422, "The selected model does not expose an audio setting.")
    if "draft" in params:
        if type(params["draft"]) is not bool or not model["supports_draft"] or (params["draft"] and params.get("resolution", model["defaults"].get("resolution")) != "480p"):
            raise HTTPException(422, "Draft mode requires this model at 480p.")
        if params["draft"]:
            config["draft"] = True
    for key, value in params.items():
        if key in {"generate_audio", "audio", "draft"}:
            continue
        if key not in {"aspect_ratio", "resolution", "duration"} or value not in model["options"].get(key, []):
            raise HTTPException(422, f"Unsupported option: {key}")
        config[key] = value
    portraits = character_images or []
    editing_video = bool(video and model["supports_video_edit"] and mode == "custom")
    if editing_video:
        field = model["video_field"]
        prop = model["schema"].get("properties", {}).get(field, {})
        config[field] = [video] if prop.get("type") == "array" or field.endswith("s") else video
    base_images = [] if editing_video else list(dict.fromkeys(x for x in (image, reference) if x))
    images = base_images + portraits
    if portraits and not model["reference_field"]:
        raise HTTPException(400, "This model can't use character images. Choose another model or continue without characters.")
    if images:
        field = model["reference_field"] or (model["first_frame_field"] if kind == "anime" and not portraits else None)
        if not field:
            raise HTTPException(422, "This model cannot use the selected image.")
        capacity = model["max_references"] if model["additional_reference_field"] else 1
        if len(images) > capacity:
            if portraits:
                slots = max(0, capacity - len(base_images))
                raise HTTPException(400, f"You can include up to {slots} characters at a time for this creation.")
            raise HTTPException(422, "This model cannot use two references.")
        config[field] = images[0]
        if len(images) > 1:
            config[model["additional_reference_field"]] = images[1:]
    elif kind == "anime" and not editing_video:
        raise HTTPException(422, "Select a manga page.")
    schema = model["schema"]
    if schema:
        # Required non-media inputs can inherit documented provider defaults.
        media_fields = {model.get(k) for k in ("reference_field","additional_reference_field","first_frame_field","last_frame_field","video_field")}
        for field in schema.get("required", []):
            if field in config or field in media_fields or field in {"prompt","model_id","first_image","last_image","image","additional_images","video","videos"}:
                continue
            prop = schema.get("properties", {}).get(field, {})
            if "default" in prop:
                config[field] = prop["default"]
            elif field in model.get("provider_defaults", {}):
                config[field] = model["provider_defaults"][field]
        errors = list(Draft202012Validator(schema).iter_errors(config))
        if errors:
            raise HTTPException(400 if portraits else 422, "The selected model does not support these inputs.")
    if architecture == "melon" and (config.get("first_image") or config.get("last_image")) and (config.get("image") or config.get("additional_images")):
        raise HTTPException(400, "This animation cannot combine frame images with character references.")
    if architecture == "melon" and len(prompt) > 5000:
        raise HTTPException(400, "Shorten your story or character descriptions before animating.")
    return architecture, model_id, config
