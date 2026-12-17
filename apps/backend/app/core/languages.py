"""
22 Official Scheduled Indian Languages (8th Schedule of the Constitution of India) + English.
Provides ISO-639 codes, Database Enum mappings, English names, native script labels,
and flexible normalization utilities.
"""
from typing import Any

from app.db.models.enums import LanguageCode



class LanguageInfo:
    def __init__(
        self,
        code: str,
        enum_name: str,
        name: str,
        native_name: str,
        google_code: str,
    ):
        self.code = code.lower()  # ISO code e.g. "hi"
        self.enum_name = enum_name.upper()  # DB Enum name e.g. "HINDI"
        self.name = name  # English name e.g. "Hindi"
        self.native_name = native_name  # Native script e.g. "हिन्दी"
        self.google_code = google_code  # Google Cloud Translation code e.g. "hi"

    def to_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "enum_name": self.enum_name,
            "name": self.name,
            "native_name": self.native_name,
            "google_code": self.google_code,
        }


# The 22 Scheduled Indian Languages + English
SUPPORTED_LANGUAGES_LIST: list[LanguageInfo] = [
    LanguageInfo("en", "ENGLISH", "English", "English", "en"),
    LanguageInfo("as", "ASSAMESE", "Assamese", "অসমীয়া", "as"),
    LanguageInfo("bn", "BENGALI", "Bengali", "বাংলা", "bn"),
    LanguageInfo("brx", "BODO", "Bodo", "बड़ो", "brx"),
    LanguageInfo("doi", "DOGRI", "Dogri", "डोगरी", "doi"),
    LanguageInfo("gu", "GUJARATI", "Gujarati", "ગુજરાતી", "gu"),
    LanguageInfo("hi", "HINDI", "Hindi", "हिन्दी", "hi"),
    LanguageInfo("kn", "KANNADA", "Kannada", "ಕನ್ನಡ", "kn"),
    LanguageInfo("ks", "KASHMIRI", "Kashmiri", "کٲشُر / डोगरी", "ks"),
    LanguageInfo("gom", "KONKANI", "Konkani", "कोंकणी", "gom"),
    LanguageInfo("mai", "MAITHILI", "Maithili", "मैथिली", "mai"),
    LanguageInfo("ml", "MALAYALAM", "Malayalam", "മലയാളം", "ml"),
    LanguageInfo("mni", "MANIPURI", "Manipuri", "মৈতৈলোন্", "mni"),
    LanguageInfo("mr", "MARATHI", "Marathi", "मराठी", "mr"),
    LanguageInfo("ne", "NEPALI", "Nepali", "नेपाली", "ne"),
    LanguageInfo("or", "ODIA", "Odia", "ଓଡ଼ିଆ", "or"),
    LanguageInfo("pa", "PUNJABI", "Punjabi", "ਪੰਜਾਬੀ", "pa"),
    LanguageInfo("sa", "SANSKRIT", "Sanskrit", "संस्कृतम्", "sa"),
    LanguageInfo("sat", "SANTALI", "Santali", "ᱥᱟᱱᱛᱟᱲᱤ", "sat"),
    LanguageInfo("sd", "SINDHI", "Sindhi", "سنڌي / सिन्धी", "sd"),
    LanguageInfo("ta", "TAMIL", "Tamil", "தமிழ்", "ta"),
    LanguageInfo("te", "TELUGU", "Telugu", "తెలుగు", "te"),
    LanguageInfo("ur", "URDU", "Urdu", "اردو", "ur"),
]

# Quick lookup indexes
_BY_CODE: dict[str, LanguageInfo] = {l.code: l for l in SUPPORTED_LANGUAGES_LIST}
_BY_ENUM: dict[str, LanguageInfo] = {l.enum_name: l for l in SUPPORTED_LANGUAGES_LIST}
_BY_NAME: dict[str, LanguageInfo] = {l.name.lower(): l for l in SUPPORTED_LANGUAGES_LIST}
_BY_GOOGLE: dict[str, LanguageInfo] = {l.google_code: l for l in SUPPORTED_LANGUAGES_LIST}

# Aliases for common variations
_ALIASES: dict[str, str] = {
    "meitei": "mni",
    "manipuri": "mni",
    "oriya": "or",
    "odia": "or",
    "punjabi": "pa",
    "panjabi": "pa",
    "bodo": "brx",
    "dogri": "doi",
    "ma": "mai",
    "konkani": "gom",
    "santali": "sat",
    "sindhi": "sd",
    "bilingual": "en",
}


