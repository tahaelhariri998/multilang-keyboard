"""Offline Arabic & English word- and sentence-level spellchecker for Multilang."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
import threading

try:
    import wordfreq
except ImportError:
    wordfreq = None

import recognizer

ARABIC_NORM_TABLE = recognizer.ARABIC_NORM_TABLE
ARABIC_PROCLITICS = recognizer.ARABIC_PROCLITICS
ARABIC_LETTER_RE = re.compile(r"[\u0621-\u064a]")
DIACRITICS_TATWEEL_RE = re.compile(r"[\u064b-\u065f\u0670\u0640]")

_STRIP_EDGE_CHARS = " \t\r\n.,;:'\"`()[]{}<>«»!?؟،؛…—–"
_SENTENCE_END_CHARS = frozenset(".!?؟")

COMMON_ENGLISH_TYPOS: dict[str, str] = {
    "teh": "the",
    "hte": "the",
    "taht": "that",
    "waht": "what",
    "whta": "what",
    "adn": "and",
    "nad": "and",
    "wich": "which",
    "whihc": "which",
    "jsut": "just",
    "recieve": "receive",
    "recieving": "receiving",
    "definately": "definitely",
    "definitly": "definitely",
    "seperate": "separate",
    "seperately": "separately",
    "occured": "occurred",
    "occurence": "occurrence",
    "becuase": "because",
    "becasue": "because",
    "untill": "until",
    "wierd": "weird",
    "acheive": "achieve",
    "accomodate": "accommodate",
    "acomodation": "accommodation",
    "adress": "address",
    "begining": "beginning",
    "beleive": "believe",
    "calender": "calendar",
    "commitee": "committee",
    "enviroment": "environment",
    "existance": "existence",
    "goverment": "government",
    "independant": "independent",
    "knowlege": "knowledge",
    "langauge": "language",
    "languge": "language",
    "neccessary": "necessary",
    "priviledge": "privilege",
    "recomend": "recommend",
    "refered": "referred",
    "relevent": "relevant",
    "succesful": "successful",
    "suprise": "surprise",
    "tommorow": "tomorrow",
    "tomorow": "tomorrow",
    "truely": "truly",
    "writting": "writing",
    "thier": "their",
    "freind": "friend",
    "frend": "friend",
    "grammer": "grammar",
    "progam": "program",
    "progamming": "programming",
    "keybaord": "keyboard",
    "scritp": "script",
    "wrold": "world",
    "helllo": "hello",
    "hellp": "help",
    "alot": "a lot",
    "dont": "don't",
    "cant": "can't",
    "wont": "won't",
    "didnt": "didn't",
    "doesnt": "doesn't",
    "isnt": "isn't",
    "arent": "aren't",
    "wasnt": "wasn't",
    "werent": "weren't",
    "wouldnt": "wouldn't",
    "couldnt": "couldn't",
    "shouldnt": "shouldn't",
    "hasnt": "hasn't",
    "havent": "haven't",
    "hadnt": "hadn't",
}

COMMON_ARABIC_TYPOS: dict[str, str] = {
    "لاكن": "لكن",
    "لاكنه": "لكنه",
    "لاكنها": "لكنها",
    "لاكنهم": "لكنهم",
    "هاذا": "هذا",
    "هاذه": "هذه",
    "هاؤلاء": "هؤلاء",
    "ذالك": "ذلك",
    "كذالك": "كذلك",
    "اللة": "الله",
    "اللتي": "التي",
    "اللذي": "الذي",
    "شكرن": "شكرا",
    "عفون": "عفوا",
    "ايضن": "أيضا",
    "جدن": "جدا",
    "فعلن": "فعلا",
    "طبعن": "طبعا",
    "دائمن": "دائما",
    "احيانن": "أحيانا",
    "مباشرتا": "مباشرة",
    "مسائا": "مساء",
    "مسؤل": "مسؤول",
    "مسؤلين": "مسؤولين",
    "مسؤلية": "مسؤولية",
    "مسؤليه": "مسؤولية",
    "شئ": "شيء",
    "شيئ": "شيء",
    "اسئله": "أسئلة",
    "املائى": "إملائي",
    "الاملائى": "الإملائي",
    "انجليزى": "إنجليزي",
    "انكليزى": "إنكليزي",
    "انشالله": "إن شاء الله",
    "انشاءالله": "إن شاء الله",
    "ماشالله": "ما شاء الله",
    "كمبوتر": "كمبيوتر",
    "تطببق": "تطبيق",
}

_CONTRACTION_MAP = {
    "i'm": "I'm",
    "i've": "I've",
    "i'll": "I'll",
    "i'd": "I'd",
}

# Physical keyboard coordinates (row, col) for QWERTY EN and Arabic 101 layouts.
_QWERTY_POS: dict[str, tuple[float, float]] = {}
for _r, _row in enumerate(("qwertyuiop", "asdfghjkl;", "zxcvbnm,./")):
    for _c, _ch in enumerate(_row):
        _QWERTY_POS[_ch] = (float(_r), float(_c) + _r * 0.25)

_ARABIC_POS: dict[str, tuple[float, float]] = {}
for _ar_ch, _en_key in recognizer.ARABIC_TO_ENGLISH.items():
    if len(_ar_ch) == 1 and _en_key in _QWERTY_POS:
        _ARABIC_POS[_ar_ch] = _QWERTY_POS[_en_key]
_ARABIC_POS["ج"] = (0.0, 10.0)
_ARABIC_POS["د"] = (0.0, 11.0)
_ARABIC_POS["ط"] = (1.0, 10.25)
_ARABIC_POS["أ"] = _ARABIC_POS["ا"]
_ARABIC_POS["إ"] = _ARABIC_POS["ا"]
_ARABIC_POS["آ"] = _ARABIC_POS["ا"]

_CODE_LINE_HINT_RE = re.compile(
    r"(?:def |class |import |from |for |while |let |var |const |int |\b\w+\s*=\s*|\[\s*i\s*\])"
)
_URL_EMAIL_RE = re.compile(
    r"(?:https?://\S+|www\.\S+|\S+@\S+\.\S+|[A-Za-z0-9_-]+\.(?:com|org|net|io|py|rs|cpp|hpp|txt|json|exe|zip|gz)\b)"
)
_AN_SILENT_H = frozenset(
    {
        "hour",
        "hours",
        "hourly",
        "honest",
        "honestly",
        "honesty",
        "honor",
        "honors",
        "honorable",
        "honour",
        "heir",
        "heirs",
        "heiress",
        "herb",
        "herbs",
        "herbal",
    }
)
_A_CONSONANT_SOUND = frozenset({"one", "once"})
_A_CONSONANT_PREFIXES = (
    "eu",
    "uni",
    "use",
    "usu",
    "uti",
    "ubiquit",
    "uran",
    "urol",
    "ewe",
)

_REPEATED_EN_ALLOW = frozenset({"had", "that", "can", "will", "do"})
_REPEATED_AR_ALLOW = frozenset({"ها", "لا", "نعم"})
_CODE_PREV_FOR_I = frozenset(
    {"for", "let", "var", "int", "def", "in", "import", "const", "from", "class", "idx"}
)


@dataclass(frozen=True)
class SpellIssue:
    start: int
    end: int
    original: str
    suggestions: tuple[str, ...]
    kind: str  # "layout" | "spelling" | "sentence"
    language: str  # "ar" | "en"
    message: str
    auto_fix: bool = True


@dataclass(frozen=True)
class TextCheckResult:
    original: str
    corrected: str
    issues: tuple[SpellIssue, ...]


def _damerau_levenshtein(a: str, b: str, max_dist: int = 2) -> int:
    la, lb = len(a), len(b)
    if abs(la - lb) > max_dist:
        return max_dist + 1
    if a == b:
        return 0
    prev2: list[int] | None = None
    prev1 = list(range(lb + 1))
    for i in range(1, la + 1):
        curr = [i] + [0] * lb
        row_min = i
        ca = a[i - 1]
        for j in range(1, lb + 1):
            cost = 0 if ca == b[j - 1] else 1
            v = min(prev1[j] + 1, curr[j - 1] + 1, prev1[j - 1] + cost)
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == b[j - 1]:
                v = min(v, prev2[j - 2] + 1)  # type: ignore[index]
            curr[j] = v
            if v < row_min:
                row_min = v
        if row_min > max_dist:
            return max_dist + 1
        prev2 = prev1
        prev1 = curr
    return prev1[lb]


def _key_distance_bonus(source: str, candidate: str, lang: str) -> float:
    """Return bonus if source->candidate is a transposition, adjacent-key sub, or repeated key."""
    if len(source) == len(candidate):
        diffs = [i for i, (a, b) in enumerate(zip(source, candidate)) if a != b]
        if len(diffs) == 2 and diffs[1] == diffs[0] + 1:
            if source[diffs[0]] == candidate[diffs[1]] and source[diffs[1]] == candidate[diffs[0]]:
                return 0.55
        if len(diffs) == 1:
            pos_map = _QWERTY_POS if lang == "en" else _ARABIC_POS
            p1 = pos_map.get(source[diffs[0]])
            p2 = pos_map.get(candidate[diffs[0]])
            if p1 is not None and p2 is not None:
                dist = math.hypot(p1[0] - p2[0], p1[1] - p2[1])
                if dist <= 1.55:
                    return 0.55
    elif len(source) == len(candidate) + 1:
        for i in range(len(source)):
            if source[:i] + source[i + 1 :] == candidate:
                if (i > 0 and source[i] == source[i - 1]) or (
                    i + 1 < len(source) and source[i] == source[i + 1]
                ):
                    return 0.60
                break
    return 0.0


def _strip_arabic_marks(word: str) -> str:
    return DIACRITICS_TATWEEL_RE.sub("", word)


def _match_case(template: str, replacement: str) -> str:
    if " " in replacement or not template:
        if template.istitle() and replacement and replacement[0].islower():
            return replacement[0].upper() + replacement[1:]
        return replacement
    if template.isupper() and len(template) >= 2:
        return replacement.upper()
    if template[0].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


def _split_outer_punctuation(token: str) -> tuple[str, str, str]:
    start = 0
    end = len(token)
    while start < end and token[start] in _STRIP_EDGE_CHARS:
        start += 1
    while end > start and token[end - 1] in _STRIP_EDGE_CHARS:
        end -= 1
    return token[:start], token[start:end], token[end:]


def _is_pure_arabic_word(word: str) -> bool:
    return bool(word) and all("\u0621" <= ch <= "\u064a" for ch in word)


def _is_pure_english_word(word: str) -> bool:
    if not word:
        return False
    return bool(re.fullmatch(r"[A-Za-z]+(?:'[A-Za-z]+)?", word))


class _LanguageSpellIndex:
    """In-memory SymSpell 1-delete index backed by wordfreq's bundled dictionaries."""

    def __init__(self, lang: str, max_vocab: int, typo_blacklist: set[str]) -> None:
        self.lang = lang
        self.freq_dict: dict[str, float] = {}
        self.vocab_zipf: dict[str, float] = {}
        self.deletes: dict[str, list[str]] = {}
        self.ar_norm_best: dict[str, tuple[str, float]] = {}
        if wordfreq is None:
            return
        try:
            raw_dict = wordfreq.get_frequency_dict(lang, "best")
        except Exception:
            return
        self.freq_dict = raw_dict
        is_ar = lang == "ar"
        count = 0
        min_zipf_freq = 10.0 ** (2.2 - 9.0)
        for word, freq in raw_dict.items():
            if freq < min_zipf_freq:
                if count >= max_vocab or is_ar:
                    break
                continue
            if count >= max_vocab:
                break
            zipf = math.log10(freq) + 9.0
            if len(word) < 2 or len(word) > 24 or word in typo_blacklist:
                continue
            if is_ar:
                if not _is_pure_arabic_word(word):
                    continue
                if zipf >= 2.6:
                    norm = word.translate(ARABIC_NORM_TABLE)
                    if norm not in self.ar_norm_best:
                        self.ar_norm_best[norm] = (word, zipf)
            elif not word.isascii() or not word.isalpha():
                continue
            self.vocab_zipf[word] = zipf
            count += 1
            for i in range(len(word)):
                d1 = word[:i] + word[i + 1 :]
                bucket = self.deletes.get(d1)
                if bucket is None:
                    self.deletes[d1] = [word]
                elif len(bucket) < 10:
                    bucket.append(word)

    def full_zipf(self, word: str) -> float:
        freq = self.freq_dict.get(word, 0.0)
        return math.log10(freq) + 9.0 if freq > 0.0 else 0.0

    def query(self, word: str, *, allow_dist2: bool = True, limit: int = 5) -> list[tuple[str, int, float, float]]:
        """Return [(candidate, distance, zipf, effective_score)] ranked best-first."""
        candidates: set[str] = set()
        if word in self.deletes:
            candidates.update(self.deletes[word])
        lw = len(word)
        d1_list = [word[:i] + word[i + 1 :] for i in range(lw)]
        for d1 in d1_list:
            if d1 in self.vocab_zipf:
                candidates.add(d1)
            bucket = self.deletes.get(d1)
            if bucket:
                candidates.update(bucket)
        if allow_dist2 and lw >= 5:
            for i in range(lw):
                d1 = d1_list[i]
                for j in range(i, len(d1)):
                    d2 = d1[:j] + d1[j + 1 :]
                    if d2 in self.vocab_zipf:
                        candidates.add(d2)
                    bucket = self.deletes.get(d2)
                    if bucket:
                        candidates.update(bucket)

        scored: list[tuple[int, float, float, str]] = []
        for cand in candidates:
            if cand == word:
                continue
            dist = _damerau_levenshtein(word, cand, 2 if allow_dist2 else 1)
            if dist <= 0 or dist > (2 if allow_dist2 else 1):
                continue
            zipf = self.vocab_zipf.get(cand)
            if zipf is None:
                continue
            bonus = _key_distance_bonus(word, cand, self.lang) if dist == 1 else 0.0
            eff = zipf + bonus
            scored.append((dist, -eff, -zipf, cand))
        scored.sort()
        out: list[tuple[str, int, float, float]] = []
        for dist, neg_eff, neg_zipf, cand in scored[:limit]:
            out.append((cand, dist, -neg_zipf, -neg_eff))
        return out


