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
               "Use full-color anime cel shading. " + STYLES[style] if style in {"shonen", "cozy", "seinen"} else
               "Use full-color anime cel shading, atmospheric lighting and a rich palette.")
    language = language or story_language(instruction)
    lettering = (f"Write any speech bubbles, captions, signs and sound effects in clean, legible {language}. "
                 "Keep dialogue concise and balloons in reading order, clear of faces and important actions. "
                 "Use silent panels where appropriate; do not add text just to fill space.")
    direction = f"{palette} {lettering}"
    if refine:
        return pin_language(f"Apply this change to the supplied manga page: {instruction}. "
            "Preserve everything unrelated to the requested change, including the original panel layout, "
            "panel sizes, reading order, characters and composition. Change layout, framing or viewpoint when explicitly requested. "
            f"Keep the source palette, lighting, ink treatment and lettering style unless the requested change calls for modifying them. {lettering}", language)
    return pin_language("Create an original manga page containing exactly four panels with clean white gutters "
            "and simple, non-overlapping panel boundaries. Choose panel sizes and arrangement to suit the story "
            "and page aspect ratio; an equal grid is optional. Give important moments more space and use smaller "
            "panels for reactions, details or transitions where useful. Keep an unambiguous reading path: "
            "left to right, then downward, unless the story explicitly requests another reading direction. "
            "Each panel advances a distinct action, discovery or reaction with clear cause and effect and one focal action. "
            "Vary framing and viewpoint where useful: establishing views, medium shots, close-ups, profiles or "
            "over-the-shoulder views. Avoid repeating the same composition, but do not force dramatic angles or a fixed shot sequence. "
            "Convey emotion through expressions and body language. Maintain consistent character design, clothing, "
            "proportions and linework, with coherent settings, important props and movement direction. "
            f"Story: {instruction}. {direction}", language)


SCREEN_TEXT = "Write any necessary on-screen text in the pinned story language; do not add text unless requested."


def anime_prompt(instruction, uploaded=False, editing=False, language=None):
    language = language or story_language(instruction)
    if editing:
        return pin_language(f"Refine the supplied anime clip. Preserve its narrative, characters and continuity "
            "and everything unrelated to the requested change, including its visual treatment and shot sequence. "
            f"Change framing or shot sequence only when requested. {SCREEN_TEXT} Changes: {instruction}", language)
    page = "manga page" if uploaded else "4-panel manga page"
    return pin_language(f"Adapt the supplied {page} into a full-frame cinematic 2D anime sequence. "
            "Use the full page as a narrative and visual reference. Follow its intended reading order regardless "
            "of panel sizes or arrangement; do not assume equal quadrants. Preserve the essential story moments "
            "and connect them through clear character actions and reactions, without unrelated events or elaborate extra choreography. "
            "Maintain consistent character designs, proportions, clothing, source palette (including monochrome), "
            "lighting, linework and shading. Animate the depicted actions with expressive faces and scene-appropriate "
            "secondary movement, rather than merely moving the camera over a still page. Keep action compact and readable. "
            "Use restrained camera movement, stationary framing when useful, and motivated cuts between viewpoints. "
            "Fill the frame with the depicted world. Do NOT show the physical page, panel borders, white gutters "
            "or printed speech balloons. " + SCREEN_TEXT
            + (f" Direction: {instruction}" if instruction else ""), language)


LEGACY_AUDIO_CUE = "\nInclude natural ambient sound effects and subtle cinematic audio matching the scene, with no narration."


PREVIOUS_AUDIO_CUE = "\nUse dialogue in the pinned story language only where called for by the story, with natural ambient sound effects. Avoid unrelated voices or narration."
AUDIO_CUE = "\nUse brief dialogue in the pinned story language only where supported by the story, with scene-matched ambient sound effects. Do not read captions or sound-effect lettering aloud. Avoid unrelated voices or narration."
NO_DIALOGUE_CUE = "\nInclude scene-matched ambient sound effects only. No spoken dialogue or narration."
PREVIOUS_NO_DIALOGUE_CUE = "\nInclude natural ambient sound effects only. No spoken dialogue or narration."


def without_audio_cue(prompt):
    for cue in (AUDIO_CUE, NO_DIALOGUE_CUE, PREVIOUS_AUDIO_CUE, PREVIOUS_NO_DIALOGUE_CUE, LEGACY_AUDIO_CUE):
        prompt = prompt.removesuffix(cue)
    return prompt


def with_audio_cue(prompt, enabled):
    prompt = without_audio_cue(prompt)
    cue = NO_DIALOGUE_CUE if re.search(r"\bno (?:spoken )?dialogue\b", prompt, re.IGNORECASE) else AUDIO_CUE
    return prompt + (cue if enabled else "")
