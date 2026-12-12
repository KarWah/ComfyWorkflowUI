"""
Comfy Workflow UI. Run `python server.py` and open http://127.0.0.1:5070

A small HTTP server around the forge package: pages and pictures on GET, changes on POST.
"""
import json
import logging
import random
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote, urlsplit

from forge import comfy, director, library, renders
from forge.config import CFG, WEB

log = logging.getLogger("forge")
queue = renders.Queue()
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".png": "image/png"}
NUMBERS = {"steps": (35, 5, 80, int), "refine_steps": (30, 5, 80, int),     # default, lowest, highest
           "cfg": (4.5, 1, 12, float), "denoise": (0.5, 0.1, 0.9, float)}


# ---------------------------------------------------------------- recipes

def number(value, default, low, high, cast):
    try:
        return max(low, min(high, cast(value)))
    except (TypeError, ValueError):
        return default


def clean_recipe(entry: dict, data: dict) -> dict:
    """A complete recipe from saved settings or from the page: unknown keys out, limits applied."""
    kinds = library.formats()[entry["format"]]["kinds"]
    kind = data.get("kind") if data.get("kind") in kinds else entry["kind"]
    features = director.defaults(entry, kind)
    given = data.get("features") if isinstance(data.get("features"), dict) else {}
    features.update({k: str(v) for k, v in given.items() if k in features})

    def text(key, default=""):
        return data[key] if isinstance(data.get(key), str) else default

    loras = [{"id": str(l.get("id")), "strength": number(l.get("strength"), 0.6, 0, 1.2, float)}
             for l in data.get("loras") or [] if isinstance(l, dict)]
    return {"kind": kind, "brief": text("brief", entry["brief"]), "features": features,
            "fill": data.get("fill") if data.get("fill") in director.FILL else "scene",
            "extra": text("extra"), "avoid": text("avoid"), "model": text("model"), "loras": loras[:3],
            "seed": number(data.get("seed"), None, 1, 10 ** 15, int), "lock_seed": bool(data.get("lock_seed")),
            **{k: number(data.get(k), *rule) for k, rule in NUMBERS.items()}}


def save_recipe(entry: dict, recipe: dict):
    """Only what differs from the defaults is kept, so a better library reaches every entry."""
    base = clean_recipe(entry, {"kind": recipe["kind"]})
    keep = {k: v for k, v in recipe.items() if k not in ("features", "kind") and v != base[k]}
    if recipe["kind"] != entry["kind"]:
        keep["kind"] = recipe["kind"]
    changed = {k: v for k, v in recipe["features"].items() if v != base["features"][k]}
    if changed:
        keep["features"] = changed
    library.save_recipe(entry["id"], keep)


def entry_view(entry: dict, kind: str = None) -> dict:
    """Everything the editor needs. Asking for another kind starts from that kind's defaults."""
    saved = library.recipe(entry["id"])
    if kind and kind != saved.get("kind", entry["kind"]):
        saved = {**saved, "kind": kind, "features": {}}
    recipe = clean_recipe(entry, saved)
    k = library.kinds()[recipe["kind"]]
    return {"entry": entry, "recipe": recipe, "format": library.formats()[entry["format"]],
            "exported": renders.export_path(entry).exists(),
            "slots": [{"name": s, "lines": director.pool(s, entry, k)} for s in director.SLOTS[k["features"]]]}


def library_view() -> dict:
    rows = []
    for e in library.entries().values():
        d = renders.folder(e["id"])
        rows.append({**{k: e[k] for k in ("id", "name", "format", "theme")}, "own": bool(e.get("own")),
                     "renders": len(list(d.glob("*.png"))) if d.exists() else 0,
                     "exported": renders.export_path(e).exists()})
    return {"entries": rows, "formats": library.formats(),
            "kinds": {k: {"name": v["name"]} for k, v in library.kinds().items()},
            "themes": {k: {"name": t["name"], "color": t["color"]} for k, t in library.themes().items()}}


# ---------------------------------------------------------------- HTTP