_INDEX_LOCK = threading.Lock()
_INDEXES: dict[str, _LanguageSpellIndex] = {}


def _get_index(lang: str) -> _LanguageSpellIndex:
    cached = _INDEXES.get(lang)
    if cached is not None:
        return cached
    with _INDEX_LOCK:
        cached = _INDEXES.get(lang)
        if cached is not None:
            return cached
        if lang == "en":
            idx = _LanguageSpellIndex("en", 45000, set(COMMON_ENGLISH_TYPOS) | set(_CONTRACTION_MAP))
        else:
            idx = _LanguageSpellIndex("ar", 60000, set(COMMON_ARABIC_TYPOS))
        _INDEXES[lang] = idx
        return idx


def warm_up() -> None:
    """Build offline English and Arabic SymSpell indexes eagerly."""
    _get_index("en")
    _get_index("ar")


def _normalize_arabic_lookup(core: str) -> tuple[str, bool]:
    """Reconstruct shifted-hook letters and strip diacritics/tatweel for lookup."""
    work = core
    reconstructed = False
    if recognizer.has_arabic(work) and any(
        c.isascii() and c in recognizer.SHIFTED_ASCII_TO_ARABIC for c in work
    ):
        cand = recognizer.reconstruct_arabic_from_shifted(work)
        if recognizer._is_pure_arabic_token(cand):
            work = cand
            reconstructed = True
    stripped = _strip_arabic_marks(work)
    return stripped, reconstructed


