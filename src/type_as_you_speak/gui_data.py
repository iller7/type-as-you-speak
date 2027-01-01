# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""GUI data tables and the pure helpers over them: spin-box ranges, the
model-size slider ranks, the language picker entries, and the per-field
hover tips (TIPS). No Qt widgets here — the window (gui_settings) reads
these through this module so tests can patch ``gui.gui_data.<name>``."""

import re

from . import config, setup

# Spin-box ranges (key -> (min, max, single-step)).
_SPIN_INT = {
    "cpu_threads": (1, 32, 1),
    "type_ms": (1, 50, 1),
    "duck_volume_pct": (0, 100, 1),
    "duck_ramp_ms": (0, 5000, 50),
    "no_repeat_ngram_size": (0, 5, 1),
}
_SPIN_FLOAT = {
    "commit_lag_s": (0.1, 5.0, 0.1),
    "transcribe_every_s": (0.3, 3.0, 0.1),
    "silence_timeout_s": (0.0, 600.0, 5.0),
}

# Model slider: the standard models, smallest → largest, as notches.
# Column 0 is the English-only name (used only when the language is
# explicitly English — #1081), column 1 the multilingual name. large-v3-turbo / large-v3 have no .en
# twin, so both columns agree. Picking a non-English language flips the
# current notch to its twin automatically — same size class, right language.
MODEL_RANKS = [
    ("tiny.en", "tiny"),
    ("base.en", "base"),
    ("small.en", "small"),
    ("medium.en", "medium"),
    ("large-v3-turbo", "large-v3-turbo"),
    ("large-v3", "large-v3"),
]


def _rank_of(model: str) -> int | None:
    """Slider position for a model name (either language variant)."""
    m = str(model).strip()
    for i, (en, ml) in enumerate(MODEL_RANKS):
        if m in (en, ml):
            return i
    return None


def _model_name_at(rank: int, lang: str) -> str:
    en, ml = MODEL_RANKS[rank]
    # #1081's settled decision: "Auto-detect" must pick a model that can
    # actually detect — the .en variants detect nothing but English — so
    # auto (and unset) pick the multilingual twin; only an explicit
    # English picks the English-only variant.
    return en if lang == "en" else ml


def _model_size(name: str) -> str:
    """Approximate download size for a model name (the multilingual twins
    are the same order as their .en siblings)."""
    for n, size, _note in setup.MODELS:
        if n == name:
            return size
    twin = next((en for en, ml in MODEL_RANKS if ml == name), None)
    if twin:
        for n, size, _note in setup.MODELS:
            if n == twin:
                return "≈" + size
    return ""


def _model_note(name: str) -> str:
    """The model's own short note (setup.MODELS' third column — the fact's
    home, the same list _model_size reads), "" when unknown. The journey
    row's pitch clause reads this instead of a hardcoded pitch (#1083 QA
    walk: large-v3 was pitched with small.en's "everyday balance"). The
    multilingual twins share the .en note — the family's quality story."""
    for n, _size, note in setup.MODELS:
        if n == name:
            return note
    twin = next((en for en, ml in MODEL_RANKS if ml == name), None)
    if twin:
        for n, _size, note in setup.MODELS:
            if n == twin:
                return note
    return ""


# ---- granite + parakeet + cohere (issue #274 step 5, #288, #690): the
# engine modules own the truth; these helpers read it lazily so the window
# builds the engine rows without the extra's heavy deps ever loading (all
# three engine modules import numpy only).
def _granite_sizes() -> dict:
    from . import granite_asr

    return dict(granite_asr.GRANITE_SIZES)


def _granite_size(name: str) -> str:
    """Approximate download size for a granite model name ("" when unknown)."""
    from . import granite_asr

    info = granite_asr.GRANITE_INFO.get(str(name).strip().lower())
    return info[0] if info else ""


def _parakeet_sizes() -> dict:
    from . import parakeet_asr

    return dict(parakeet_asr.PARAKEET_MODELS)


def _parakeet_size(name: str) -> str:
    """Approximate download size for a parakeet model name ("" when unknown)."""
    from . import parakeet_asr

    info = parakeet_asr.PARAKEET_INFO.get(str(name).strip().lower())
    return info[0] if info else ""


def _cohere_sizes() -> dict:
    from . import cohere_asr

    return dict(cohere_asr.COHERE_MODELS)


def _cohere_size(name: str) -> str:
    """Approximate download size for a cohere model name ("" when unknown)."""
    from . import cohere_asr

    info = cohere_asr.COHERE_INFO.get(str(name).strip().lower())
    return info[0] if info else ""


