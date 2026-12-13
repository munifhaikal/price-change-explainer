"""One settings loader for everyone (SUBMISSION.md 3.3 rule 6).

Order: environment variables (developers, including a local .env file), then
%APPDATA%\\PriceChangeExplainer\\settings.json (the installed program). The names are the
same as in .env.example. The key is never logged or sent to the browser in full.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "PriceChangeExplainer"
DEFAULT_MODEL = "gpt-6-luna"  # OpenAI; compared with gpt-6.1-terra in submission/evaluation.md
NAMES = ("LLM_API_KEY", "LLM_MODEL", "EXPORTS_DIR", "COMPANY_DIR")


def settings_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / APP_NAME / "settings.json"


def _read_dotenv(path: Path) -> dict[str, str]:
    values = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip().strip('"').strip("'")
    return values


@dataclass
class Settings:
    llm_api_key: str = ""
    llm_model: str = DEFAULT_MODEL
    exports_dir: str = ""
    company_dir: str = ""

    def masked_key(self) -> str:
        return ("****" + self.llm_api_key[-4:]) if len(self.llm_api_key) >= 8 else ""


def load(project_root: Path | None = None) -> Settings:
    root = project_root or Path(__file__).resolve().parent.parent
    dotenv = _read_dotenv(root / ".env")
    stored = {}
    sp = settings_path()
    if sp.is_file():
        try:
            stored = json.loads(sp.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            stored = {}

    def pick(name: str) -> str:
        return os.environ.get(name) or dotenv.get(name) or str(stored.get(name, "") or "")

    return Settings(
        llm_api_key=pick("LLM_API_KEY"),
        llm_model=pick("LLM_MODEL") or DEFAULT_MODEL,
        exports_dir=pick("EXPORTS_DIR"),
        company_dir=pick("COMPANY_DIR"),
    )


def resource_root() -> Path:
    """Folder holding read-only resources (prompts, web page, sample data).

    From source it is the project folder; in the installed program PyInstaller unpacks
    them to sys._MEIPASS.
    """
    import sys

    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def sample_dirs() -> tuple[str, str]:
    base = resource_root() / "sample_data"
    return str(base / "exports"), str(base / "company_files")


def save(values: dict) -> Path:
    """Write settings.json in the user's own data folder. Only known names are stored."""
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    current = {}
    if path.is_file():
        try:
            current = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            current = {}
    for name in NAMES:
        if name in values and values[name] is not None:
            current[name] = str(values[name])
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(current, indent=2), encoding="utf-8")
    tmp.replace(path)
    return path


def is_configured(s: Settings) -> bool:
    return bool(s.llm_api_key and s.exports_dir and s.company_dir)
