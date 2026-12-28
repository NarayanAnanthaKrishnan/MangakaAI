from threading import Lock
from time import monotonic

from fastapi import HTTPException
from mage_space import MageError
from .credentials import Mage, request_key, funding_source
from .config import REQUIRE_USER_API_KEY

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


BASE_MODELS = (
    ("nano_banana_v2", "nano-banana-v3"), ("mango", "mango-v4"),
    ("gpt_image_2", "gpt-image-2.6-flare"), ("seedream", "seedream-5.5"),
    ("minimax_h3_image", "minimax-h3-image"), ("flux2", "flux2-dev"), ("anima", "anima-v1"),
    ("lemon", "lemon-2"), ("melon", "melon-pro"), ("cherry", "cherry-2-pro"),
    ("magi", "magi-2.0"), ("wan_3", "wan-3.0"), ("minimax_h3", "minimax-h3"),
)
NEW_MODELS = (("seedance", "seedance-2.6"), ("seedance", "seedance-2.6-flash"),
              ("muse_video", "muse-video-2.0"))
APPROVED_MODELS = BASE_MODELS + NEW_MODELS
ANNOUNCED_MODELS = set(NEW_MODELS) | {("cherry", "cherry-2-pro"), ("lemon", "lemon-2")}


STRENGTHS = {
    "anima-v1": "Turn a written scene into an anime-style illustration.",
    "cherry-2-pro": "Rework the motion and composition of an existing clip.",
    "flux2-dev": "Explore textured illustrations and expressive linework.",
    "gpt-image-2.6-flare": "Turn detailed story directions into a composed manga page.",
    "lemon-2": "Animate a continuous scene with dialogue and ambient sound.",
    "magi-2.0": "Turn a still scene into a high-resolution moving shot.",
    "mango-v4": "Draw expressive panels and revise them with a reference image.",
    "melon-pro": "Bring a page to life with camera movement and native sound.",
    "minimax-h3": "Animate a still illustration into a short story beat.",
    "minimax-h3-image": "Quickly sketch a new visual take on your story. Text and dialogue may be unreliable; choose Nano Banana or Seedream for lettering.",
    "nano-banana-v3": "Keep recurring characters recognizable across manga panels.",
    "seedance-2.6": "Create cinematic motion from your manga page.",
    "seedance-2.6-flash": "Make a quicker animated take from your manga page.",
    "muse-video-2.0": "Build a moving scene from your manga page.",
    "seedream-5.5": "Build atmospheric scenes with detailed backgrounds.",
    "wan-3.0": "Pair character motion with scene sound.",
}

# Recorded benchmark settings and charges, used for approximate pre-submit estimates.
BENCHMARK_PRICES = {
    "anima-v1": [
        {"audio": None, "gems": 20, "resolution": "1k", "seconds": 0},
    ],
    "cherry-2-pro": [
        {"audio": None, "gems": 1733, "resolution": "720p", "seconds": 5},
    ],
    "flux2-dev": [
        {"audio": None, "gems": 40, "resolution": "1k", "seconds": 0},
    ],
    "gpt-image-2.6-flare": [
        {"audio": None, "gems": 76, "resolution": "2K", "seconds": 0},
    ],
    "lemon-2": [
        {"audio": True, "gems": 1113, "resolution": "720p", "seconds": 5},
    ],
    "magi-2.0": [
        {"audio": None, "gems": 600, "resolution": "1080p", "seconds": 5},
    ],
    "mango-v4": [
        {"audio": None, "gems": 42, "resolution": "2K", "seconds": 0},
    ],
    "melon-pro": [
        {"audio": True, "gems": 604, "resolution": "720p", "seconds": 5},
        {"audio": True, "gems": 1129, "resolution": "720p", "seconds": 10},
        {"audio": False, "gems": 1050, "resolution": "720p", "seconds": 10},
    ],
    "minimax-h3": [
        {"audio": None, "gems": 370, "resolution": "720p", "seconds": 5},
    ],
    "minimax-h3-image": [
        {"audio": None, "gems": 15, "resolution": "2k", "seconds": 0},
    ],
    "nano-banana-v3": [
        {"audio": None, "gems": 76, "resolution": "2K", "seconds": 0},
    ],
    "seedream-5.5": [
        {"audio": None, "gems": 42, "resolution": "2K", "seconds": 0},
    ],
    "wan-3.0": [
        {"audio": True, "gems": 840, "resolution": "720p", "seconds": 5},
    ],
}


