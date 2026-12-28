import re

from langdetect import DetectorFactory, LangDetectException, detect_langs

DetectorFactory.seed = 0
LANGUAGES = {
    "en": "English", "hi": "Hindi", "mr": "Marathi", "ne": "Nepali", "bn": "Bengali",
    "ta": "Tamil", "te": "Telugu", "ur": "Urdu", "ja": "Japanese", "ko": "Korean",
    "zh-cn": "Chinese", "zh-tw": "Chinese", "es": "Spanish", "fr": "French",
    "de": "German", "it": "Italian", "pt": "Portuguese", "ar": "Arabic",
    "gu": "Gujarati", "kn": "Kannada", "ml": "Malayalam", "pa": "Punjabi",
    "ru": "Russian", "nl": "Dutch", "pl": "Polish", "uk": "Ukrainian",
}
LANGUAGE_PIN = re.compile(r"^Story language: ([A-Za-z-]+)\.$", re.MULTILINE)
LANGUAGE_NAMES = "|".join(sorted(set(LANGUAGES.values())))
REQUESTED_LANGUAGE = re.compile(
    rf"\b(?:dialogue|speech|captions?|text|lettering|bubbles?|signs?|speak|write|translate)"
    rf"\s+(?:it\s+)?(?:in|into)\s+({LANGUAGE_NAMES})\b"
    rf"|\b(?:in|into)\s+({LANGUAGE_NAMES})[.!?\s]*$", re.IGNORECASE
)


def story_language(instruction, inherited=None):
    requested = REQUESTED_LANGUAGE.search(instruction)
    if requested:
        return (requested.group(1) or requested.group(2)).capitalize()
    if inherited:
        return inherited
    # Closely related Devanagari languages are hard to distinguish in a short fragment.
    # Preserve distinctive Marathi/Nepali words before applying the short Hindi fallback.
    if re.search(r"[ऀ-ॿ]", instruction):
        if re.search(r"(?:^|\s)(?:आहे|आहेत|आणि|माझी|एकदा)(?:\s|[।.!?]|$)", instruction):
            return "Marathi"
        if re.search(r"(?:^|\s)(?:छ|छन्|एउटा|एउटी|मेरो)(?:\s|[।.!?]|$)", instruction):
            return "Nepali"
        if len(instruction.split()) <= 3 or re.search(r"(?:^|\s)(?:है|हैं|एक|में|और)(?:\s|[।.!?]|$)", instruction):
            return "Hindi"
    words = set(re.findall(r"[a-z]+", instruction.lower()))
    if len(words & {"ek", "ladki", "ladka", "kahani", "baarish", "mein", "rahi", "raha", "hai", "hain"}) >= 3:
        return "Hindi"
    try:
        candidates = detect_langs(instruction)
        if candidates and candidates[0].prob >= 0.75:
            code = candidates[0].lang
            if instruction.isascii() and len(instruction.split()) < 3:
                return "English"
            return LANGUAGES.get(code, code)
    except LangDetectException:
        pass
    return "English"


def pin_language(prompt, language):
    return f"{prompt}\nStory language: {language}."


STYLES = {
    "shonen": "Dynamic action, bold expressive lines, and vivid contrasting colors.",
    "cozy": "Gentle everyday atmosphere, delicate lines, and warm pastel tones.",
    "seinen": "Dramatic shadows, intricate inkwork, and a muted, rich color palette under cinematic lighting.",
    "classic": "Traditional monochrome manga, clean linework and screentones.",
}


def manga_prompt(instruction, style=None, refine=False, uploaded=False, language=None):
    monochrome = bool(re.search(r"\b(?:black[ -]and[ -]white|b\s*&\s*w|monochrome|grayscale|greyscale)\b", instruction, re.IGNORECASE))
    palette = (STYLES["classic"] if style == "classic" or monochrome else
               "Use a muted full-color palette with cinematic lighting." if style == "seinen" else
               "Use full-color anime cel shading, atmospheric lighting and a rich palette.")
    language = language or story_language(instruction)
    lettering = f"Write all speech bubbles, captions, signs and sound effects in clean, legible {language}."
    direction = " ".join(filter(None, [palette, STYLES.get(style) if style != "classic" and not monochrome else None, lettering]))
    if refine:
        layout = "original panel layout" if uploaded else "four-panel layout"
        return pin_language(f"{instruction}. Preserve the original characters, composition, and {layout}. Keep the source palette, lighting, ink treatment and lettering style unless the requested change calls for modifying them. {lettering}", language)
    return pin_language("Create an original manga page containing exactly four panels in a 2x2 layout "
            "with clean white gutters. Maintain consistent character design, clothing, and linework. "
            f"Story: {instruction}. {direction}", language)


SCREEN_TEXT = "Write all on-screen text in the pinned story language."


def anime_prompt(instruction, uploaded=False, editing=False, language=None):
    language = language or story_language(instruction)
    if editing:
        return pin_language(f"Refine the supplied anime clip. Preserve its narrative, characters and continuity. {SCREEN_TEXT} Changes: {instruction}", language)
    page = "manga page" if uploaded else "4-panel manga page"
    return pin_language(f"Adapt the supplied {page} into a continuous cinematic 2D anime sequence. "
            "Follow the panels in narrative order. Maintain consistent character design and mood. "
            "Natural motion, smooth camera work. Do NOT show panel borders or white gutters. " + SCREEN_TEXT
            + (f" Direction: {instruction}" if instruction else ""), language)


LEGACY_AUDIO_CUE = "\nInclude natural ambient sound effects and subtle cinematic audio matching the scene, with no narration."


AUDIO_CUE = "\nUse dialogue in the pinned story language only where called for by the story, with natural ambient sound effects. Avoid unrelated voices or narration."


def without_audio_cue(prompt):
    return prompt.removesuffix(AUDIO_CUE).removesuffix(LEGACY_AUDIO_CUE)


def with_audio_cue(prompt, enabled):
    cue = "\nInclude natural ambient sound effects only. No spoken dialogue or narration." if re.search(r"\bno dialogue\b", prompt, re.IGNORECASE) else AUDIO_CUE
    return without_audio_cue(prompt) + (cue if enabled else "")
