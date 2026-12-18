STYLES = {
    "shonen": "Dynamic action, bold expressive ink, energetic motion.",
    "cozy": "Gentle everyday atmosphere, delicate lines, quiet emotion.",
    "seinen": "Dramatic shadows, intricate inkwork, grounded atmosphere.",
    "classic": "Traditional monochrome manga, clean linework and screentones.",
}


def manga_prompt(instruction, style=None, refine=False, uploaded=False):
    if refine:
        layout = "original panel layout" if uploaded else "four-panel layout"
        return f"{instruction}. Preserve the original characters, composition, and {layout}."
    return ("Create an original black-and-white manga page containing exactly four panels in a 2x2 layout "
            "with clean white gutters. Maintain consistent character design, clothing, and linework. "
            f"Story: {instruction}" + (f" Style: {STYLES[style]}" if style else ""))


def anime_prompt(instruction, uploaded=False, editing=False):
    if editing:
        return f"Refine the supplied anime clip. Preserve its narrative, characters and continuity. Changes: {instruction}"
    page = "manga page" if uploaded else "4-panel manga page"
    return (f"Adapt the supplied {page} into a continuous cinematic 2D anime sequence. "
            "Follow the panels in narrative order. Maintain consistent character design and mood. "
            "Natural motion, smooth camera work. Do NOT show panel borders or white gutters."
            + (f" Direction: {instruction}" if instruction else ""))


AUDIO_CUE = "\nInclude natural ambient sound effects and subtle cinematic audio matching the scene, with no narration."


def without_audio_cue(prompt):
    return prompt.removesuffix(AUDIO_CUE)


def with_audio_cue(prompt, enabled):
    return without_audio_cue(prompt) + (AUDIO_CUE if enabled else "")