def _is_valid_english(core_lower: str, custom_words: set[str] | None) -> bool:
    if custom_words and core_lower in custom_words:
        return True
    if core_lower in COMMON_ENGLISH_TYPOS or core_lower in _CONTRACTION_MAP:
        return False
    idx = _get_index("en")
    if idx.full_zipf(core_lower) >= 2.2:
        return True
    if core_lower.endswith("'s") and len(core_lower) >= 4:
        if idx.full_zipf(core_lower[:-2]) >= 2.5:
            return True
    return False


def _arabic_al_ha_fix(stripped: str, *, strict_live: bool = False) -> str | None:
    if len(stripped) >= 5 and stripped.startswith("ال") and stripped.endswith("ه"):
        cand = stripped[:-1] + "ة"
        idx = _get_index("ar")
        z_ha = idx.full_zipf(stripped)
        z_ta = idx.full_zipf(cand)
        min_ta = 4.2 if strict_live else 4.0
        if z_ta >= min_ta and z_ta - z_ha >= 1.0:
            return cand
    return None


def _is_valid_arabic(stripped: str, custom_words: set[str] | None) -> bool:
    if custom_words and stripped.casefold() in custom_words:
        return True
    if stripped in COMMON_ARABIC_TYPOS:
        return False
    if _arabic_al_ha_fix(stripped, strict_live=False) is not None:
        return False
    idx = _get_index("ar")
    if idx.full_zipf(stripped) >= 2.2:
        return True
    norm = stripped.translate(ARABIC_NORM_TABLE)
    norm_entry = idx.ar_norm_best.get(norm)
    if norm_entry is not None and norm_entry[1] >= 2.6:
        return True
    if len(stripped) >= 5:
        for prefix in ARABIC_PROCLITICS:
            if stripped.startswith(prefix) and len(stripped) - len(prefix) >= 4:
                stem = stripped[len(prefix) :]
                if idx.full_zipf(stem) >= 3.0:
                    return True
                stem_norm = stem.translate(ARABIC_NORM_TABLE)
                stem_entry = idx.ar_norm_best.get(stem_norm)
                if stem_entry is not None and stem_entry[1] >= 3.2:
                    return True
    return False


