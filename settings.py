"""Persistent configuration and personal dictionary management for Multilang."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
import json
from pathlib import Path
import tempfile

CONFIG_DIR_ENV = "MULTILANG_CONFIG_DIR"


def settings_path(config_dir: str | Path | None = None) -> Path:
    """Return the platform-appropriate path for the user's settings.json file."""
    if config_dir is not None:
        base_dir = Path(config_dir)
    else:
        override = os.environ.get(CONFIG_DIR_ENV)
        if override:
            base_dir = Path(override)
        elif os.name == "nt":
            appdata = os.environ.get("APPDATA")
            base_dir = (
                Path(appdata) / "Multilang"
                if appdata
                else Path.home() / "AppData" / "Roaming" / "Multilang"
            )
        else:
            xdg_config = os.environ.get("XDG_CONFIG_HOME")
            config_root = Path(xdg_config) if xdg_config else Path.home() / ".config"
            base_dir = config_root / "multilang"
    return base_dir / "settings.json"


def normalize_custom_word(word: str) -> str | None:
    """Normalize a personal dictionary entry or return None if invalid."""
    if not isinstance(word, str):
        return None
    cleaned = word.strip()
    if not cleaned or len(cleaned) > 64 or any(ch.isspace() for ch in cleaned):
        return None
    return cleaned.casefold()


def _coerce_bool(value: object, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    return default


@dataclass
class AppSettings:
    """User preferences persisted between Multilang sessions."""

    auto_layout_switch: bool = True
    spellcheck_enabled: bool = True
    spellcheck_sentence_context: bool = True
    custom_dictionary: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        normalized: list[str] = []
        seen: set[str] = set()
        for entry in self.custom_dictionary:
            word = normalize_custom_word(entry)
            if word and word not in seen:
                seen.add(word)
                normalized.append(word)
        normalized.sort()
        self.custom_dictionary = normalized

    def custom_word_set(self) -> set[str]:
        """Return the set of normalized casefolded personal dictionary words."""
        return set(self.custom_dictionary)

    def has_custom_word(self, word: str) -> bool:
        """Return True when the normalized word exists in the personal dictionary."""
        normalized = normalize_custom_word(word)
        return normalized is not None and normalized in self.custom_word_set()

    def add_custom_word(self, word: str) -> bool:
        """Add a normalized word to the personal dictionary, returning True if newly added."""
        normalized = normalize_custom_word(word)
        if normalized is None or normalized in self.custom_word_set():
            return False
        self.custom_dictionary = sorted([*self.custom_dictionary, normalized])
        return True

    def remove_custom_word(self, word: str) -> bool:
        """Remove a normalized word from the personal dictionary if present."""
        normalized = normalize_custom_word(word)
        if normalized is None or normalized not in self.custom_word_set():
            return False
        self.custom_dictionary = [w for w in self.custom_dictionary if w != normalized]
        return True

    def to_dict(self) -> dict[str, object]:
        return {
            "auto_layout_switch": bool(self.auto_layout_switch),
            "spellcheck_enabled": bool(self.spellcheck_enabled),
            "spellcheck_sentence_context": bool(self.spellcheck_sentence_context),
            "custom_dictionary": list(self.custom_dictionary),
        }

    @classmethod
    def from_dict(cls, data: object) -> AppSettings:
        if not isinstance(data, dict):
            return cls()
        raw_dict = data.get("custom_dictionary")
        custom_words = (
            [entry for entry in raw_dict if isinstance(entry, str)]
            if isinstance(raw_dict, list)
            else []
        )
        return cls(
            auto_layout_switch=_coerce_bool(data.get("auto_layout_switch"), True),
            spellcheck_enabled=_coerce_bool(data.get("spellcheck_enabled"), True),
            spellcheck_sentence_context=_coerce_bool(
                data.get("spellcheck_sentence_context"), True
            ),
            custom_dictionary=custom_words,
        )


def load_settings(path: str | Path | None = None) -> AppSettings:
    """Load persisted settings from disk, falling back to safe defaults on errors."""
    target = Path(path) if path is not None else settings_path()
    try:
        raw = target.read_text(encoding="utf-8")
        payload = json.loads(raw)
    except (OSError, ValueError):
        return AppSettings()
    return AppSettings.from_dict(payload)


def save_settings(settings: AppSettings, path: str | Path | None = None) -> Path:
    """Atomically write settings to disk and return the saved file path."""
    target = Path(path) if path is not None else settings_path()
    parent = target.parent
    parent.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        try:
            os.chmod(parent, 0o700)
        except OSError:
            pass

    serialized = json.dumps(settings.to_dict(), ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".settings.", suffix=".tmp", dir=str(parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
        if os.name == "posix":
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
        os.replace(tmp_path, target)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return target
