"""python -m unittest discover tests      (needs neither ComfyUI nor a graphics card)"""
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from unittest import mock

from PIL import Image, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server  # noqa: E402
from forge import comfy, director, framing, library, renders, workflow  # noqa: E402
from forge.config import ROOT  # noqa: E402
from tools.import_csv import convert  # noqa: E402


def entry(brief, fmt="card", kind="portrait", **more):
    return library.check_entry({"name": "Test", "format": fmt, "kind": kind, "brief": brief, **more})


def compose(brief, kind="portrait", fmt="card", seed=1, theme="", **recipe):
    e = entry(brief, fmt, kind, theme=theme)
    return director.compose(e, server.clean_recipe(e, recipe), seed)


class Library(unittest.TestCase):
    def test_every_entry_makes_a_prompt_for_every_kind(self):
        for e in library.entries().values():
            for kind in library.formats()[e["format"]]["kinds"]:
                for fill in director.FILL:
                    made = director.compose(e, server.clean_recipe(e, {"kind": kind, "fill": fill}), 3)
                    self.assertEqual(made["prompt"].count("("), made["prompt"].count(")"), e["id"])
                    self.assertNotIn(", ,", made["prompt"])

    def test_the_library_fits_together(self):
        kinds = library.kinds()
        for name, fmt in library.formats().items():
            self.assertTrue(set(fmt["kinds"]) <= kinds.keys(), name)
            self.assertTrue(all(side % 8 == 0 for side in fmt["render"]), name)
            for image in (fmt.get("frame", {}).get("image"), fmt.get("preview_frame")):
                self.assertTrue(image is None or library.asset(image), name)

    def test_a_wrong_entry_is_explained(self):
        with self.assertRaisesRegex(ValueError, "unknown format"):
            entry("x", fmt="poster")
        with self.assertRaisesRegex(ValueError, "does not go with"):
            entry("x", fmt="hero", kind="item")


class Director(unittest.TestCase):
    def test_no_people_in_scenery(self):
        made = compose("misty valley, ruined tower", "loading", "loading")
        self.assertIn("(no humans:1.3)", made["prompt"])
        self.assertNotIn("1girl", made["prompt"])
        self.assertIn("humanoid", made["guard"])

    def test_the_brief_is_not_contradicted(self):
        made = compose("1girl, solo, knight, silver hair, standing, forest, moonlight", theme="thornwood", fill="full")
        status = {n["slot"]: n["status"] for n in made["notes"]}
        for slot in ("setting", "lighting", "pose"):
            self.assertEqual(status[slot], "skipped", slot)
        self.assertEqual(made["prompt"].count(" hair"), 1)

    def test_action_gets_a_movement(self):
        made = compose("1girl, solo, archer, standing, forest", "action")
        self.assertIn("(drawing bow, aiming:1.25), dynamic pose", made["prompt"])
        self.assertNotIn("standing", made["prompt"])
        self.assertRegex(made["prompt"], "full body|cowboy shot")

    def test_light_suits_the_place(self):
        self.assertFalse(director.fits("candlelight", "underwater palace"))
        self.assertFalse(director.fits("golden hour", "forest at night"))
        self.assertTrue(director.fits("candlelight", "crypt"))

    def test_a_character_keeps_its_face(self):
        e = entry("1girl, solo, knight, armor")
        looks = {next(n["why"] for n in director.compose(e, server.clean_recipe(e, {}), seed)["notes"] if n["slot"] == "look")
                 for seed in range(8)}
        self.assertEqual(len(looks), 1)

    def test_same_seed_same_prompt(self):
        self.assertEqual(compose("1girl, knight", theme="wayfarers", seed=5)["prompt"],
                         compose("1girl, knight", theme="wayfarers", seed=5)["prompt"])

    def test_checks_offer_a_fix(self):
        e = entry("multiple girls, soldiers marching")
        found = director.check(e, server.clean_recipe(e, {}))
        self.assertEqual(found[0]["kind"], "scene")


class Workflow(unittest.TestCase):
    JOB = {"prompt": "P", "guard": "G", "seed": 9, "size": [832, 1216], "steps": 20, "refine_steps": 10, "cfg": 5,
           "denoise": 0.4, "model": "m.safetensors", "loras": []}

    def setUp(self):
        self.graph = workflow.load(ROOT / "workflows" / "default.json")
        self.at = workflow.titles(self.graph)

    def check_links(self, graph):
        for nid, node in graph.items():
            for value in node["inputs"].values():
                if isinstance(value, list):
                    self.assertIn(value[0], graph, f"node {nid} points at nothing")

    def test_settings_arrive(self):
        g = workflow.build(self.graph, self.JOB)
        self.assertEqual(g[self.at["@prompt"]]["inputs"]["text"], "P")
        self.assertEqual(g[self.at["@base"]]["inputs"]["noise_seed"], 9)
        self.assertEqual(g[self.at["@refine"]]["inputs"]["denoise"], 0.4)
        self.assertEqual(g[self.at["@size"]]["inputs"]["height"], 1216)
        self.assertEqual(self.graph[self.at["@prompt"]]["inputs"]["text"], "")      # the template is untouched
        self.check_links(g)

    def test_loras_are_chained(self):
        loras = [{"name": n, "file": f"{n}.safetensors", "strength": 0.5} for n in "ab"]
        g = workflow.build(self.graph, {**self.JOB, "loras": loras})
        self.assertEqual(g["lora_1"]["inputs"]["model"], ["lora_0", 0])
        self.assertEqual(g["lora_0"]["inputs"]["model"], [self.at["@checkpoint"], 0])
        self.assertEqual(g[self.at["@base"]]["inputs"]["model"], ["lora_1", 0])
        self.assertEqual(g[self.at["@prompt"]]["inputs"]["clip"], ["lora_1", 1])
        self.check_links(g)

    def test_a_missing_upscaler_is_replaced(self):
        g = workflow.build(self.graph, self.JOB, upscalers=[])
        self.assertNotIn(self.at["@upscale"], g)
        self.assertEqual(g[self.at["@scale"]]["inputs"]["scale_by"], 1.4)
        self.check_links(g)