def _is_protected_token(core: str, *, allow_title_case: bool = False) -> bool:
    if not core:
        return True
    if any(ch.isdigit() for ch in core):
        return True
    if any(ch in "_@+=\\#$%&*/:" for ch in core):
        return True
    if core.isascii() and core.isalpha():
        if len(core) >= 2 and core.isupper():
            return True
        if any(c.isupper() for c in core[1:]):
            return True
        if not allow_title_case and core[0].isupper() and core[1:].islower():
            return True
    return False


def suggest_word(
    word: str,
    *,
    language: str | None = None,
    custom_words: set[str] | None = None,
    limit: int = 5,
    live_mode: bool = False,
) -> tuple[str | None, list[str], bool]:
    """Inspect a single word (without outer punctuation) and return (lang, suggestions, auto_fix)."""
    if not word:
        return None, [], False
    if language == "en" or (language is None and word.isascii() and _is_pure_english_word(word)):
        lower = word.casefold()
        if custom_words and lower in custom_words:
            return "en", [], False
        if lower in COMMON_ENGLISH_TYPOS:
            fixed = _match_case(word, COMMON_ENGLISH_TYPOS[lower])
            return "en", [fixed], True
        if word == lower and lower in _CONTRACTION_MAP:
            return "en", [_CONTRACTION_MAP[lower]], True
        if _is_protected_token(word, allow_title_case=False):
            return "en", [], False
        if len(word) < 3 or _is_valid_english(lower, custom_words):
            return "en", [], False

        idx = _get_index("en")
        orig_zipf = idx.full_zipf(lower)
        ranked = idx.query(lower, allow_dist2=len(lower) >= 5, limit=max(limit, 5))
        if not ranked:
            return "en", [], False
        suggestions = [_match_case(word, c) for c, _, _, _ in ranked[:limit]]
        best_cand, best_dist, best_zipf, best_eff = ranked[0]
        auto_fix = False
        if best_dist == 1:
            min_best = 4.0 if len(lower) <= 4 else 3.4
            second_eff = ranked[1][3] if len(ranked) > 1 and ranked[1][1] == 1 else 0.0
            clear_orig = orig_zipf < 1.5 or (best_zipf >= 4.5 and best_zipf - orig_zipf >= 2.5)
            if clear_orig and best_zipf >= min_best and (
                len(ranked) == 1 or ranked[1][1] > 1 or best_eff - second_eff >= 1.1
            ):
                auto_fix = True
        elif best_dist == 2 and len(lower) >= 6 and orig_zipf == 0.0:
            has_d1 = any(r[1] == 1 and r[2] >= 3.0 for r in ranked)
            second_eff = ranked[1][3] if len(ranked) > 1 else 0.0
            if not has_d1 and best_zipf >= 4.2 and (len(ranked) == 1 or best_eff - second_eff >= 1.5):
                auto_fix = True
        return "en", suggestions, auto_fix

    stripped, _ = _normalize_arabic_lookup(word)
    if language == "ar" or _is_pure_arabic_word(stripped):
        if not _is_pure_arabic_word(stripped):
            return "ar", [], False
        if custom_words and stripped.casefold() in custom_words:
            return "ar", [], False
        if stripped in COMMON_ARABIC_TYPOS:
            return "ar", [COMMON_ARABIC_TYPOS[stripped]], True
        al_ha = _arabic_al_ha_fix(stripped, strict_live=live_mode)
        if al_ha is not None:
            return "ar", [al_ha], True
        if len(stripped) < 3 or _is_valid_arabic(stripped, custom_words):
            return "ar", [], False

        idx = _get_index("ar")
        orig_zipf = idx.full_zipf(stripped)
        ranked = idx.query(stripped, allow_dist2=len(stripped) >= 5, limit=max(limit, 5))
        if not ranked:
            return "ar", [], False
        suggestions = [c for c, _, _, _ in ranked[:limit]]
        best_cand, best_dist, best_zipf, best_eff = ranked[0]
        auto_fix = False
        if best_dist == 1:
            min_best = 4.0 if len(stripped) <= 4 else 3.4
            second_eff = ranked[1][3] if len(ranked) > 1 and ranked[1][1] == 1 else 0.0
            clear_orig = orig_zipf < 1.5 or (best_zipf >= 4.5 and best_zipf - orig_zipf >= 2.5)
            if clear_orig and best_zipf >= min_best and (
                len(ranked) == 1 or ranked[1][1] > 1 or best_eff - second_eff >= 1.1
            ):
                auto_fix = True
        elif best_dist == 2 and len(stripped) >= 6 and orig_zipf == 0.0:
            has_d1 = any(r[1] == 1 and r[2] >= 3.0 for r in ranked)
            second_eff = ranked[1][3] if len(ranked) > 1 else 0.0
            if not has_d1 and best_zipf >= 4.2 and (len(ranked) == 1 or best_eff - second_eff >= 1.5):
                auto_fix = True
        return "ar", suggestions, auto_fix

    return None, [], False