def normalize_language(lang_input: str | None) -> tuple[str, str]:
    """
    Normalizes any language string (code, enum name, or common name)
    into a standardized tuple: (iso_code, enum_name).
    Defaults to ('en', 'ENGLISH') if unrecognized or omitted.
    """
    if not lang_input:
        return ("en", "ENGLISH")

    if hasattr(lang_input, "value"):
        clean = str(lang_input.value).strip().lower()
    else:
        raw_str = str(lang_input).strip().lower()
        if "." in raw_str:
            raw_str = raw_str.split(".")[-1]
        clean = raw_str

    # Check aliases
    if clean in _ALIASES:
        clean = _ALIASES[clean]

    # Check by ISO code
    if clean in _BY_CODE:
        info = _BY_CODE[clean]
        return (info.code, info.enum_name)

    # Check by Enum uppercase
    upper = clean.upper()
    if upper in _BY_ENUM:
        info = _BY_ENUM[upper]
        return (info.code, info.enum_name)

    # Check by English name
    if clean in _BY_NAME:
        info = _BY_NAME[clean]
        return (info.code, info.enum_name)

    # Check by Google code
    if clean in _BY_GOOGLE:
        info = _BY_GOOGLE[clean]
        return (info.code, info.enum_name)

    return ("en", "ENGLISH")


def get_language_info(lang_input: str | None) -> LanguageInfo:
    """Returns the full LanguageInfo for a language input, defaulting to English."""
    code, _ = normalize_language(lang_input)
    return _BY_CODE.get(code, _BY_CODE["en"])


def is_supported_language(lang_input: str | None) -> bool:
    """Returns True if the given string is a recognized supported language."""
    if not lang_input:
        return False
    clean = str(lang_input).strip().lower()
    if clean in _ALIASES:
        return True
    return clean in _BY_CODE or clean.upper() in _BY_ENUM or clean in _BY_NAME


def get_22_indian_languages() -> list[LanguageInfo]:
    """Returns the list of 22 Indian scheduled languages (excluding English)."""
    return [l for l in SUPPORTED_LANGUAGES_LIST if l.code != "en"]


def parse_translation_languages(raw: str | None) -> list[str]:
    """ISO codes from a TRANSLATION_LANGUAGES value such as 'en,hi,mr' or 'all'.

    English always comes first (it is the source text). Unknown codes are dropped, so a typo can
    never fall back to translating into some other language.
    """
    if raw and raw.strip().lower() == "all":
        return [l.code for l in SUPPORTED_LANGUAGES_LIST]
    codes = ["en"]
    for part in (raw or "").split(","):
        part = part.strip().lower()
        if not part or not is_supported_language(part):
            continue
        code, _ = normalize_language(part)
        if code not in codes:
            codes.append(code)
    return codes


def _load_active_translation_language_codes() -> list[str]:
    from app.config.settings import get_settings
    return parse_translation_languages(get_settings().TRANSLATION_LANGUAGES)


# Languages the platform actually translates content into (cost control): the TRANSLATION_LANGUAGES
# setting, English/Hindi/Marathi by default. The full 22-language catalogue above is still used for
# lookup/normalization. Read once at startup; a changed setting takes effect on the next deploy.
ACTIVE_TRANSLATION_LANGUAGE_CODES: list[str] = _load_active_translation_language_codes()


def get_active_translation_languages() -> list[LanguageInfo]:
    """Returns the languages content is translated into (TRANSLATION_LANGUAGES; default en, hi, mr)."""
    return [_BY_CODE[c] for c in ACTIVE_TRANSLATION_LANGUAGE_CODES]


def is_active_translation_language(lang_input: Any) -> bool:
    """True if content is translated into this language (English counts: it is the source)."""
    if lang_input is None or not is_supported_language(str(getattr(lang_input, "value", lang_input))):
        return False
    code, _ = normalize_language(lang_input)
    return code in ACTIVE_TRANSLATION_LANGUAGE_CODES


def get_all_supported_languages() -> list[dict[str, str]]:
    """Returns all supported languages as serializable dicts."""
    return [l.to_dict() for l in SUPPORTED_LANGUAGES_LIST]


def parse_language(lang_input: Any) -> LanguageCode:
    """
    Parses any language representation (ISO code 'en', enum name 'ENGLISH', etc.)
    into a valid DB LanguageCode enum instance. Defaults to LanguageCode.ENGLISH.
    """
    if isinstance(lang_input, LanguageCode):
        return lang_input
    _, enum_name = normalize_language(lang_input)
    try:
        return LanguageCode[enum_name]
    except (KeyError, ValueError):
        return LanguageCode.ENGLISH




def exam_language_code(lang_input: Any) -> str | None:
    """The exam language (an active translation language, e.g. 'en', 'hi', 'mr') for any spelling of it; None otherwise."""
    if lang_input is None:
        return None
    clean = str(getattr(lang_input, "value", lang_input)).strip().lower()
    if not is_supported_language(clean) and not isinstance(lang_input, LanguageCode):
        return None
    code, _ = normalize_language(lang_input)
    return code if code in ACTIVE_TRANSLATION_LANGUAGE_CODES else None