def _model_picker_sizes(key: str) -> list[str] | None:
    """The model-picker family's closed bare-name vocabulary (#1083 QA walk
    #3): the engines that ship official weights users choose between —
    cohere's two, granite's and parakeet's one — close the bare-name set;
    the owner/repo escape stays open for all three. Whisper's model_name is
    NOT in the family: any faster-whisper Hub name is legitimate, so the
    Download/Verify path surfaces one that does not exist instead. One home
    for the fact the picker branches and the validation layer read, so the
    checked set and the loaded set cannot drift."""
    getters = {
        "cohere_model": _cohere_sizes,
        "granite_model": _granite_sizes,
        "parakeet_model": _parakeet_sizes,
    }
    getter = getters.get(key)
    return list(getter()) if getter is not None else None


def _model_picker_notch(key: str, name: str) -> int:
    """The picker's notch for a loaded name: the family vocabulary's index
    (case-insensitive — the load path lower-cases the bare name), -1 when
    the bare name sits outside it (#1088). The one membership test the
    picker branches and the validation layer's family check share, so the
    honoured set and the called-out set cannot drift."""
    vocab = _model_picker_sizes(key)
    if vocab is None:
        return -1
    lowered = name.strip().lower()
    return vocab.index(lowered) if lowered in vocab else -1


def _model_picker_is_repo(name: str) -> bool:
    """The family's open escape (#1088): a full owner/repo Hub id is
    legitimate for every member, so it is never a fallback."""
    return "/" in name


def _value_problem(
    key: str, fragment: str, reason: str, valid: str, line_key: str | None = None
) -> dict:
    """The one problem dict the GUI callout renderer reads, from either
    feed — the validation layer's and the late raisers' alike: which row,
    the config line the value was read from, what the file said, why it
    cannot be honoured, and what could be instead. Every raiser builds
    through here, so the shape the renderer reads cannot drift per raiser
    (#1080's one-layer rule). ``line_key`` separates the row's name from
    the key the value was read from — the language row is a per-engine
    view (whisper's value lives under ``language``, cohere's under
    ``cohere_language``)."""
    return {
        "key": key,
        "line": config._line_of_key(config.user_config_path(), line_key or key),
        "fragment": fragment,
        "reason": reason,
        "valid": valid,
    }


def stopped_device_tail(dev: str, cpu: str | None) -> str:
    """The stopped line's device tail: the CPU model, appended only when
    the configured device is explicitly cpu. Under auto the resolved
    device is not known until the session runs, so a tail there would
    pair the CPU model with a device that may resolve to the GPU (#1149).
    One declaration for both surfaces that render the stopped line — the
    Monitor's status bar and the tray's tooltip."""
    return f" - {cpu}" if cpu and dev == "cpu" else ""