def is_high_confidence_in_language_typo(
    word: str,
    active_lang: str,
    custom_words: set[str] | None = None,
) -> str | None:
    """Return an in-language 1-edit fix when a typo might otherwise look cross-layout."""
    prefix, core, suffix = _split_outer_punctuation(word)
    if not core:
        return None
    if active_lang == "en":
        if not _is_pure_english_word(core):
            return None
        lower = core.casefold()
        if custom_words and lower in custom_words:
            return None
        if lower in COMMON_ENGLISH_TYPOS:
            return prefix + _match_case(core, COMMON_ENGLISH_TYPOS[lower]) + suffix
        if len(core) < 3 or _is_protected_token(core) or _is_valid_english(lower, custom_words):
            return None
        ranked = _get_index("en").query(lower, allow_dist2=False, limit=3)
        if ranked and ranked[0][1] == 1 and ranked[0][2] >= 4.8:
            if len(ranked) == 1 or ranked[0][3] - ranked[1][3] >= 1.2:
                return prefix + _match_case(core, ranked[0][0]) + suffix
        return None

    if active_lang == "ar":
        stripped, _ = _normalize_arabic_lookup(core)
        if not _is_pure_arabic_word(stripped):
            return None
        if custom_words and stripped in custom_words:
            return None
        if stripped in COMMON_ARABIC_TYPOS:
            return prefix + COMMON_ARABIC_TYPOS[stripped] + suffix
        if len(stripped) < 3 or _is_valid_arabic(stripped, custom_words):
            return None
        ranked = _get_index("ar").query(stripped, allow_dist2=False, limit=3)
        if ranked and ranked[0][1] == 1 and ranked[0][2] >= 4.8:
            if len(ranked) == 1 or ranked[0][3] - ranked[1][3] >= 1.2:
                return prefix + ranked[0][0] + suffix
        return None

    return None


def _arabic_live_context_fix(
    core_stripped: str,
    prev_words: list[tuple[str, str]],
) -> str | None:
    if not prev_words:
        return None
    prev_core, prev_lang = prev_words[-1]
    if prev_lang != "ar":
        return None
    prev_norm = _strip_arabic_marks(prev_core)
    if prev_norm in ("ان", "إن") and core_stripped in ("شالله", "شاءالله"):
        return "شاء الله"
    if prev_norm == "ما" and core_stripped in ("شالله", "شاءالله"):
        return "شاء الله"
    if prev_norm in ("ان", "إن") and core_stripped == "شا":
        return "شاء"
    return None


def spellcheck_live_word(
    word: str,
    *,
    prev_words: list[tuple[str, str]] | None = None,
    after_sentence_end: bool = False,
    sentence_context: bool = True,
    custom_words: set[str] | None = None,
    source_layout: str | None = None,
) -> tuple[str | None, str | None, str]:
    """Conservative live-typing check returning (replacement, lang, 'spelling'|'sentence'|'')."""
    if not word:
        return None, None, ""
    prefix, core, suffix = _split_outer_punctuation(word)
    if not core:
        return None, None, ""
    prev_list = prev_words or []

    # Shifted English typed while Arabic layout is active won't be spellchecked unless English.
    if source_layout == "ar" and core.isascii() and core.isupper():
        return None, None, ""

    if sentence_context:
        if core == "i" and not (custom_words and "i" in custom_words):
            if prev_list and prev_list[-1][1] == "en":
                last_lower = prev_list[-1][0].casefold()
                if last_lower not in _CODE_PREV_FOR_I:
                    return f"{prefix}I{suffix}", "en", "sentence"
            elif after_sentence_end:
                return f"{prefix}I{suffix}", "en", "sentence"

        stripped_ar, _ = _normalize_arabic_lookup(core)
        if _is_pure_arabic_word(stripped_ar):
            ctx_ar = _arabic_live_context_fix(stripped_ar, prev_list)
            if ctx_ar is not None:
                return f"{prefix}{ctx_ar}{suffix}", "ar", "sentence"

    lang, suggestions, auto_fix = suggest_word(
        core,
        custom_words=custom_words,
        limit=3,
        live_mode=True,
    )
    if auto_fix and suggestions and lang is not None:
        fixed = suggestions[0]
        if (
            sentence_context
            and after_sentence_end
            and lang == "en"
            and fixed
            and fixed[0].islower()
            and not _is_protected_token(core, allow_title_case=True)
        ):
            fixed = fixed[0].upper() + fixed[1:]
        return f"{prefix}{fixed}{suffix}", lang, "spelling"

    if (
        sentence_context
        and after_sentence_end
        and core.isascii()
        and _is_pure_english_word(core)
        and core.islower()
        and (len(core) >= 2 or core in ("a", "i"))
        and _is_valid_english(core, custom_words)
    ):
        return f"{prefix}{core[0].upper() + core[1:]}{suffix}", "en", "sentence"

    return None, None, ""


