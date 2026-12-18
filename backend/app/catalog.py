from threading import Lock
from time import monotonic

from fastapi import HTTPException
from mage_space import Mage, MageError

from .config import MOCK


def fixture(architecture, name, kind, variants, reference=True, video=False):
    options = {"model_id": variants, "aspect_ratio": ["2:3", "16:9", "1:1"],
               "resolution": ["1K", "2K"] if kind == "image" else ["540p", "720p", "1080p"]}
    if kind == "video":
        options["duration"] = ["4", "5", "10", "16"]
    properties = {k: {"type": "string", "enum": v} for k, v in options.items()}
    properties["prompt"] = {"type": "string"}
    if architecture == "melon":
        properties["generate_audio"] = {"type": "boolean", "default": False}
    if reference:
        properties["image"] = {"type": "string"}
        properties["additional_images"] = {"type": "array", "items": {"type": "string"}}
    if video:
        properties["videos"] = {"type": "array", "items": {"type": "string"}}
    return {"id": architecture, "name": name, "type": kind, "description": name,
            "options": options, "base_config": {k: v[0] for k, v in options.items()},
            "options_by_model": {}, "max_images": (10 if architecture == "mango" else 7) if reference else 0,
            "image_inputs": {"references": {"field": "image", "additional_field": "additional_images"} if reference else None},
            "video_inputs": {"field": "videos"} if video else None,
            "input_schema": {"properties": properties, "required": ["prompt"]},
            "gems": 50 if kind == "image" else 1050}


MOCK_CATALOG = {"architectures": [
    fixture("mango", "Mango", "image", ["mango-v4", "mango-v3"]),
    fixture("anima", "Anima", "image", ["anima"], False),
    fixture("melon", "Melon", "video", ["melon-pro", "melon"]),
    fixture("cherry", "Cherry", "video", ["cherry-2-pro"], video=True),
]}


def audio_option(kind, props, base, options):
    """Discover a user-controllable audio output switch."""
    if kind != "video":
        return None, None
    for field in ("generate_audio", "audio"):
        prop = props.get(field, {})
        types = prop.get("type")
        if types != "boolean" and not (isinstance(types, list) and "boolean" in types):
            continue
        if "const" in prop:
            continue
        if any(tokens is not None and not {"true", "false"}.issubset({str(value).lower() for value in tokens})
               for tokens in (options.get(field), prop.get("enum"))):
            continue
        default = base.get(field, prop.get("default", False))
        if not isinstance(default, bool):
            default = str(default).lower() == "true"
        return field, default
    return None, None


def normalize(payload):
    models = []
    for arch in payload["architectures"]:
        if arch["type"] not in {"image", "video"}:
            continue
        base = arch.get("base_config", {})
        options = arch.get("options", {})
        variants = options.get("model_id") or [base.get("model_id") or arch["id"]]
        schema = arch.get("input_schema", {})
        props = schema.get("properties", {})
        for variant in variants:
            valid = {**options, **arch.get("options_by_model", {}).get(variant, {})}
            valid.pop("model_id", None)
            audio_field, audio_default = audio_option(arch["type"], props, base, valid)
            images = arch.get("image_inputs") or {}
            refs = images.get("references") or {}
            video = arch.get("video_inputs") or {}
            max_refs = arch.get("max_images_by_model", {}).get(variant, arch.get("max_images", 0))
            if variant in {"mango-v4", "melon-pro"}:
                max_refs = min(max_refs, 10 if variant == "mango-v4" else 7)
            reference = refs.get("field") if max_refs else None
            first = images.get("first_frame")
            video_field = video.get("field")
            defaults = {key: base.get(key) if base.get(key) in values else values[0]
                        for key, values in valid.items() if values}
            models.append({
                "architecture": arch["id"], "model_id": variant, "name": variant.replace("-", " ").title(),
                "type": arch["type"], "description": arch.get("description", ""),
                "options": valid, "defaults": defaults, "default_gems": arch.get("gems"),
                "price_is_architecture_default": True, "max_references": max_refs,
                "reference_field": reference, "additional_reference_field": refs.get("additional_field") if reference else None,
                "first_frame_field": first, "last_frame_field": images.get("last_frame"), "video_field": video_field,
                "supports_reference_images": bool(reference),
                "supports_additional_references": bool(reference and refs.get("additional_field") and max_refs > 1),
                "supports_image_edit": arch["type"] == "image" and bool(reference),
                "supports_image_to_video": arch["type"] == "video" and bool(reference or first),
                "supports_video_edit": bool(video_field), "schema": schema, "provider_defaults": base,
                "audio_field": audio_field, "supports_audio_toggle": bool(audio_field), "audio_default": audio_default,
                "has_model_id": "model_id" in props or "model_id" in options or "model_id" in base,
            })
    return models


class Catalog:
    def __init__(self):
        self.models = None
        self.loaded = 0
        self.lock = Lock()

    def get(self):
        with self.lock:
            if self.models is not None and monotonic() - self.loaded < 900:
                return self.models
            try:
                if MOCK:
                    payload = MOCK_CATALOG
                else:
                    with Mage(timeout=15, max_retries=1) as mage:
                        payload = mage.architectures.list()
                self.models = normalize(payload)
                self.loaded = monotonic()
            except MageError:
                if self.models is None:
                    raise HTTPException(503, "Models are temporarily unavailable. Try again shortly.")
            return self.models


catalog = Catalog()
