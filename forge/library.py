"""
The library: what can be drawn.

  library/entries/*.json   the entries that ship with the project (any file name works)
  data/entries.json        entries made on the page
  data/recipes.json        your settings per entry

An entry needs a name, a format and a brief. Everything else is optional.
Files are re-read when they change, so edits show up without a restart.
"""
import json
import re
import threading
import unicodedata

from .config import DATA, LIBRARY, ROOT

_lock = threading.RLock()
_cache = {}
ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,79}")


def read(path, default):
    """JSON from disk, cached until the file changes."""
    if not path.exists():
        return default
    stamp = path.stat().st_mtime_ns
    hit = _cache.get(path)
    if not hit or hit[0] != stamp:
        try:
            hit = (stamp, json.loads(path.read_text(encoding="utf-8")))
        except json.JSONDecodeError as e:
            raise ValueError(f"{path.name} is not valid JSON: line {e.lineno}, {e.msg}")
        _cache[path] = hit
    return hit[1]


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def kinds():
    return read(LIBRARY / "kinds.json", {})


def formats():
    return read(LIBRARY / "formats.json", {})


def themes():
    return read(LIBRARY / "themes.json", {})


def features():
    return read(LIBRARY / "features.json", {})


def guards():
    return read(LIBRARY / "guards.json", {})


def loras():
    """The shipped LoRA list plus your own in data/loras.json."""
    return read(LIBRARY / "loras.json", []) + read(DATA / "loras.json", [])


def slug(name: str) -> str:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower().replace("'", "")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:80]


def check_entry(e: dict) -> dict:
    """The entry with defaults filled in, or a ValueError that says what is wrong."""
    if not isinstance(e, dict) or not str(e.get("name", "")).strip():
        raise ValueError("An entry needs a name")
    e = dict(e)
    e["id"] = e.get("id") or slug(e["name"])
    where = f"Entry “{e['name']}”"
    if not ID_RE.fullmatch(e["id"]):
        raise ValueError(f"{where}: the id may only use a-z, 0-9 and dashes")
    e.setdefault("format", "card")
    fmt = formats().get(e["format"])
    if not fmt:
        raise ValueError(f"{where}: unknown format “{e['format']}”. Known: {', '.join(formats())}")
    e["kind"] = e.get("kind") or fmt["kinds"][0]
    if e["kind"] not in fmt["kinds"]:
        raise ValueError(f"{where}: kind “{e['kind']}” does not go with {e['format']}. Use: {', '.join(fmt['kinds'])}")
    if e.get("theme") and e["theme"] not in themes():
        raise ValueError(f"{where}: unknown theme “{e['theme']}”. Known: {', '.join(themes())}")
    e.setdefault("theme", "")
    e.setdefault("brief", "")
    e.setdefault("details", {})
    return e


def entries() -> dict:
    """Every entry by id. A later file may replace an entry from an earlier one."""
    out = {}
    for path in sorted((LIBRARY / "entries").glob("*.json")):
        for e in read(path, []):
            e = check_entry(e)
            out[e["id"]] = e
    for e in read(DATA / "entries.json", []):
        e = check_entry(e)
        out[e["id"]] = {**e, "own": True}
    return out


def add_entry(data: dict) -> dict:
    with _lock:
        allowed = ("id", "name", "format", "kind", "theme", "brief", "camera", "details")
        e = check_entry({k: data[k] for k in allowed if data.get(k)})
        if e["id"] in entries():
            raise ValueError(f"There is already an entry called {e['id']}")
        write(DATA / "entries.json", read(DATA / "entries.json", []) + [e])
        return e


def remove_entry(entry_id: str):
    with _lock:
        own = read(DATA / "entries.json", [])
        keep = [e for e in own if (e.get("id") or slug(e["name"])) != entry_id]
        if len(keep) == len(own):
            raise ValueError("Only entries made on the page can be removed here")
        write(DATA / "entries.json", keep)


def recipe(entry_id: str) -> dict:
    return read(DATA / "recipes.json", {}).get(entry_id, {})


def save_recipe(entry_id: str, data: dict):
    with _lock:
        write(DATA / "recipes.json", {**read(DATA / "recipes.json", {}), entry_id: data})


def asset(rel: str):
    """A file inside assets/, or None."""
    path = (ROOT / rel).resolve()
    return path if path.is_relative_to((ROOT / "assets").resolve()) and path.is_file() else None