def _spans_overlap(existing: list[tuple[int, int]], start: int, end: int) -> bool:
    for s, e in existing:
        if start < e and end > s:
            return True
    return False


_WORD_SPAN_RE = re.compile(r"\S+")
_ARABIC_PHRASE_RULES: list[tuple[re.Pattern[str], str, str]] = [
    (
        re.compile(r"(?<![\u0621-\u064a])(?:إنشاء|انشاء)\s+الله(?![\u0621-\u064a])"),
        "إن شاء الله",
        "اكتبها «إن شاء الله»",
    ),
    (
        re.compile(r"(?<![\u0621-\u064a])ان\s+(?:شاء\s+الله|شالله)(?![\u0621-\u064a])"),
        "إن شاء الله",
        "اكتبها «إن شاء الله»",
    ),
    (
        re.compile(r"(?<![\u0621-\u064a])ما\s*شالله(?![\u0621-\u064a])"),
        "ما شاء الله",
        "اكتبها «ما شاء الله»",
    ),
    (
        re.compile(r"(?<![\u0621-\u064a])ماشاء\s+الله(?![\u0621-\u064a])"),
        "ما شاء الله",
        "اكتبها «ما شاء الله»",
    ),
    (
        re.compile(r"(?<![\u0621-\u064a])بما\s+ان(?![\u0621-\u064a])"),
        "بما أن",
        "ضع الهمزة على «أن»",
    ),
    (
        re.compile(r"(?<![\u0621-\u064a])رغم\s+ان(?![\u0621-\u064a])"),
        "رغم أن",
        "ضع الهمزة على «أن»",
    ),
    (
        re.compile(r"(?<![\u0621-\u064a])مع\s+ان(?![\u0621-\u064a])"),
        "مع أن",
        "ضع الهمزة على «أن»",
    ),
    (
        re.compile(r"(?<![\u0621-\u064a])بسم\s+اللة(?![\u0621-\u064a])"),
        "بسم الله",
        "تُكتب بالهاء: «بسم الله»",
    ),
    (
        re.compile(r"(?<![\u0621-\u064a])جزاك\s+اللة(?![\u0621-\u064a])"),
        "جزاك الله",
        "تُكتب بالهاء: «جزاك الله»",
    ),
]
_DETACHED_WAW_RE = re.compile(r"(?<![\u0621-\u064a])و[ \t]+([\u0621-\u064a]{2,})(?![\u0621-\u064a])")
_EN_ARTICLE_RE = re.compile(r"\b([Aa]n?)[ \t]+([A-Za-z][A-Za-z'-]*)\b")
_MODAL_OF_RE = re.compile(r"\b(should|could|would|must|might|may)[ \t]+of\b", re.IGNORECASE)
_STANDALONE_I_RE = re.compile(r"(?<![A-Za-z0-9_'./-])i(?![A-Za-z0-9_'.-])")
_REPEAT_WORD_RE = re.compile(
    r"(?<![A-Za-z0-9_\u0621-\u064a])([A-Za-z\u0621-\u064a]{2,})[ \t]+\1(?![A-Za-z0-9_\u0621-\u064a])",
    re.IGNORECASE,
)
_SENTENCE_CAP_RE = re.compile(r"(?:^|(?<=[.!?]\s)|(?<=\n))[ \t]*([a-z]+\b)")
_SPACE_BEFORE_PUNC_RE = re.compile(r"[ \t]+([،؛؟,.!?;:])(?=[ \t]|$|[،؛؟,.!?;:]|\n)")
_MISSING_SPACE_AFTER_PUNC_RE = re.compile(r"([،؛؟,!?])([^\s\d،؛؟,.!?\"'»\]\)\}])")
_EN_PUNC_IN_ARABIC_RE = re.compile(r"(?<=[\u0621-\u064a])[ \t]*([,?])(?=\s|$|[\u0621-\u064a])")
_MULTI_SPACE_RE = re.compile(r"(?<=\S)[ \t]{2,}(?=\S)")


def _expected_en_article(next_word: str) -> str | None:
    if len(next_word) >= 2 and next_word.isupper():
        return None
    if len(next_word) > 1 and any(c.isupper() for c in next_word[1:]):
        return None
    lower = next_word.casefold()
    if lower in _AN_SILENT_H:
        return "an"
    if lower in _A_CONSONANT_SOUND or lower.startswith(_A_CONSONANT_PREFIXES):
        return "a"
    if lower[0] in "aeiou":
        return "an"
    return "a"