def find(data: dict) -> dict:
    entry = library.entries().get(data.get("id", ""))
    if not entry:
        raise ValueError("unknown entry")
    return entry


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, body: bytes, ctype: str, status=200):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def json(self, data, status=200):
        self.send(json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8", status)

    def file(self, path):
        if path and path.is_file() and path.suffix in TYPES:
            return self.send(path.read_bytes(), TYPES[path.suffix])
        return self.json({"error": "not found"}, 404)

    def safely(self, action):
        try:
            action()
        except ValueError as e:         # something the user can fix
            self.json({"error": str(e)}, 400)
        except Exception as e:
            log.exception("%s failed", self.path)
            self.json({"error": str(e)}, 500)

    def do_GET(self):
        self.safely(self.get)

    def do_POST(self):
        self.safely(self.post)

    def get(self):
        url = urlsplit(self.path)
        path, q = unquote(url.path), dict(parse_qsl(url.query))
        if path in ("/", "/app.js", "/style.css"):
            return self.file(WEB / (path[1:] or "index.html"))
        if path == "/api/library":
            return self.json(library_view())
        if path == "/api/options":
            return self.json({"models": renders.model_choices(), "loras": renders.lora_choices()})
        if path == "/api/entry":
            return self.json(entry_view(find(q), q.get("kind")))
        if path == "/api/renders":
            return self.json(renders.listing(find(q)["id"]))
        if path == "/api/status":
            return self.json({**queue.status(), "comfy": comfy.online()})
        if path == "/export":
            return self.file(renders.export_path(find(q)))
        if path.startswith("/renders/") and path.count("/") == 3:
            return self.file(renders.render_file(*path.split("/")[2:]))
        if path.startswith("/assets/"):
            return self.file(library.asset(path[1:]))
        return self.json({"error": "not found"}, 404)

    def post(self):
        # A form on another website cannot send this content type
        if "application/json" not in self.headers.get("Content-Type", ""):
            return self.json({"error": "send JSON"}, 415)
        path = urlsplit(self.path).path
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if path == "/api/cancel":
            queue.cancel()
            return self.json({"ok": True})
        if path == "/api/new":
            return self.json(library.add_entry(data))
        if path == "/api/batch":
            known = library.entries()
            picks = [known[i] for i in data.get("ids", []) if i in known]
            return self.json({"queued": sum(
                queue.add(e["id"], clean_recipe(e, library.recipe(e["id"])), data.get("count", 1)) for e in picks)})

        entry, name = find(data), data.get("file", "")
        if path in ("/api/preview", "/api/save", "/api/generate"):
            recipe = clean_recipe(entry, data.get("recipe") or {})
            if path == "/api/preview":
                seed = recipe["seed"] or random.randint(10 ** 9, 10 ** 14)
                made = director.compose(entry, recipe, seed)
                return self.json({"prompt": made["prompt"], "notes": made["notes"], "seed": seed,
                                  "checks": director.check(entry, recipe)})
            save_recipe(entry, recipe)
            queued = queue.add(entry["id"], recipe, data.get("count", 1)) if path == "/api/generate" else 0
            return self.json({"queued": queued})
        if path == "/api/remove":
            library.remove_entry(entry["id"])
            return self.json({"ok": True})
        if path == "/api/rate":
            renders.update_meta(entry["id"], name, score=number(data.get("score"), 0, 0, 5, int))
            return self.json({"ok": True})
        if path == "/api/delete":
            renders.delete(entry["id"], name)
            return self.json({"ok": True})
        if path == "/api/export":
            dest = renders.export(entry, name, zoom=number(data.get("zoom"), 1.0, 1, 4, float),
                                  ox=number(data.get("ox"), 0.0, -1, 1, float),
                                  oy=number(data.get("oy"), 0.0, -1, 1, float),
                                  dim=number(data.get("dim"), 0.0, 0, 0.8, float))
            return self.json({"path": "/".join(dest.parts[-4:])})
        return self.json({"error": "not found"}, 404)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    count = len(library.entries())      # a broken library file stops here, with its name
    ThreadingHTTPServer.allow_reuse_address = sys.platform != "win32"
    try:
        server = ThreadingHTTPServer((CFG["host"], CFG["port"]), Handler)
    except OSError:
        sys.exit(f"Port {CFG['port']} is in use. Change \"port\" in config.json, or close the other copy.")
    queue.start()
    log.info("%d entries. Open http://%s:%d", count, CFG["host"], CFG["port"])
    if not comfy.online():
        log.info("ComfyUI is not running at %s. You can still browse and write briefs.", comfy.URL)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