def benchmark_fixture(architecture, variant, kind):
    result = fixture(architecture, variant, kind, [variant], reference=architecture != "anima",
                     video=architecture in {"lemon", "cherry"})
    if architecture == "nano_banana_v2":
        result["max_images"] = 14
    if architecture == "lemon":
        result["max_images"] = 50
        result["input_schema"]["properties"]["audio"] = {"type": "boolean", "default": False}
        result["options"]["resolution"] = ["480p", "720p", "1080p"]
        result["input_schema"]["properties"]["resolution"]["enum"] = result["options"]["resolution"]
    if kind == "video":
        result["options"]["duration"].append("8")
    result["options"]["aspect_ratio"].extend(["9:16", "3:4"])
    return result


MOCK_CATALOG = {"architectures": [
    benchmark_fixture(architecture, variant, "image" if index < 7 else "video")
    for index, (architecture, variant) in enumerate(BASE_MODELS)
]}

# Representative live capabilities for the announced variants in isolated tests.
_cherry = next(a for a in MOCK_CATALOG["architectures"] if a["id"] == "cherry")
_cherry["options"].update(resolution=["480p", "720p", "1080p", "4k"],
                          duration=["4", "5", "8", "10", "15", "20", "25", "30"],
                          aspect_ratio=["16:9", "9:16", "1:1"])
_cherry["input_schema"]["properties"]["draft"] = {"type": "boolean"}
_lemon = next(a for a in MOCK_CATALOG["architectures"] if a["id"] == "lemon")
_lemon["options"].update(resolution=["480p", "720p", "1080p", "4k"],
                         duration=[str(n) for n in range(2, 46)],
                         aspect_ratio=["21:9", "16:9", "4:3", "1:1", "3:4", "9:16"])
_seedance = fixture("seedance", "Seedance", "video", ["seedance-2.6", "seedance-2.6-flash"], video=True)
_seedance["options"].update(resolution=["480p", "720p", "1080p", "4k"],
                            duration=["4", "5", "8", "10", "15", "20", "25", "30"],
                            aspect_ratio=["16:9", "9:16", "1:1"])
_seedance["options_by_model"] = {"seedance-2.6": {"resolution": ["720p", "1080p", "4k"]},
                                 "seedance-2.6-flash": {"resolution": ["480p", "720p", "1080p"]}}
_seedance["max_images_by_model"] = {"seedance-2.6": 29, "seedance-2.6-flash": 10}
_muse = fixture("muse_video", "Muse Video 2.0", "video", ["muse-video-2.0"], video=True)
_muse["options"].update(resolution=["720p"], duration=[str(n) for n in range(4, 31)],
                        aspect_ratio=["21:9", "16:9", "4:3", "1:1", "3:4", "9:16"])
_muse["max_images"] = 20
for item in (_cherry, _lemon, _seedance, _muse):
    for field in ("resolution", "duration", "aspect_ratio"):
        item["input_schema"]["properties"][field]["enum"] = item["options"][field]
MOCK_CATALOG["architectures"].extend([_seedance, _muse])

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
            for field in ("resolution", "duration", "aspect_ratio"):
                values = props.get(field, {}).get("enum")
                if values is not None:
                    valid[field] = [v for v in valid.get(field, values) if v in values]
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
            durations = sorted((v for v in valid.get("duration", []) if str(v).isdigit()), key=int)
            if durations:
                defaults["duration"] = next((v for v in durations if int(v) >= 10), durations[-1])
            # Draft renders are a provider feature of these exact variants at 480p.
            draft = variant == "cherry-2-pro" and "draft" in props and "480p" in valid.get("resolution", [])
            models.append({
                "architecture": arch["id"], "model_id": variant, "name": variant.replace("-", " ").title(),
                "type": arch["type"], "description": STRENGTHS.get(variant, "Create an illustration or animation from your story."), "estimates": BENCHMARK_PRICES.get(variant, []),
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
                "supports_draft": draft, "is_new": (arch["id"], variant) in ANNOUNCED_MODELS,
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
            if REQUIRE_USER_API_KEY and not request_key.get() and funding_source.get() != "trial":
                return self.models or []
            try:
                if MOCK:
                    payload = MOCK_CATALOG
                else:
                    with Mage(timeout=15, max_retries=1) as mage:
                        payload = mage.architectures.list()
                normalized = normalize(payload)
                by_key = {(m["architecture"], m["model_id"]): m for m in normalized}
                self.models = [by_key[key] for key in APPROVED_MODELS if key in by_key]
                self.loaded = monotonic()
            except MageError:
                if self.models is None:
                    raise HTTPException(503, "Models are temporarily unavailable. Try again shortly.")
            return self.models


catalog = Catalog()