def check_text(
    text: str,
    *,
    custom_words: set[str] | None = None,
    check_layout: bool = True,
) -> TextCheckResult:
    """Analyze full Arabic/English text for layout, sentence, and spelling issues."""
    if not text:
        return TextCheckResult(original=text, corrected=text, issues=())

    issues: list[SpellIssue] = []
    occupied: list[tuple[int, int]] = []
    url_spans = [(m.start(), m.end()) for m in _URL_EMAIL_RE.finditer(text)]

    def add_issue(issue: SpellIssue) -> bool:
        if _spans_overlap(occupied, issue.start, issue.end):
            return False
        occupied.append((issue.start, issue.end))
        issues.append(issue)
        return True

    tokens = [m for m in _WORD_SPAN_RE.finditer(text)]
    token_infos: list[tuple[int, int, str, str, str, str]] = []
    for m in tokens:
        prefix, core, suffix = _split_outer_punctuation(m.group(0))
        if not core:
            continue
        c_start = m.start() + len(prefix)
        c_end = m.end() - len(suffix)
        lang_hint = "en" if _is_pure_english_word(core) else ("ar" if recognizer.has_arabic(core) else "")
        token_infos.append((c_start, c_end, core, prefix, suffix, lang_hint))

    # 1. Wrong keyboard layout words (preserving sentence-internal typos like "thd" or "عقى").
    if check_layout:
        for idx_tok, (c_start, c_end, core, prefix, suffix, lang_hint) in enumerate(token_infos):
            if _spans_overlap(url_spans, c_start, c_end):
                continue
            prev_lang = token_infos[idx_tok - 1][5] if idx_tok > 0 else ""
            next_lang = token_infos[idx_tok + 1][5] if idx_tok + 1 < len(token_infos) else ""
            if lang_hint and (lang_hint == prev_lang or lang_hint == next_lang):
                if is_high_confidence_in_language_typo(core, lang_hint, custom_words=custom_words):
                    continue
            full_token = prefix + core + suffix
            rep, target = recognizer.recognize(full_token)
            if rep is not None and target is not None:
                msg = (
                    "تبديل تخطيط إلى الإنجليزية"
                    if target == "en"
                    else "تبديل تخطيط إلى العربية"
                )
                add_issue(
                    SpellIssue(
                        start=c_start - len(prefix),
                        end=c_end + len(suffix),
                        original=full_token,
                        suggestions=(rep,),
                        kind="layout",
                        language=target,
                        message=msg,
                        auto_fix=True,
                    )
                )

    # 2. Sentence-level Arabic & English rules.
    for pattern, fixed_phrase, msg in _ARABIC_PHRASE_RULES:
        for m in pattern.finditer(text):
            if m.group(0) != fixed_phrase:
                add_issue(
                    SpellIssue(
                        start=m.start(),
                        end=m.end(),
                        original=m.group(0),
                        suggestions=(fixed_phrase,),
                        kind="sentence",
                        language="ar",
                        message=msg,
                        auto_fix=True,
                    )
                )

    for m in _DETACHED_WAW_RE.finditer(text):
        word_after = m.group(1)
        if (
            word_after in COMMON_ARABIC_TYPOS
            or _is_valid_arabic(word_after, custom_words)
            or word_after in ("الله",)
        ):
            fixed_after = COMMON_ARABIC_TYPOS.get(word_after, word_after)
            joined = "و" + fixed_after
            add_issue(
                SpellIssue(
                    start=m.start(),
                    end=m.end(),
                    original=m.group(0),
                    suggestions=(joined,),
                    kind="sentence",
                    language="ar",
                    message=f"تُوصل واو العطف بالكلمة: «{joined}»",
                    auto_fix=True,
                )
            )

    cap_starts = {m.start(1): m.group(1) for m in _SENTENCE_CAP_RE.finditer(text)}
    for m in _EN_ARTICLE_RE.finditer(text):
        if _spans_overlap(url_spans, m.start(), m.end()):
            continue
        art, nxt = m.group(1), m.group(2)
        expected = _expected_en_article(nxt)
        if expected is None or art.casefold() == expected:
            continue
        fixed_art = expected.capitalize() if (art[0].isupper() or m.start(1) in cap_starts) else expected
        add_issue(
            SpellIssue(
                start=m.start(1),
                end=m.end(1),
                original=art,
                suggestions=(fixed_art,),
                kind="sentence",
                language="en",
                message=f"Article agreement: use '{fixed_art} {nxt}'",
                auto_fix=True,
            )
        )

    for m in _MODAL_OF_RE.finditer(text):
        modal = m.group(1)
        fixed = f"{modal} have"
        add_issue(
            SpellIssue(
                start=m.start(),
                end=m.end(),
                original=m.group(0),
                suggestions=(fixed,),
                kind="sentence",
                language="en",
                message=f"Use '{fixed}' instead of '{m.group(0)}'",
                auto_fix=True,
            )
        )

    for m in _REPEAT_WORD_RE.finditer(text):
        if _spans_overlap(url_spans, m.start(), m.end()):
            continue
        first = m.group(1)
        low = first.casefold()
        if low in _REPEATED_EN_ALLOW or first in _REPEATED_AR_ALLOW:
            continue
        lang = "en" if first.isascii() else "ar"
        msg = "كلمة مكررة" if lang == "ar" else "Repeated word"
        add_issue(
            SpellIssue(
                start=m.start(),
                end=m.end(),
                original=m.group(0),
                suggestions=(first,),
                kind="sentence",
                language=lang,
                message=msg,
                auto_fix=True,
            )
        )

    for m in _STANDALONE_I_RE.finditer(text):
        if _spans_overlap(url_spans, m.start(), m.end()):
            continue
        line_start = text.rfind("\n", 0, m.start()) + 1
        line_end = text.find("\n", m.end())
        line = text[line_start : (len(text) if line_end == -1 else line_end)]
        if _CODE_LINE_HINT_RE.search(line):
            continue
        add_issue(
            SpellIssue(
                start=m.start(),
                end=m.end(),
                original="i",
                suggestions=("I",),
                kind="sentence",
                language="en",
                message="Capitalize pronoun 'I'",
                auto_fix=True,
            )
        )

    # 3. Word-level spelling (combining sentence-start capitalization for EN words if applicable).
    for c_start, c_end, core, _p, _s, _lang_hint in token_infos:
        if _spans_overlap(occupied, c_start, c_end) or _spans_overlap(url_spans, c_start, c_end):
            continue
        lang, suggestions, auto_fix = suggest_word(
            core,
            custom_words=custom_words,
            limit=5,
            live_mode=False,
        )
        if suggestions and lang is not None:
            if c_start in cap_starts and lang == "en" and suggestions[0] and suggestions[0][0].islower():
                suggestions = [suggestions[0][0].upper() + suggestions[0][1:], *suggestions[1:]]
            msg = "خطأ إملائي" if lang == "ar" else "Spelling issue"
            add_issue(
                SpellIssue(
                    start=c_start,
                    end=c_end,
                    original=core,
                    suggestions=tuple(suggestions),
                    kind="spelling",
                    language=lang,
                    message=msg,
                    auto_fix=auto_fix,
                )
            )
            continue
        if (
            c_start in cap_starts
            and core.isascii()
            and _is_pure_english_word(core)
            and core.islower()
            and (len(core) >= 2 or core in ("a", "i"))
            and _is_valid_english(core, custom_words)
        ):
            capped = core[0].upper() + core[1:]
            add_issue(
                SpellIssue(
                    start=c_start,
                    end=c_end,
                    original=core,
                    suggestions=(capped,),
                    kind="sentence",
                    language="en",
                    message="Capitalize start of sentence",
                    auto_fix=True,
                )
            )

    # 4. Punctuation & whitespace cleanup rules (skipping URLs and overlapping tokens).
    for m in _EN_PUNC_IN_ARABIC_RE.finditer(text):
        punc = m.group(1)
        rep = "،" if punc == "," else "؟"
        if not _spans_overlap(url_spans, m.start(), m.end()):
            add_issue(
                SpellIssue(
                    start=m.start(),
                    end=m.end(),
                    original=m.group(0),
                    suggestions=(rep,),
                    kind="sentence",
                    language="ar",
                    message=f"استخدم علامة الترقيم العربية «{rep}»",
                    auto_fix=True,
                )
            )

    for m in _SPACE_BEFORE_PUNC_RE.finditer(text):
        if _spans_overlap(url_spans, m.start(), m.end()):
            continue
        punc = m.group(1)
        lang = "ar" if punc in "،؛؟" or ARABIC_LETTER_RE.search(text[max(0, m.start() - 12) : m.start()]) else "en"
        add_issue(
            SpellIssue(
                start=m.start(),
                end=m.end(),
                original=m.group(0),
                suggestions=(punc,),
                kind="sentence",
                language=lang,
                message="مسافة زائدة قبل علامة الترقيم" if lang == "ar" else "Extra space before punctuation",
                auto_fix=True,
            )
        )

    for m in _MISSING_SPACE_AFTER_PUNC_RE.finditer(text):
        if _spans_overlap(url_spans, m.start(), m.end()):
            continue
        punc, nxt = m.group(1), m.group(2)
        lang = "ar" if punc in "،؛؟" or ARABIC_LETTER_RE.search(nxt) else "en"
        add_issue(
            SpellIssue(
                start=m.start(),
                end=m.end(),
                original=m.group(0),
                suggestions=(f"{punc} {nxt}",),
                kind="sentence",
                language=lang,
                message="أضف مسافة بعد علامة الترقيم" if lang == "ar" else "Add space after punctuation",
                auto_fix=True,
            )
        )

    for m in _MULTI_SPACE_RE.finditer(text):
        if _spans_overlap(url_spans, m.start(), m.end()):
            continue
        lang = "ar" if ARABIC_LETTER_RE.search(text[max(0, m.start() - 12) : m.end() + 12]) else "en"
        add_issue(
            SpellIssue(
                start=m.start(),
                end=m.end(),
                original=m.group(0),
                suggestions=(" ",),
                kind="sentence",
                language=lang,
                message="مسافات زائدة بين الكلمات" if lang == "ar" else "Multiple consecutive spaces",
                auto_fix=True,
            )
        )

    issues.sort(key=lambda item: (item.start, item.end))
    chars = list(text)
    for item in reversed(issues):
        if item.auto_fix and item.suggestions:
            chars[item.start : item.end] = list(item.suggestions[0])
    corrected = "".join(chars)
    return TextCheckResult(original=text, corrected=corrected, issues=tuple(issues))


def correct_text(
    text: str,
    *,
    custom_words: set[str] | None = None,
    check_layout: bool = True,
) -> str:
    """Apply all high-confidence layout, sentence, and spelling fixes to text."""
    return check_text(
        text,
        custom_words=custom_words,
        check_layout=check_layout,
    ).corrected
