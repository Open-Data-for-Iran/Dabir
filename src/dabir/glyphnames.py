"""Characters from glyph names: the fallback for glyphs whose font is not in the bank.

Glyph names are hints, not facts (docs/design/as-seen.md §3.5): one font calls ﺂ `Hcircumflex`. They are
used only when no bank glyph matches, and the result is marked `glyph-name`.

Handled: `uniXXXX` (one or more code points), `uXXXX[XX]`, the Adobe names for Arabic letters with
their form suffixes (`alefisolated`, `behinitial`, `lamwithalef`…), digits and common punctuation
(after HIESIR-Codebook's `glyph_name_to_text`, which decodes the 1382 questionnaire this way).
Presentation forms are returned as base letters, the way the bank keeps characters.
"""

from __future__ import annotations

import re
import unicodedata

_ARABIC = {
    "hamza": "ء",
    "alefwithmaddaabove": "آ",
    "alefwithhamzaabove": "أ",
    "wawwithhamzaabove": "ؤ",
    "alefwithhamzabelow": "إ",
    "yehwithhamzaabove": "ئ",
    "alef": "ا",
    "beh": "ب",
    "tehmarbuta": "ة",
    "teh": "ت",
    "theh": "ث",
    "jeem": "ج",
    "hah": "ح",
    "khah": "خ",
    "dal": "د",
    "thal": "ذ",
    "reh": "ر",
    "zain": "ز",
    "seen": "س",
    "sheen": "ش",
    "sad": "ص",
    "dad": "ض",
    "tah": "ط",
    "zah": "ظ",
    "ain": "ع",
    "ghain": "غ",
    "feh": "ف",
    "qaf": "ق",
    "kaf": "ك",
    "arabickaf": "ك",
    "keheh": "ک",
    "lam": "ل",
    "meem": "م",
    "noon": "ن",
    "heh": "ه",
    "waw": "و",
    "alefmaksura": "ى",
    "yeh": "ي",
    "farsiyeh": "ی",
    "peh": "پ",
    "tcheh": "چ",
    "jeh": "ژ",
    "gaf": "گ",
    "lamwithalef": "لا",
    "lamwithalefwithmaddaabove": "لآ",
    "lamwithalefwithhamzaabove": "لأ",
    "lamwithalefwithhamzabelow": "لإ",
}
_FORM = re.compile(r"(isolated|final|initial|medial)$")
_SIMPLE = {
    "space": " ",
    "exclam": "!",
    "quotedbl": '"',
    "percent": "%",
    "parenleft": "(",
    "parenright": ")",
    "asterisk": "*",
    "plus": "+",
    "comma": ",",
    "hyphen": "-",
    "period": ".",
    "slash": "/",
    "colon": ":",
    "semicolon": ";",
    "equal": "=",
    "endash": "–",
    "emdash": "—",
    "guillemotleft": "«",
    "guillemotright": "»",
    "multiply": "×",
    "divide": "÷",
    "arabiccomma": "،",
    "arabicsemicolon": "؛",
    "arabicquestionmark": "؟",
    "arabictatweel": "ـ",
    "tatweel": "ـ",
}
_DIGITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
for _i, _d in enumerate(_DIGITS):
    _SIMPLE[_d] = str(_i)
    _SIMPLE[f"arabicindicdigit{_d}"] = chr(0x0660 + _i)
    _SIMPLE[f"persiandigit{_d}"] = chr(0x06F0 + _i)
    _SIMPLE[f"extendedarabicindicdigit{_d}"] = chr(0x06F0 + _i)


def _base(text: str) -> str:
    """Presentation forms as base letters (the bank's convention)."""
    return "".join(
        unicodedata.normalize("NFKC", c) if 0xFB50 <= ord(c) <= 0xFDFF or 0xFE70 <= ord(c) <= 0xFEFF else c
        for c in text
    )


def name_to_text(name: str) -> tuple[str, str] | None:
    """(characters, letter form) a glyph name stands for, or None when the name says nothing.

    The form is "isolated", "initial", "medial", "final" or "" (unknown)."""
    if not name or name.startswith((".notdef", ".null", "glyph")) or name == "nonmarkingreturn":
        return None
    name = name.split(".", 1)[0] if not name.startswith(".") else name  # alef.fina -> alef
    if name in _SIMPLE:
        return _SIMPLE[name], ""
    m = re.fullmatch(r"uni((?:[0-9A-Fa-f]{4})+)", name)
    if m:
        codes = [int(m.group(1)[i : i + 4], 16) for i in range(0, len(m.group(1)), 4)]
        return _from_codes(codes)
    m = re.fullmatch(r"u([0-9A-Fa-f]{4,6})", name)
    if m:
        return _from_codes([int(m.group(1), 16)])
    form = _FORM.search(name)
    base = _FORM.sub("", name)
    if base in _ARABIC:
        return _ARABIC[base], form.group(1) if form else ""
    # everything else the Adobe Glyph List names: "A", "ellipsis", "quoteright", "bullet"...
    from fontTools import agl

    text = agl.toUnicode(name)
    return _from_codes([ord(c) for c in text]) if text else None


def _from_codes(codes: list[int]) -> tuple[str, str] | None:
    if any(c > 0x10FFFF or 0xD800 <= c <= 0xDFFF or 0xE000 <= c <= 0xF8FF for c in codes):
        return None  # invalid, or private use: a symbol font's own codes, which say nothing
    text = "".join(chr(c) for c in codes)
    form = ""
    if len(codes) == 1:
        uname = unicodedata.name(text, "")
        if uname.startswith("ARABIC"):
            form = next((w.lower() for w in ("INITIAL", "MEDIAL", "FINAL", "ISOLATED") if w in uname), "")
    return _base(text), form
