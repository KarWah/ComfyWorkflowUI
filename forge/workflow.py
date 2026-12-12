"""
Fills a ComfyUI workflow (API format) with one render's settings.

Nodes are found by title, not by number, so any workflow can be plugged in: rename the
nodes in ComfyUI and export it in API format. Titles:

  @prompt  @guard       the two text encoders                           (required)
  @base                 the first sampler                               (required)
  @output               a Preview Image or Save Image node              (required)
  @checkpoint           checkpoint loader; needed for the model and LoRA pickers
  @size                 empty latent
  @refine               second sampler (detail pass)
  @upscale_model  @upscale  @scale
                        model upscale; replaced by a plain resize if that upscaler is not installed
"""
import copy
import json

REQUIRED = ("@prompt", "@guard", "@base", "@output")
UPSCALER_FACTOR = 4     # 4x upscalers are the norm; the fallback resize has to match


def titles(graph: dict) -> dict:
    """{"@prompt": node id, ...}"""
    out = {}
    for nid, node in graph.items():
        title = (node.get("_meta") or {}).get("title", "").strip()
        if title.startswith("@"):
            out[title] = nid
    return out


def load(path) -> dict:
    if not path.exists():
        raise ValueError(f"Workflow not found: {path}")
    graph = json.loads(path.read_text(encoding="utf-8"))
    if "nodes" in graph:
        raise ValueError("This workflow is in ComfyUI's editor format. Export it in API format instead.")
    missing = [t for t in REQUIRED if t not in titles(graph)]
    if missing:
        raise ValueError(f"The workflow has no node titled {', '.join(missing)}")
    return graph


def _set(node: dict, **values):
    """Sets only the inputs the node really has, so both KSampler types work."""
    for key, value in values.items():
        if key in node["inputs"]:
            node["inputs"][key] = value


def _relink(graph: dict, old: list, new: list):
    for node in graph.values():
        for key, value in node["inputs"].items():
            if value == old:
                node["inputs"][key] = list(new)


def _add_loras(graph: dict, checkpoint: str, loras: list):
    """checkpoint -> lora -> lora -> everything that used the checkpoint's model and clip."""
    if not loras:
        return
    ids = [f"lora_{i}" for i in range(len(loras))]
    _relink(graph, [checkpoint, 0], [ids[-1], 0])
    _relink(graph, [checkpoint, 1], [ids[-1], 1])
    source = checkpoint
    for nid, lora in zip(ids, loras):
        graph[nid] = {"class_type": "LoraLoader", "_meta": {"title": lora["name"]}, "inputs": {
            "lora_name": lora["file"], "strength_model": lora["strength"], "strength_clip": lora["strength"],
            "model": [source, 0], "clip": [source, 1]}}
        source = nid


def build(template: dict, job: dict, upscalers=None) -> dict:
    """job: prompt, guard, seed, size, steps, refine_steps, cfg, denoise, model, loras.
    upscalers: the installed upscale models, or None when unknown."""
    graph = copy.deepcopy(template)
    at = titles(graph)

    def node(title):
        return graph[at[title]]

    _set(node("@prompt"), text=job["prompt"])
    _set(node("@guard"), text=job["guard"])
    _set(node("@base"), seed=job["seed"], noise_seed=job["seed"], steps=job["steps"], end_at_step=job["steps"],
         cfg=job["cfg"])
    if "@size" in at:
        _set(node("@size"), width=job["size"][0], height=job["size"][1])
    if "@refine" in at:
        _set(node("@refine"), seed=job["seed"] + 1, noise_seed=job["seed"] + 1, steps=job["refine_steps"],
             denoise=job["denoise"], cfg=job["cfg"])
    if "@checkpoint" in at:
        if job.get("model"):
            _set(node("@checkpoint"), ckpt_name=job["model"])
        _add_loras(graph, at["@checkpoint"], job["loras"])

    if upscalers is not None and {"@upscale_model", "@upscale", "@scale"} <= at.keys() \
            and node("@upscale_model")["inputs"]["model_name"] not in upscalers:
        scale = node("@scale")["inputs"]
        scale["image"] = node("@upscale")["inputs"]["image"]
        scale["scale_by"] = round(scale["scale_by"] * UPSCALER_FACTOR, 3)
        del graph[at["@upscale"]], graph[at["@upscale_model"]]
    return graph