# Language picker entries: (code stored in config, native name, flag).
# All 99 languages the Whisper models support: "auto" first, then English,
# then the remaining 98 in alphabetical order by code. The code is what the
# model expects — e.g. Hebrew is "iw", not the ISO alias "he".
LANGUAGES = [
    ("auto", "Auto-detect", "🌐"),
    ("en", "English", "🇬🇧"),
    ("af", "Afrikaans", "🇿🇦"),
    ("am", "አማርኛ", "🇪🇹"),
    ("ar", "العربية", "🇸🇦"),
    ("as", "অসমীয়া", "🇮🇳"),
    ("az", "Azərbaycan dili", "🇦🇿"),
    ("ba", "Башҡорт теле", "🇷🇺"),
    ("be", "Беларуская", "🇧🇾"),
    ("bg", "Български", "🇧🇬"),
    ("bn", "বাংলা", "🇧🇩"),
    ("bo", "བོད་སྐད", "🇨🇳"),
    ("br", "Brezhoneg", "🇫🇷"),
    ("bs", "Босански", "🇧🇦"),
    ("ca", "Català", "🇦🇩"),
    ("cs", "Čeština", "🇨🇿"),
    ("cy", "Cymraeg", "🏴\U000e0067\U000e0062\U000e0077\U000e006c\U000e0073\U000e007f"),
    ("da", "Dansk", "🇩🇰"),
    ("de", "Deutsch", "🇩🇪"),
    ("el", "Ελληνικά", "🇬🇷"),
    ("es", "Español", "🇪🇸"),
    ("et", "Eesti", "🇪🇪"),
    ("eu", "Euskara", "🇪🇺"),
    ("fa", "فارسی", "🇮🇷"),
    ("fi", "Suomi", "🇫🇮"),
    ("fo", "Føroyskt", "🇫🇴"),
    ("fr", "Français", "🇫🇷"),
    ("gl", "Galego", "🇬🇱"),
    ("gu", "ગુજરાતી", "🇮🇳"),
    ("ha", "Hausa", "🇳🇬"),
    ("haw", "ʻŌlelo Hawaiʻi", "🇺🇸"),
    ("hi", "हिन्दी", "🇮🇳"),
    ("hr", "Hrvatski", "🇭🇷"),
    ("ht", "Kreyòl ayisyen", "🇭🇹"),
    ("hu", "Magyar", "🇭🇺"),
    ("hy", "Հայերեն", "🇦🇲"),
    ("id", "Bahasa Indonesia", "🇮🇩"),
    ("is", "Íslenska", "🇮🇸"),
    ("it", "Italiano", "🇮🇹"),
    ("iw", "עברית", "🇮🇱"),
    ("ja", "日本語", "🇯🇵"),
    ("jw", "Basa Jawa", "🇮🇩"),
    ("ka", "ქართული", "🇬🇲"),
    ("kk", "Қазақ тілі", "🇰🇿"),
    ("km", "ខ្មែរ", "🇰🇭"),
    ("kn", "ಕನ್ನಡ", "🇮🇳"),
    ("ko", "한국어", "🇰🇷"),
    ("la", "Latina", "🏛️"),
    ("lb", "Lëtzebuergesch", "🇱🇺"),
    ("ln", "Lingála", "🇨🇩"),
    ("lo", "ລາວ", "🇱🇦"),
    ("lt", "Lietuvių", "🇱🇹"),
    ("lv", "Latviešu", "🇱🇻"),
    ("mg", "Malagasy", "🇲🇬"),
    ("mi", "Māori", "🇳🇿"),
    ("mk", "Македонски", "🇲🇰"),
    ("ml", "മലയാളം", "🇮🇳"),
    ("mn", "Монгол", "🇲🇳"),
    ("mr", "मराठी", "🇮🇳"),
    ("ms", "Bahasa Melayu", "🇲🇾"),
    ("mt", "Malti", "🇲🇹"),
    ("my", "မြန်မာ", "🇲🇲"),
    ("ne", "नेपाली", "🇳🇵"),
    ("nl", "Nederlands", "🇳🇱"),
    ("nn", "Norsk nynorsk", "🇳🇴"),
    ("no", "Norsk", "🇳🇴"),
    ("oc", "Occitan", "🇫🇷"),
    ("pa", "ਪੰਜਾਬੀ", "🇮🇳"),
    ("pl", "Polski", "🇵🇱"),
    ("ps", "پښتو", "🇦🇫"),
    ("pt", "Português", "🇵🇹"),
    ("ro", "Română", "🇷🇴"),
    ("ru", "Русский", "🇷🇺"),
    ("sa", "संस्कृतम्", "🌍"),
    ("sd", "سنڌي", "🇵🇰"),
    ("si", "සිංහල", "🇱🇰"),
    ("sk", "Slovenčina", "🇸🇰"),
    ("sl", "Slovenščina", "🇸🇮"),
    ("sn", "ChiShona", "🇿🇼"),
    ("so", "Soomaali", "🇸🇴"),
    ("sq", "Shqip", "🇦🇱"),
    ("sr", "Srpski", "🇷🇸"),
    ("su", "Basa Sunda", "🇮🇩"),
    ("sv", "Svenska", "🇸🇪"),
    ("sw", "Kiswahili", "🇰🇪"),
    ("ta", "தமிழ்", "🇮🇳"),
    ("te", "తెలుగు", "🇮🇳"),
    ("tg", "Тоҷикӣ", "🇹🇯"),
    ("th", "ไทย", "🇹🇭"),
    ("tk", "Türkmen dili", "🇹🇲"),
    ("tl", "Filipino", "🇵🇭"),
    ("tr", "Türkçe", "🇹🇷"),
    ("tt", "Татарча", "🇷🇺"),
    ("uk", "Українська", "🇺🇦"),
    ("ur", "اردو", "🇵🇰"),
    ("uz", "Oʻzbekcha", "🇺🇿"),
    ("vi", "Tiếng Việt", "🇻🇳"),
    ("yi", "ייִדיש", "🌍"),
    ("yo", "Yorùbá", "🇳🇬"),
    ("zh", "中文", "🇨🇳"),
]


def lang_item(code: str, native: str, flag: str) -> str:
    """The one display form of a language entry ("🌐 Auto-detect" or
    "flag Native (code)"). The combo builder and both lookups call this,
    so the formatting cannot drift between the surfaces that show or
    parse a language."""
    return "🌐 Auto-detect" if code == "auto" else f"{flag} {native} ({code})"


def lang_entries(only: frozenset | None = None) -> list:
    """The LANGUAGES rows for a combo: all of them, or just `only` plus
    the auto-detect row. The per-engine matrix (whisper: all; cohere: the
    codes its API accepts; granite/parakeet: auto only) filters through
    here so every caller builds the rows the same way."""
    if only is None:
        return list(LANGUAGES)
    return [e for e in LANGUAGES if e[0] == "auto" or e[0] in only]


def _lang_display(code: str) -> str | None:
    for c, native, flag in LANGUAGES:
        if c == code:
            return lang_item(c, native, flag)
    return None


def _lang_code(text: str) -> str:
    t = text.strip()
    for c, native, flag in LANGUAGES:
        if t == lang_item(c, native, flag):
            return c
    m = re.search(r"\(([a-z]{2,3})\)\s*$", t)
    return m.group(1) if m else (t or "auto")


