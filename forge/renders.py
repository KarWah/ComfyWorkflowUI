"""The render queue and the pictures in output/."""
import json
import logging
import random
import re
import threading
import time
from datetime import datetime

from . import comfy, director, framing, library, workflow
from .config import CFG, OUTPUT, path

log = logging.getLogger("forge")
FILE_RE = re.compile(r"[\w-]+\.png")


# ---------------------------------------------------------------- pictures

def folder(entry_id: str):
    if not library.ID_RE.fullmatch(entry_id):
        raise ValueError("bad id")
    return OUTPUT / "renders" / entry_id


def render_file(entry_id: str, name: str):
    if not FILE_RE.fullmatch(name or ""):
        raise ValueError("bad file name")
    return folder(entry_id) / name


def listing(entry_id: str) -> list:
    out = []
    for png in sorted(folder(entry_id).glob("*.png"), reverse=True):
        meta = png.with_suffix(".json")
        out.append({**(json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}),
                    "file": png.name, "url": f"/renders/{entry_id}/{png.name}"})
    return out


def update_meta(entry_id: str, name: str, **values):
    meta = render_file(entry_id, name).with_suffix(".json")
    if not meta.exists():
        raise ValueError("no such render")
    data = {**json.loads(meta.read_text(encoding="utf-8")), **values}
    meta.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def delete(entry_id: str, name: str):
    png = render_file(entry_id, name)
    for f in (png, png.with_suffix(".json")):
        f.unlink(missing_ok=True)


def export_path(entry: dict):
    return OUTPUT / "exports" / entry["format"] / f"{entry['id']}.png"


def export(entry: dict, name: str, **crop):
    """The finished picture goes to output/exports; the one it replaces is kept in output/replaced."""
    source = render_file(entry["id"], name)
    if not source.exists():
        raise ValueError("no such render")
    picture = framing.export(source, library.formats()[entry["format"]], **crop)
    dest = export_path(entry)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        old = OUTPUT / "replaced" / f"{entry['id']}_{datetime.now():%Y%m%d_%H%M%S_%f}.png"
        old.parent.mkdir(parents=True, exist_ok=True)
        dest.replace(old)
    picture.save(dest)
    update_meta(entry["id"], name, exported=crop)
    return dest


# ---------------------------------------------------------------- models and LoRAs

def _by_name(files) -> dict:
    """{"file.safetensors": "sub\\folder\\file.safetensors"}: people sort their models differently,
    so files are matched by name and the subfolder is whatever this ComfyUI says."""
    return {re.split(r"[\\/]", f)[-1]: f for f in files or []}


def model_choices() -> list:
    """The configured models that are installed; if none are, everything ComfyUI has."""
    have = comfy.models()
    if have is None:
        return CFG["models"]
    found = _by_name(have)
    listed = [{**m, "file": found[m["file"]]} for m in CFG["models"] if m["file"] in found]
    return listed or [{"file": f, "name": name.rsplit(".", 1)[0], "note": ""} for name, f in found.items()]


def default_model() -> str:
    choices = model_choices()
    if not choices:
        raise ValueError("ComfyUI has no checkpoint installed")
    return choices[0]["file"]


def lora_choices() -> list:
    """The LoRAs from library/loras.json and data/loras.json that are installed."""
    have = comfy.loras()
    found = _by_name(have)
    return [{k: l.get(k, "") for k in ("id", "name", "note", "strength")} for l in library.loras()
            if have is None or l["file"] in found]


def with_real_paths(loras: list) -> list:
    found = _by_name(comfy.loras())
    return [{**l, "file": found.get(l["file"], l["file"])} for l in loras]


# ---------------------------------------------------------------- queue

class Queue:
    """One render at a time, in a background thread."""

    def __init__(self):
        self.lock = threading.Lock()
        self.jobs, self.current = [], None
        self.progress, self.error = 0.0, None
        self.done = self.total = 0
        self.stop = False

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def add(self, entry_id: str, recipe: dict, count) -> int:
        try:
            count = max(1, min(32, int(count)))
        except (TypeError, ValueError):
            count = 1
        base = recipe.get("seed") if recipe.get("lock_seed") else None
        with self.lock:
            if not self.jobs and not self.current:
                self.done = self.total = 0
            for i in range(count):
                self.jobs.append((entry_id, recipe, base + i if base else random.randint(10 ** 9, 10 ** 14)))
            self.total += count
        return count

    def cancel(self):
        with self.lock:
            self.jobs.clear()
            self.stop = self.current is not None
            self.total = self.done + (1 if self.current else 0)

    def status(self) -> dict:
        with self.lock:
            return {"running": bool(self.current or self.jobs), "done": self.done, "total": self.total,
                    "current": self.current, "progress": round(self.progress, 2), "error": self.error}

    def _loop(self):
        while True:
            with self.lock:
                job = self.jobs.pop(0) if self.jobs else None
                self.current, self.progress, self.stop = job and job[0], 0.0, False
            if not job:
                time.sleep(0.3)
                continue
            try:
                self._run(*job)
            except Exception as e:
                if not isinstance(e, (comfy.ComfyError, ValueError)):
                    log.exception("Render failed")
                with self.lock:
                    self.error = {"entry": job[0], "text": str(e), "time": time.time()}
            finally:
                with self.lock:
                    self.done += 1
                    self.current = None

    def _on_progress(self, value, top):
        self.progress = value / max(1, top)

    def _run(self, entry_id: str, recipe: dict, seed: int):
        entry = library.entries()[entry_id]
        fmt = library.formats()[entry["format"]]
        made = director.compose(entry, recipe, seed)
        template = workflow.load(path(CFG["workflow"]))
        model = recipe["model"] or default_model()
        graph = workflow.build(template, {
            "prompt": made["prompt"], "guard": made["guard"], "loras": with_real_paths(made["loras"]),
            "seed": seed, "size": fmt["render"], "model": model,
            **{k: recipe[k] for k in ("steps", "refine_steps", "cfg", "denoise")}}, comfy.upscalers())
        data = comfy.render(graph, workflow.titles(template)["@output"], self._on_progress, lambda: self.stop)
        if data is None:        # cancelled
            return
        png = folder(entry_id) / f"{datetime.now():%Y%m%d_%H%M%S}_{seed}.png"
        framing.save_clean(data, png)
        png.with_suffix(".json").write_text(json.dumps({
            "seed": seed, "created": datetime.now().isoformat(timespec="seconds"), "prompt": made["prompt"],
            "model": model, "recipe": recipe}, indent=1, ensure_ascii=False), encoding="utf-8")
        log.info("Rendered %s (seed %s)", entry_id, seed)
