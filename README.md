# Comfy Workflow UI

A picture studio for game art on top of [ComfyUI](https://github.com/comfyanonymous/ComfyUI).
Describe a card, a hero or a loading screen in a few words. The app builds a prompt that makes sense,
renders it, and exports it cropped, framed and at the right size.

![Cards, a hero, a loading screen, menu art and a free picture made with the app](docs/images/showcase.jpg)

*Everything above was rendered and exported with the app, from its example library.*

## Why

A card game needs hundreds of pictures that look like one set. Writing every prompt by hand lets the set
drift apart, and filling the gaps with random tags gives you knights with wolf ears and landscapes with a
smile. This app reads the brief first, works out what it already says, and adds only what is missing and fits.

![The editor with a card open](docs/images/editor.png)

## What it does

- **The brief leads.** No sunshine at night, no people in a landscape, no standing still in an action
  scene. The page shows what was added, what was skipped and why.
- **It warns before it renders.** Briefs that will not work get a plain explanation and a one-click fix.
- **One set, one look.** Themes hold the places, light and colours that belong together.
- **Cards, heroes, backgrounds, loading screens, free pictures.** Each has its own size, camera and
  frame, with a preview of where the game's UI will sit.
- **Yours to change.** Cards, themes, formats and the ComfyUI workflow are JSON files. No code needed.
- **Nothing is lost.** Every render keeps its seed and settings and can be made again.

It comes with 188 example cards, 57 game screens and 8 themes from a fantasy card game.

## Quick start

You need Python 3.9 or newer and a working ComfyUI.

```
git clone https://github.com/KarWah/ComfyWorkflowUI.git
cd ComfyWorkflowUI
pip install -r requirements.txt
python server.py
```

Start ComfyUI, then open <http://127.0.0.1:5070>. On Windows you can also double-click `run.bat`.

Pick an entry, press **Generate**, open a render you like and press **Export**. The finished file
is in `output/exports/`.

![Fitting a render into the card frame](docs/images/crop.png)

The page opens without ComfyUI too, so you can look around and write briefs first.

### Models

Put these in ComfyUI's `models` folder. The app uses what it finds:

| Folder | File | |
|---|---|---|
| `checkpoints` | `waiIllustriousSDXL_v170`, `oneObsession_v24` or `prefectIllustriousXL_v8` | One is enough. If you have none of them, the app offers the checkpoints you do have |
| `upscale_models` | `4x_APISR_RRDB_GAN_generator.pth` | Optional, gives sharper lines |
| `loras` | `AddMicroDetails_Illustrious_v7` | Optional |

The prompts are tuned for SDXL models of the Illustrious family. A render takes about a
minute on an RTX 3070 with 8 GB.

## Plug it in

**ComfyUI on another port or computer:** change `comfy_url` in `config.json`.

**Your own workflow:** give the nodes titles such as `@prompt` and `@base`, export it in API format, and name
the file in `config.json`. [Step by step](docs/CUSTOMIZING.md#your-own-comfyui-workflow)

**Your game:** copy `output/exports/`, or point `output_dir` at your art folder. Files are sorted by
format and named after the entry: `output/exports/card/archer.png`.

**Your scripts:** everything the page does is available as a [JSON API](docs/HOW_IT_WORKS.md#http-api).

## Add your own cards and ideas

Press **+ New** on the page, or put a JSON file in `library/entries/`:

```json
[
  {
    "name": "Ember Fox",
    "format": "card",
    "kind": "action",
    "theme": "thornwood",
    "brief": "fox spirit, burning tail, leaping over a fallen tree, sparks, no humans",
    "details": { "type": "Monster", "cost": 3, "attack": 4, "health": 2, "rules": "Rush" }
  },
  { "name": "Harbour at dawn", "format": "wide", "brief": "fishing harbour, fog, sunrise, seagulls" }
]
```

Only `name` and `brief` are needed. A whole spreadsheet goes in with
`python tools/import_csv.py my_cards.csv`.

[Make it yours](docs/CUSTOMIZING.md) covers themes, formats, card frames, models and how to write a good brief.

## How it works

```mermaid
flowchart LR
    A[Your brief] --> B[Director<br>reads it, adds what fits] --> C[Workflow<br>fills in your graph]
    C --> D[ComfyUI<br>renders] --> E[Crop and frame] --> F[output/exports]
```

The server is plain Python with no web framework, and the page is plain JavaScript with no build step.
[The full breakdown](docs/HOW_IT_WORKS.md) explains every part and the reasons behind it.

```
server.py      HTTP routes
forge/         director, workflow filler, ComfyUI client, queue, framing
library/       entries, themes, formats, kinds of pictures
workflows/     the ComfyUI graph
web/           the page
tools/         spreadsheet import
tests/         python -m unittest discover tests
output/        your pictures (not in git)
```

## Credits

Pictures are made with ComfyUI and community checkpoints, which are not included. Check each
model's licence before you use its pictures commercially.
