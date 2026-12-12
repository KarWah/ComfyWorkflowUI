"""Settings: config.json, overridden by config.local.json (not in git)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load() -> dict:
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    local = ROOT / "config.local.json"
    if local.exists():
        cfg.update(json.loads(local.read_text(encoding="utf-8")))
    return cfg


def path(value: str) -> Path:
    """A path from the settings; relative ones start at the project folder."""
    p = Path(value).expanduser()
    return p if p.is_absolute() else ROOT / p


CFG = load()
OUTPUT = path(CFG["output_dir"])
DATA = path(CFG["data_dir"])
LIBRARY = ROOT / "library"
WEB = ROOT / "web"
