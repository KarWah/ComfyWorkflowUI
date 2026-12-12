"""Talks to ComfyUI over its HTTP API. Nothing is read from ComfyUI's folders."""
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from .config import CFG

URL = CFG["comfy_url"].rstrip("/")
_options = {}


class ComfyError(RuntimeError):
    pass


def _call(path: str, body=None, timeout=10) -> bytes:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(URL + path, data=data, headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def online() -> bool:
    try:
        _call("/system_stats", timeout=1.5)
        return True
    except OSError:
        return False


def _installed(node: str, field: str):
    """The files ComfyUI offers for a loader node, or None while it is offline."""
    hit = _options.get(node)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    try:
        spec = json.loads(_call(f"/object_info/{node}"))[node]["input"]["required"][field]
    except (OSError, KeyError, ValueError):
        return None
    names = spec[0] if isinstance(spec[0], list) else spec[1].get("options", [])
    _options[node] = (time.time(), names)
    return names


def models():
    return _installed("CheckpointLoaderSimple", "ckpt_name")


def loras():
    return _installed("LoraLoader", "lora_name")


def upscalers():
    return _installed("UpscaleModelLoader", "model_name")


def render(graph: dict, output_node: str, on_progress, cancelled):
    """Queues a graph and waits for its picture (bytes). Returns None when cancelled."""
    client = uuid.uuid4().hex
    try:
        prompt_id = json.loads(_call("/prompt", {"prompt": graph, "client_id": client}))["prompt_id"]
    except urllib.error.HTTPError as e:
        raise ComfyError("ComfyUI rejected the workflow: " + _reason(e.read()))
    except OSError:
        raise ComfyError(f"ComfyUI is not reachable at {URL}")

    done = threading.Event()
    threading.Thread(target=_watch, args=(client, on_progress, done), daemon=True).start()
    missing = 0
    try:
        while True:
            if cancelled():
                _call("/queue", {"delete": [prompt_id]})
                _call("/interrupt", {"prompt_id": prompt_id})
                return None
            time.sleep(0.8)
            try:
                result = json.loads(_call(f"/history/{prompt_id}")).get(prompt_id)
                waiting = prompt_id in _call("/queue").decode()
            except OSError:
                result, waiting = None, False
            if result:
                break
            # A busy graphics card can take many minutes: only give up once the job is really gone
            missing = 0 if waiting else missing + 1
            if missing > 15:
                raise ComfyError("ComfyUI dropped the render without a result")
    finally:
        done.set()

    images = (result.get("outputs", {}).get(output_node) or {}).get("images") or []
    if not images:
        errors = [m[1].get("exception_message", "") for m in result.get("status", {}).get("messages", [])
                  if m[0] == "execution_error"]
        raise ComfyError("No picture came back. " + (errors[0][:300] if errors else ""))
    query = urllib.parse.urlencode({k: images[0].get(k, "") for k in ("filename", "subfolder", "type")})
    return _call(f"/view?{query}", timeout=60)


def _reason(raw: bytes) -> str:
    """The readable part of ComfyUI's validation answer."""
    try:
        data = json.loads(raw)
        details = [f"{n['class_type']}: {e.get('details') or e['message']}"
                   for n in (data.get("node_errors") or {}).values() for e in n["errors"]]
        return "; ".join(details)[:400] or data["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return raw.decode("utf-8", "ignore")[:300]


def _watch(client: str, on_progress, done):
    """Step progress over the websocket. Optional: without websocket-client there is no percentage."""
    try:
        import websocket
        ws = websocket.create_connection(f"{URL.replace('http', 'ws', 1)}/ws?clientId={client}", timeout=2)
    except Exception:
        return
    try:
        while not done.is_set():
            try:
                msg = ws.recv()
            except websocket.WebSocketTimeoutException:
                continue
            except Exception:
                return
            if isinstance(msg, str):
                m = json.loads(msg)
                if m.get("type") == "progress":
                    on_progress(m["data"].get("value", 0), m["data"].get("max", 1))
    finally:
        ws.close()