# Hover explanations for every field. Plain English first; the technical
# detail (if any) comes after the first sentence. Also shown in the window's
# Help panel as you hover or Tab to the field (context-sensitive help).
TIPS = {
    "history_filter": (
        "Type words to show only the saved entries that contain "
        "them. The list re-reads the store whenever this tab is "
        "shown, so new dictations appear without a refresh button."
    ),
    "engine": (
        "The speech-recognition component that listens while you "
        "dictate: it turns microphone audio into text. The picker "
        "chooses which engine listens; the rest of this tab "
        "configures it."
    ),
    "engine_whisper": (
        "Whisper - the default engine, and the one that "
        "needs nothing extra. Compact models (tiny to "
        "large-v3) run efficiently on CPU, you choose the "
        "spoken language, and hotwords plus decode-stability "
        "knobs tune recognition to your vocabulary. The "
        "dedicated options - Granite Speech, Parakeet and "
        "Cohere Transcribe - are the accuracy picks."
    ),
    "engine_granite": (
        "Granite Speech - the accuracy pick: a dedicated "
        "speech-recognition engine that makes far fewer "
        "errors than the compact whisper model on our "
        "measured fixtures. Built-in language detection, "
        "native punctuation and capitalisation, seven "
        "languages. Runs on the torch/transformers/"
        "torchaudio chain - the [granite] extra the Install "
        "system tools button installs for you."
    ),
    "engine_parakeet": (
        "Parakeet TDT - the multilingual accuracy pick: a "
        "dedicated speech-recognition engine that matches "
        "Granite Speech's measured accuracy on our fixtures "
        "and covers 25 European languages instead of seven. "
        "Built-in language detection, native punctuation. "
        "Runs on the same torch/transformers/torchaudio "
        "chain - the [parakeet] extra the Install system tools "
        "button installs for you."
    ),
    "engine_cohere": (
        "Cohere Transcribe - the quiet-room pick: a dedicated "
        "speech-recognition engine that stays quiet on silence "
        "and noise where the older models write text nobody "
        "said, with word-level timestamps, punctuation and 14 "
        "languages. Built-in language detection. Runs on the "
        "same torch/transformers/torchaudio chain - the "
        "[cohere] extra the Install system tools button "
        "installs for you."
    ),
    "install_tools": (
        "Granite Speech, Parakeet and Cohere Transcribe run "
        "on torch + transformers + torchaudio - one shared "
        "chain, the [granite]/[parakeet]/[cohere] extra. The "
        "core install leaves "
        "it out so whisper users never carry it. This "
        "button uses uv for distro packages and installs the wheels your Device choice "
        "needs - CPU: ≈1.3 GB CPU-only; GPU: ≈5.5 GB "
        "GPU-capable (Auto takes the CPU chain when no "
        "NVIDIA card is present). Switch Device to GPU "
        "after a CPU install? Press again - it brings the "
        "GPU torch in. Whisper needs none of it. The CUDA "
        "runtime ships inside these wheels - a system CUDA "
        "install neither provides nor replaces it."
    ),
    "granite_model": (
        "The model to download and run. The engine runs the "
        "470m CTC release; IBM's other granite-speech models "
        "use architectures this engine does not load."
    ),
    "parakeet_model": (
        "The model to download and run. The engine runs the "
        "0.6b-v3 TDT release - 25 European languages, "
        "CC-BY-4.0 weights; a full owner/repo Hub id also "
        "works for advanced use."
    ),
    "cohere_model": (
        "The model to download and run. Slide between the "
        "450M nano (the quick, light weight) and the 2B "
        "Transcribe 2 (the heavier accuracy weight) - both "
        "official Apache 2.0 releases; a full owner/repo Hub "
        "id also works for advanced use (set cohere_model "
        "in the config file)."
    ),
    "model_name": (
        "How big (and accurate) the speech-recognition model is. "
        "Slide right for better accuracy - bigger models are slower "
        "and use more memory. Auto-detect - and every language but "
        "English - means the multilingual model of that size, so "
        "you're covered; choosing English picks the English-only "
        "variant. Granite Speech and Parakeet "
        "each have a single supported size, shown as text; "
        "Cohere Transcribe slides between its nano and 2B "
        "weights."
    ),
    "device": (
        "Where the thinking happens. Auto picks the best option: your "
        "graphics card (GPU) if it can hold the model, otherwise the main "
        "processor (CPU). The GPU is faster; the CPU is calmer on the "
        "battery and doesn't compete with other GPU work."
    ),
    "device_rocm": (
        "Support for AMD graphics cards. Not available on this "
        "machine - the installed build is for NVIDIA (CUDA) cards. "
        "For an AMD GPU you'd need CTranslate2's ROCm build."
    ),
    "input_device": (
        'The microphone dictation listens to. "Default" follows your '
        "system's default capture source; pick a named source to pin a "
        "specific mic (a webcam, a headset, …). tays devices lists the "
        "sources, and DICTATE_INPUT overrides the choice for one run. "
        "A name the audio server no longer knows warns at the next "
        "session start and falls back to the default."
    ),
    "language": (
        "The language you'll be speaking. Whisper only: Granite Speech "
        "and Parakeet detect the language themselves, so there is "
        "nothing to select here. Setting it makes recognition "
        "more accurate and a bit faster. If it's not English, avoid the "
        ".en models - they understand English only (the list will mark "
        "them, and can switch to the matching all-language model)."
    ),
    "diagnostics": (
        "Writes the diagnostic log family - session, system lifecycle, "
        "tray, monitor, pill and model-download lines: states and counts, "
        "never dictated text. Turn off for zero diagnostic output: "
        "notifications and on-screen surfaces are unaffected, but a "
        "problem then leaves no trace to diagnose. Save, then "
        "stop/restart dictation to apply."
    ),
    "bug_report": (
        "Opens a bug report you review before it is sent - nothing is "
        "filed until you submit it. It saves your diagnostics to a file, "
        "copies them to the clipboard, and opens this project's GitHub bug "
        "form with your environment already filled in. Describe the "
        "problem in the form, paste the diagnostics (already on your "
        "clipboard) into its 'Sanitised diagnostics' box, and submit. The "
        "diagnostics are product-generated facts - states and counts, "
        "never dictated text, audio or hotwords."
    ),
    "input_fix": (
        "Checks what the first dictation needs - mic capture, audio tools, "
        "the typing input stack (ydotool's client and daemon, the scoped "
        "/dev/uinput permissions), clipboard fallback and notifications - "
        "the same report tays setup prints. When the typing stack is "
        "incomplete, the guided fix runs from here: every command is shown "
        "before it runs, and nothing is applied without your approval. "
        "Steps that change the system run with sudo and may ask for your "
        "password. Declining leaves the system exactly as it was, with "
        "dictation on its clipboard fallback."
    ),
    "strict_offline": (
        "Block direct Internet access during dictation and "
        "require models you already downloaded. Model downloads "
        "remain available here and during setup. No cloud "
        "dictation service currently exists. Save, then "
        "stop/restart dictation to apply."
    ),
    "cpu_threads": (
        "How many CPU cores the model may use while thinking. More "
        "cores = faster, but a bigger short CPU spike. Leave it at "
        "the default unless transcription feels slow."
    ),
    "type_ms": (
        "How quickly words are typed into your window (milliseconds "
        "per key). The default of 10 suits most apps; if letters "
        "still drop or double, raise it further - 15 to 20 is a good "
        "test range."
    ),
    "commit_lag_s": (
        "How long a word waits before it's typed. This little "
        "pause is what lets it phrase things with the full "
        "sentence in mind, so words land and then never change - "
        "the Mac-like feel. Lower = snappier, higher = more "
        "polished. Whisper and Parakeet keep a 2.5 s minimum "
        "(below it their word timing flip-flops); Granite can "
        "go lower."
    ),
    "transcribe_every_s": (
        "How often it re-listens to what you've just said "
        "while you keep talking, so it can adjust the "
        "wording as the sentence grows."
    ),
    "silence_timeout_s": (
        "If you stop talking for this long, dictation ends "
        "on its own: the microphone is released and the "
        "volume is brought back. A short pause inside a "
        "paragraph is fine - the count restarts every time "
        "it hears you. 0 = it never ends on its own; it "
        "waits for the key."
    ),
    "duck_volume_pct": (
        "How quiet the music and other sound get while you're "
        "talking, as a percentage of the original volume: 100 = "
        "don't touch it, 50 = half as loud, 0 = completely off. "
        "(This quiet-down is called 'ducking'.)"
    ),
    "duck_ramp_ms": (
        "How gently the background sound fades down and back up, "
        "in milliseconds. Larger = smoother and less noticeable."
    ),
    "no_repeat_ngram_size": (
        "A safety switch that stops the model repeating "
        "itself when the GPU is overloaded. Leave it on "
        "(2); 0 turns it off."
    ),
    "replace_at_end": (
        "Words are typed as you speak. When dictation ends, "
        "the app can silently replace the dictated text with "
        "the final version - the one with punctuation and "
        "clean-up applied. Only the text this session typed is "
        "replaced; anything already in the window is never "
        "touched, and the window is checked first. If the "
        "check cannot run, nothing changes and the final text "
        "stays in the capture panel. Off = the words stay "
        "exactly as typed."
    ),
    "copy_on_end": (
        "When dictation ends, copy the final text to the "
        "clipboard as well - and it stays there; it is never "
        "restored afterwards. On by default: the clipboard "
        "carries the final transcript at session end, even "
        "when no text box had focus. With this off, the "
        "pill opens with the transcript instead, so the "
        "text is never silently nowhere. The switch lives "
        "in Settings, Typing/Stability tab, in the When "
        "dictation ends group."
    ),
    "condition_on_previous_text": (
        "Let the model use your earlier words as "
        "context. Off is safer: it stops the model "
        "re-typing a phrase it already gave you."
    ),
    "hotwords": (
        "Words the app keeps getting wrong - names, products, "
        "jargon. One per line; commas and semicolons separate "
        "entries and cannot appear inside one. Keep it short: "
        "every entry nudges the model a little, so a very long list "
        "can backfire."
    ),
    "hotwords_file": (
        "A text file that holds the hotwords list, so it's easy "
        "to share or keep out of the settings file. Edit the box "
        "above and Save writes it there."
    ),
    "hallucination_tails": (
        "Nonsense phrases the model sometimes adds at the "
        "end of a sentence when you pause - like 'thanks "
        "for watching' or 'see you next time'. Add any you "
        "see, one per line, and they'll be stripped before "
        "they're typed."
    ),
    "hallucination_tails_file": (
        "A text file that holds the tails list, so "
        "it's easy to share or keep out of the "
        "settings file. Edit the box above and Save "
        "writes it there."
    ),
    "cleanup_text": (
        "Runs a local tidy-up pass over what you dictated before "
        "it's typed: drops filler words ('um', 'uh') and fixes "
        "clear self-corrections ('the red one - I mean the blue "
        "one', 'never mind that'). Rules only - no model, no "
        "network - and it works with every engine. On by "
        "default."
    ),
    "cleanup_fillers": (
        "Words to drop when they stand on their own - 'um', "
        "'uh', 'erm'. One per line. Matching is word-boundary "
        "based, so 'uh-oh' and 'dumb' are left alone."
    ),
    "cleanup_fillers_file": (
        "A text file that holds the fillers list, so "
        "it's easy to share or keep out of the settings "
        "file. Edit the box above and Save writes it "
        "there."
    ),
    "cleanup_rules": (
        "Extra self-correction rules, one per line. "
        "'drop-after: the bold' drops the phrase and everything "
        "after it - 'let's go the bold part' becomes 'let's go'. "
        "'keep-after: I mean' keeps only what comes after it - "
        "'the red one, I mean the blue' becomes 'the blue'. The "
        "built-in corrections always apply - 'I mean' only with "
        "a dash, 'never mind' drops the retraction."
    ),
    "cleanup_rules_file": (
        "A text file that holds the cleanup rules, so it's "
        "easy to share or keep out of the settings file. "
        "Edit the box above and Save writes it there."
    ),
    "cleanup_model": (
        "An optional second stage: at session end a small "
        "local model rewrites the transcript one last time - "
        "grammar, punctuation, capitalisation, never content. "
        "Live typing is untouched; the pass runs after your "
        "last word and delivers the result. The model is not "
        "bundled: the Download button on this row fetches it "
        "(about 1 GB; the one-time conversion needs the torch "
        "toolchain). English only for now. A rewrite would be "
        "adopted only when it passes validation - anything "
        "else keeps your transcript untouched."
    ),
    "replacements": (
        "Words or phrases to always write a certain way - one "
        "'from => to' substitution per line, e.g. 'teh => the' "
        "turns 'I saw teh cat' into 'I saw the cat'. Hotwords "
        "help the app hear you; replacements fix the text "
        "afterwards (spellings, preferred wordings, jargon, "
        "names). Matching ignores case and honours word "
        "boundaries; the longest phrase applies first. An empty "
        "right-hand side removes the phrase."
    ),
    "replacements_file": (
        "A text file that holds the replacements list, so "
        "it's easy to share or keep out of the settings "
        "file. Edit the box above and Save writes it "
        "there."
    ),
    "voice_commands": (
        "Speak an editing command as a whole utterance - "
        "'paste', 'undo that', 'select all' - and the app "
        "sends the matching keystrokes instead of typing "
        "the words. Only an exact match fires: a command "
        "phrase inside a sentence stays dictation. "
        "Matching happens entirely on this computer."
    ),
    "voice_commands_file": (
        "A text file that holds extra or custom voice "
        "commands - one 'phrase => key combo' per line, "
        "like 'save document => ctrl+s'. Entries there add "
        "to the built-in commands or override them. Point "
        "the box at your file; the app reads it at the "
        "next session."
    ),
    "transcript_history": (
        "Keep a history of what you dictated, on this computer "
        "only. Each session's final text is saved to a plain-text "
        "file you own - never audio, never which app received "
        "it, and nothing leaves your machine. On by default; "
        "turn this off to store nothing. Review the "
        "entries below, delete any of them or everything, and "
        "remember the file itself can be inspected or removed "
        "like any other file."
    ),
    "history_retention": (
        "How long the history is kept before older entries are "
        "deleted automatically: off keeps everything, 7 days or "
        "30 days drop the older ones. Purging happens the next "
        "time the history is written or opened - no timer and "
        "no background process ever touches it."
    ),
    "resident_engine": (
        "Keep the engine warm between sessions: a holder "
        "process loads the model once and serves each session over "
        "a local socket, so the next dictation starts faster. "
        "Linux only; every engine is supported; when the holder is "
        "cold the session loads the model itself exactly as before."
    ),
    "appearance": (
        "Choose the app's colours independently of your desktop. "
        "Dictation Default - the designed look the app ships with - "
        "matches your desktop's light or dark setting "
        "and tracks it live; Light and Dark are the product's identity "
        "palettes, and the entries after them are curated themes - each "
        "fixes the look whatever your desktop is set to. It colours every "
        "surface that shares the app's palette - the dictation card, the "
        "pill, the Monitor's tabs and History. Picking an entry applies it "
        "right away; the choice saves on its own."
    ),
    "pill_mode": (
        "Show the floating dictation pill in its own window: "
        "session phase, the shared waveform and the full "
        "transcript, with a row of Copy, Start/Stop, Cancel and Clear. "
        "This checkbox is the switch - checked means the pill is up: "
        "checking opens it right away, clearing hides it, and the "
        "choice saves on its own. A dictation opens it while checked - "
        "unless the Monitor is open, whose Live tab already renders the "
        "same surface; the Show Pill button (or tays pill) is the "
        "switch's immediate hand and leaves it checked. It stays up "
        "between dictations. Its close (the window's ✕, right-click Quit too) asks "
        "how to close: just this time - the pill goes down while the "
        "box stays checked, and the next dictation opens it again - or "
        "off, which clears this setting; closing snaps it to a screen "
        "edge. Double-clicking the waveform or the status line "
        "toggles dictation; the window carries the desktop's own "
        "title bar, which moves it. On Wayland it cannot stay above "
        "other windows - stacking is the compositor's decision."
    ),
    "pill_toggle": (
        "Show Pill opens the floating dictation pill by hand - the "
        "same window a dictation opens when the setting is on - and "
        "becomes Hide Pill while the pill is up, however it got "
        "there. The button and the Desktop checkbox are one switch "
        "(#1046): showing checks the setting, hiding clears it, and "
        "both save on their own. Hiding saves the pill's position as "
        "any close does; a dictation opens it again while the setting "
        "is on."
    ),
    "tray_visible": (
        "Keep an icon in your desktop's system tray - grey when "
        "stopped, red while dictating, with a one-line status "
        "tooltip refreshed once a second. Left-click starts or "
        "stops dictation; starting also opens the Monitor window, "
        "and stopping leaves it as it is so the transcript stays "
        "in view. Right-click offers Start/Stop, Cancel while a "
        "session runs, Monitor, Settings and Quit. Turned on, it "
        "also appears automatically at login. It's a UI surface, "
        "not an engine setting: saving applies it right away, "
        "starting or stopping the icon. On KDE the panel applet "
        "already provides it, so you can turn this off there."
    ),
    "dictation_key": (
        "The key combo that runs tays toggle - press once to "
        "start dictating, again to stop. Click the box and press "
        "the combo (at least one modifier: Ctrl, Shift, Alt or "
        "Super - a bare key would fire while typing). To remove "
        "a recorded combo, click the × inside the box (no key "
        "clears it - Backspace and friends would be recorded) "
        "and Save. On Save "
        "the app binds it on XFCE, Sway and Hyprland right "
        "away; on KDE and GNOME it shows the desktop's own "
        "steps, personalised with your combo. It's desktop "
        "chrome, remembered in monitor.conf - not the engine's "
        "config file."
    ),
    # The Monitor tab's own views and buttons (not config fields): the same
    # context-help stream covers them, so their plain-English tips live here
    # too.
    "waveform": (
        "A live picture of your voice while you speak - the taller "
        "the bar, the louder you're being. It shows volume only, "
        "never the audio itself, and the bars rest a few seconds "
        "after you stop. A double click on it toggles dictation - "
        "start or stop without reaching for a button."
    ),
    "status_line": (
        "The session's phase - idle, preparing, ready, listening, "
        "processing. A double click on this line (or on the waveform "
        "above it) toggles dictation."
    ),
    "transcript": (
        "The words you've dictated so far - text the app has "
        "already committed. It stays here after the session ends "
        "so you can Copy it; nothing leaves your machine."
    ),
    "copy": (
        "Copies the transcript text above to your clipboard, so you can "
        "paste it anywhere. The status line confirms the copy; nothing "
        "is copied automatically."
    ),
    "pin": (
        "Keeps this window above your other windows, so the transcript "
        "stays in view while you work. Click it again to let the window "
        "go."
    ),
    "pin_wayland": (
        "Keeps this window above your other windows. On Wayland - "
        "the modern display protocol - the desktop, not the app, "
        "decides which window stays on top, so this button can't "
        "do it here."
    ),
    "keep_above": (
        "KDE keeps this window on top itself - the app cannot force it "
        "there, and does not try. Checking this box records that you "
        "want the Monitor above your other windows; two desktop-side "
        "paths do the pinning, on X11 and Wayland alike: - right-click "
        "the window's title bar and choose 'Keep Above Others' "
        "(current Plasma puts it in the window's menu itself; older "
        "releases hide it under 'More Actions' or 'Window menu'); - to "
        "keep it on top across sessions, open System Settings, Window "
        "Management, Window Rules, choose 'New...', then 'Detect Window "
        "Properties' and click this window, and under 'Arrangement & "
        "Access' set 'Keep above other windows' to 'Force' and 'Yes'."
    ),
    "first_run_guidance": (
        "The highlighted row is your first-run guide: it names the "
        "one thing to do next — install the engine's system tools, "
        "download your model, or press Start — and it follows you "
        "through the journey. Once you are no longer blocked it "
        "steps aside, and the Help panel's step guide keeps your "
        "place."
    ),
    # #1025: the shared bar's save state and session buttons, the bottom
    # row's controls and the download family — every control streams, the
    # scan test pins it. Plain words: the Reset tip answers the
    # maintainer's "Reset vs Revert" question in the words of the row
    # that exists now (Revert left with auto-save, #1026).
    "save_state": (
        'Where your settings stand: "All changes saved" - everything '
        'is on disk; "Unsaved changes" - an edit is settling and '
        'writes in a moment; "Not saved" - a write is gated (for '
        "example a corrections file that cannot be read - fix the path "
        "and the next change saves). There is no Save button: edits "
        "write themselves after a short pause."
    ),
    "reset_defaults": (
        "Rewrites the configuration file with the first-install "
        "defaults. Your current file is backed up first, so nothing is "
        "lost - but this is not an undo: with auto-save your edits are "
        "already on disk, and Reset replaces them with the defaults."
    ),
    "open_config_file": (
        "Opens the configuration file in your editor, so you can read "
        "or repair it by hand. The window never writes over a file it "
        "cannot parse - repair it and the next change saves."
    ),
    "clear_transcript": (
        "Wipes the displayed transcript - the pane here and the pill's "
        "preview together, since every live surface reads the same "
        "state file. Disabled while there is nothing shown."
    ),
    "help_toggle": (
        "Shows or hides the Help panel beside the tab strip - F1 does "
        "the same. While the cursor rests on any field, button or "
        "label, the panel names what it does."
    ),
    "session_toggle": (
        "Starts a dictation session, or stops the one running - the "
        "button says Start while idle and Stop while a session runs, "
        "and the status line names the phase. The same action as tays "
        "toggle."
    ),
    "session_cancel": (
        "Discards the running session - pending audio and held text, "
        "nothing is typed - where Stop finalises it. Enabled only "
        "while a session runs."
    ),
    "model_download": (
        "Download the model at the current notch (stored in the "
        "Hugging Face cache). Download before starting strict offline "
        "dictation."
    ),
    "model_verify": (
        "Re-checks the downloaded files in the cache. Greyed until a "
        "download completes; after that it is the standing re-check "
        "(the Download button greys out with its done tick)."
    ),
    "cleanup_download": (
        "Download the cleanup model into the model cache, or verify "
        "the cached copy. Download before enabling the session-end "
        "pass."
    ),
}

