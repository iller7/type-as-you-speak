# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""GUI data tables and the pure helpers over them: spin-box ranges, the
model-size slider ranks, the language picker entries, and the per-field
hover tips (TIPS). No Qt widgets here — the window (gui_settings) reads
these through this module so tests can patch ``gui.gui_data.<name>``."""
import re

from . import cli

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
# Column 0 is the English-only name (used when the language is auto/English),
# column 1 the multilingual name. large-v3-turbo / large-v3 have no .en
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
    return en if lang in ("auto", "en", "") else ml


def _model_size(name: str) -> str:
    """Approximate download size for a model name (the multilingual twins
    are the same order as their .en siblings)."""
    for n, size, _note in cli._MODELS:
        if n == name:
            return size
    twin = next((en for en, ml in MODEL_RANKS if ml == name), None)
    if twin:
        for n, size, _note in cli._MODELS:
            if n == twin:
                return "≈" + size
    return ""

# Language picker entries: (code stored in config, native name, flag).
# All 99 languages the Whisper models support, in the model tokenizer's own
# order (most-spoken first). The code is what the model expects — e.g. Hebrew
# is "iw", not the ISO alias "he".
LANGUAGES = [
    ("auto", "Auto-detect", "🌐"),
    ("en", "English", "🇬🇧"),
    ("zh", "中文", "🇨🇳"),
    ("de", "Deutsch", "🇩🇪"),
    ("es", "Español", "🇪🇸"),
    ("ru", "Русский", "🇷🇺"),
    ("ko", "한국어", "🇰🇷"),
    ("fr", "Français", "🇫🇷"),
    ("ja", "日本語", "🇯🇵"),
    ("pt", "Português", "🇵🇹"),
    ("tr", "Türkçe", "🇹🇷"),
    ("pl", "Polski", "🇵🇱"),
    ("ca", "Català", "🇦🇩"),
    ("nl", "Nederlands", "🇳🇱"),
    ("ar", "العربية", "🇸🇦"),
    ("sv", "Svenska", "🇸🇪"),
    ("it", "Italiano", "🇮🇹"),
    ("id", "Bahasa Indonesia", "🇮🇩"),
    ("hi", "हिन्दी", "🇮🇳"),
    ("fi", "Suomi", "🇫🇮"),
    ("vi", "Tiếng Việt", "🇻🇳"),
    ("iw", "עברית", "🇮🇱"),
    ("uk", "Українська", "🇺🇦"),
    ("el", "Ελληνικά", "🇬🇷"),
    ("ms", "Bahasa Melayu", "🇲🇾"),
    ("cs", "Čeština", "🇨🇿"),
    ("ro", "Română", "🇷🇴"),
    ("da", "Dansk", "🇩🇰"),
    ("hu", "Magyar", "🇭🇺"),
    ("ta", "தமிழ்", "🇮🇳"),
    ("no", "Norsk", "🇳🇴"),
    ("th", "ไทย", "🇹🇭"),
    ("ur", "اردو", "🇵🇰"),
    ("hr", "Hrvatski", "🇭🇷"),
    ("bg", "Български", "🇧🇬"),
    ("lt", "Lietuvių", "🇱🇹"),
    ("la", "Latina", "🏛️"),
    ("mi", "Māori", "🇳🇿"),
    ("ml", "മലയാളം", "🇮🇳"),
    ("cy", "Cymraeg", "🏴󠁧󠁢󠁷󠁬󠁳󠁿"),
    ("sk", "Slovenčina", "🇸🇰"),
    ("te", "తెలుగు", "🇮🇳"),
    ("fa", "فارسی", "🇮🇷"),
    ("lv", "Latviešu", "🇱🇻"),
    ("bn", "বাংলা", "🇧🇩"),
    ("sr", "Srpski", "🇷🇸"),
    ("az", "Azərbaycan dili", "🇦🇿"),
    ("sl", "Slovenščina", "🇸🇮"),
    ("kn", "ಕನ್ನಡ", "🇮🇳"),
    ("et", "Eesti", "🇪🇪"),
    ("mk", "Македонски", "🇲🇰"),
    ("br", "Brezhoneg", "🇫🇷"),
    ("eu", "Euskara", "🇪🇺"),
    ("is", "Íslenska", "🇮🇸"),
    ("hy", "Հայերեն", "🇦🇲"),
    ("ne", "नेपाली", "🇳🇵"),
    ("mn", "Монгол", "🇲🇳"),
    ("bs", "Босански", "🇧🇦"),
    ("kk", "Қазақ тілі", "🇰🇿"),
    ("sq", "Shqip", "🇦🇱"),
    ("sw", "Kiswahili", "🇰🇪"),
    ("gl", "Galego", "🇬🇱"),
    ("mr", "मराठी", "🇮🇳"),
    ("pa", "ਪੰਜਾਬੀ", "🇮🇳"),
    ("si", "සිංහල", "🇱🇰"),
    ("km", "ខ្មែរ", "🇰🇭"),
    ("sn", "ChiShona", "🇿🇼"),
    ("yo", "Yorùbá", "🇳🇬"),
    ("so", "Soomaali", "🇸🇴"),
    ("af", "Afrikaans", "🇿🇦"),
    ("oc", "Occitan", "🇫🇷"),
    ("ka", "ქართული", "🇬🇲"),
    ("be", "Беларуская", "🇧🇾"),
    ("tg", "Тоҷикӣ", "🇹🇯"),
    ("sd", "سنڌي", "🇵🇰"),
    ("gu", "ગુજરાતી", "🇮🇳"),
    ("am", "አማርኛ", "🇪🇹"),
    ("yi", "ייִדיש", "🌍"),
    ("lo", "ລາວ", "🇱🇦"),
    ("uz", "Oʻzbekcha", "🇺🇿"),
    ("fo", "Føroyskt", "🇫🇴"),
    ("ht", "Kreyòl ayisyen", "🇭🇹"),
    ("ps", "پښتو", "🇦🇫"),
    ("tk", "Türkmen dili", "🇹🇲"),
    ("nn", "Norsk nynorsk", "🇳🇴"),
    ("mt", "Malti", "🇲🇹"),
    ("sa", "संस्कृतम्", "🌍"),
    ("lb", "Lëtzebuergesch", "🇱🇺"),
    ("my", "မြန်မာ", "🇲🇲"),
    ("bo", "བོད་སྐད", "🇨🇳"),
    ("tl", "Filipino", "🇵🇭"),
    ("mg", "Malagasy", "🇲🇬"),
    ("as", "অসমীয়া", "🇮🇳"),
    ("tt", "Татарча", "🇷🇺"),
    ("haw", "ʻŌlelo Hawaiʻi", "🇺🇸"),
    ("ln", "Lingála", "🇨🇩"),
    ("ha", "Hausa", "🇳🇬"),
    ("ba", "Башҡорт теле", "🇷🇺"),
    ("jw", "Basa Jawa", "🇮🇩"),
    ("su", "Basa Sunda", "🇮🇩"),
]


def _lang_display(code: str) -> str | None:
    for c, native, flag in LANGUAGES:
        if c == code:
            return "🌐 Auto-detect" if c == "auto" else f"{flag} {native} ({c})"
    return None


def _lang_code(text: str) -> str:
    t = text.strip()
    for c, native, flag in LANGUAGES:
        disp = "🌐 Auto-detect" if c == "auto" else f"{flag} {native} ({c})"
        if t == disp:
            return c
    m = re.search(r"\(([a-z]{2,3})\)\s*$", t)
    return m.group(1) if m else (t or "auto")


# Hover explanations for every field. Plain English first; the technical
# detail (if any) comes after the first sentence. Also shown in the window's
# status bar as you hover (context-sensitive help).
TIPS = {
    "model_name": ("How big (and accurate) the speech-recognition model is. "
                   "Slide right for better accuracy — bigger models are slower "
                   "and use more memory. When your language isn't English, the "
                   "notch automatically means the multilingual model of that "
                   "size, so you're covered."),
    "device": ("Where the thinking happens. Auto picks the best option: your "
               "graphics card (GPU) if it can hold the model, otherwise the main "
               "processor (CPU). The GPU is faster; the CPU is calmer on the "
               "battery and doesn't compete with other GPU work."),
    "device_rocm": ("Support for AMD graphics cards. Not available on this "
                    "machine — the installed build is for NVIDIA (CUDA) cards. "
                    "For an AMD GPU you'd need CTranslate2's ROCm build."),
    "language": ("The language you'll be speaking. Setting it makes recognition "
                 "more accurate and a bit faster. If it's not English, avoid the "
                 ".en models — they understand English only (the list will mark "
                 "them, and can switch to the matching all-language model)."),
    "cpu_threads": ("How many CPU cores the model may use while thinking. More "
                    "cores = faster, but a bigger short CPU spike. Leave it at "
                    "the default unless transcription feels slow."),
    "type_ms": ("How quickly words are typed into your window (milliseconds "
                "per key). If an app sometimes drops letters, raise this — 10 "
                "is a good test value."),
    "commit_lag_s": ("How long a word waits before it's typed. This little "
                     "pause is what lets it phrase things with the full "
                     "sentence in mind, so words land and then never change — "
                     "the Mac-like feel. Lower = snappier, higher = more "
                     "polished."),
    "transcribe_every_s": ("How often it re-listens to what you've just said "
                           "while you keep talking, so it can adjust the "
                           "wording as the sentence grows."),
    "silence_timeout_s": ("If you stop talking for this long, dictation ends "
                          "on its own: the microphone is released and the "
                          "volume is brought back. A short pause inside a "
                          "paragraph is fine — the count restarts every time "
                          "it hears you. 0 = it never ends on its own; it "
                          "waits for the key."),
    "duck_volume_pct": ("How quiet the music and other sound get while you're "
                        "talking, as a percentage of the original volume: 100 = "
                        "don't touch it, 50 = half as loud, 0 = completely off. "
                        "(This quiet-down is called 'ducking'.)"),
    "duck_ramp_ms": ("How gently the background sound fades down and back up, "
                     "in milliseconds. Larger = smoother and less noticeable."),
    "no_repeat_ngram_size": ("A safety switch that stops the model repeating "
                             "itself when the GPU is overloaded. Leave it on "
                             "(2); 0 turns it off."),
    "condition_on_previous_text": ("Let the model use your earlier words as "
                                   "context. Off is safer: it stops the model "
                                   "re-typing a phrase it already gave you."),
    "hotwords": ("Words the app keeps getting wrong — names, products, "
                 "jargon. One per line (commas work too). Keep it short: "
                 "every entry nudges the model a little, so a very long list "
                 "can backfire."),
    "hotwords_file": ("A text file that holds the hotwords list, so it's easy "
                      "to share or keep out of the settings file. Edit the box "
                      "above and Save writes it there."),
    "hallucination_tails": ("Nonsense phrases the model sometimes adds at the "
                            "end of a sentence when you pause — like 'thanks "
                            "for watching' or 'see you next time'. Add any you "
                            "see, one per line, and they'll be stripped before "
                            "they're typed."),
    "hallucination_tails_file": ("A text file that holds the tails list, so "
                                 "it's easy to share or keep out of the "
                                 "settings file. Edit the box above and Save "
                                 "writes it there."),
}