class Models(unittest.TestCase):
    def test_subfolders_do_not_matter(self):
        name = server.CFG["models"][0]["file"]
        with mock.patch.object(comfy, "models", return_value=[f"sdxl\\{name}", "other.safetensors"]):
            self.assertEqual([m["file"] for m in renders.model_choices()], [f"sdxl\\{name}"])
        with mock.patch.object(comfy, "models", return_value=["sdxl/other.safetensors"]):
            self.assertEqual(renders.model_choices()[0]["name"], "other")


class Framing(unittest.TestCase):
    def test_exports_have_the_right_size(self):
        with tempfile.TemporaryDirectory() as d:
            art = Path(d) / "a.png"
            for name, fmt in library.formats().items():
                Image.new("RGB", tuple(fmt["render"]), "teal").save(art)
                out = framing.export(art, fmt, zoom=1.3, ox=0.5, oy=-1)
                self.assertEqual(out.size, tuple(fmt["export"]), name)
                if not fmt.get("frame"):
                    self.assertEqual(out.getpixel((0, 0)), (0, 128, 128), name)

    def test_renders_carry_no_metadata(self):
        info, raw = PngImagePlugin.PngInfo(), BytesIO()
        info.add_text("prompt", "the whole workflow")
        Image.new("RGB", (64, 64)).save(raw, "PNG", pnginfo=info)
        with tempfile.TemporaryDirectory() as d:
            framing.save_clean(raw.getvalue(), Path(d) / "a.png")
            with Image.open(Path(d) / "a.png") as im:
                self.assertEqual(im.info, {})

    def test_black_bars_are_cut(self):
        im = Image.effect_noise((400, 240), 60).convert("RGB")
        im.paste((0, 0, 0), (0, 0, 400, 14))
        self.assertLess(framing.trim_bars(im).height, 230)


class Csv(unittest.TestCase):
    def test_columns_become_details(self):
        made = convert([{"Name": "Ember Fox", "Brief": "fox, flames", "Cost": "3", "Rules": "Rush"}])
        self.assertEqual(made, [{"name": "Ember Fox", "brief": "fox, flames", "id": "ember-fox",
                                 "details": {"cost": 3, "rules": "Rush"}}])
        with self.assertRaisesRegex(ValueError, "Row 2"):
            convert([{"name": "X", "brief": ""}])


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        cls.patches = [mock.patch.object(library, "DATA", tmp / "data"), mock.patch.object(renders, "OUTPUT", tmp / "output")]
        for p in cls.patches:
            p.start()
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.http.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        for p in cls.patches:
            p.stop()
        cls.tmp.cleanup()

    def call(self, path, body=None, ctype="application/json"):
        req = urllib.request.Request(self.url + path, json.dumps(body).encode() if body is not None else None,
                                     {"Content-Type": ctype})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def test_own_entry_recipe_and_removal(self):
        code, made = self.call("/api/new", {"name": "My Fox", "format": "square", "brief": "fox"})
        self.assertEqual((code, made["id"], made["kind"]), (200, "my-fox", "free"))
        self.assertEqual(self.call("/api/new", {"name": "My Fox", "brief": "fox"})[0], 400)
        self.assertEqual(self.call("/api/save", {"id": "my-fox", "recipe": {"steps": 999, "brief": "red fox"}})[0], 200)
        self.assertEqual(library.recipe("my-fox"), {"steps": 80, "brief": "red fox"})
        self.assertEqual(self.call("/api/remove", {"id": "my-fox"})[0], 200)
        self.assertEqual(self.call("/api/entry?id=my-fox")[0], 400)

    def test_the_guard_line_stays_on_the_server(self):
        answers = [self.call("/api/library"), self.call("/api/entry?id=clockwork-owl"),
                   self.call("/api/preview", {"id": "clockwork-owl", "recipe": {}})]
        self.assertNotIn("guard", answers[2][1])
        for line in library.guards().values():
            self.assertNotIn(line[:40], json.dumps(answers))

    def test_files_outside_the_project_are_refused(self):
        for path in ("/assets/../config.json", "/assets/%2e%2e/config.json", "/renders/..%2f..%2fx/a.png", "/nothing"):
            self.assertIn(self.call(path)[0], (400, 404), path)

    def test_forms_from_other_sites_are_refused(self):
        self.assertEqual(self.call("/api/cancel", {}, "text/plain")[0], 415)


if __name__ == "__main__":
    unittest.main()