# Desktop-specific keep-above guidance for Wayland sessions (issue #267): the
# compositor owns stacking there, so the pin button can only point at the
# desktop's own control. keybind._detect_de() picks the fragment (standard
# env vars); unknown desktops get the generic one. The fragment completes
# both the help tip (TIPS["pin_wayland"]) and the status-line message.
# #1029: KDE left this dictionary - on KDE the pin button is gone from the
# row, and the settings checkbox (TIPS["keep_above"]) carries the
# desktop-side steps instead.
PIN_WAYLAND_ADVICE = {
    "gnome": (
        "GNOME has no built-in keep-above control - the Window on Top "
        "extension adds an 'Always on Top' item to your window's menu."
    ),
}
PIN_WAYLAND_ADVICE_DEFAULT = "Use your desktop's own window controls instead."

# The dictation-key advice's tail for the first-run step guide's Step 3
# (#990): the System tab's Dictation key box records the combo on every
# desktop, but only XFCE, Sway and Hyprland get the binding applied
# right away (keybind.APPLY_DES); KDE, GNOME and unknown desktops get
# the app's shown steps (keybind.steps_for). keybind._detect_de() picks
# the fragment — the keep-above advice's own pattern (#267). No
# over-promising in-app capture: the 2026-12-29 KDE finding is that the
# desktop's own settings work there, so the fragment says so.
JOURNEY_KEY_ADVICE = {
    "kde": (
        "KDE's own shortcut settings work too - the app shows the steps "
        "to follow after you record."
    ),
    "gnome": "The app shows the steps for GNOME to follow after you record.",
}
JOURNEY_KEY_ADVICE_APPLIED = "The app binds it right away on Save."
JOURNEY_KEY_ADVICE_DEFAULT = "The app shows the steps to follow after you record."
