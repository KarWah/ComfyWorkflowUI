# How it works

A full breakdown, from the sentence you type to the finished PNG.

1. [The problem](#the-problem)
2. [Overview](#overview)
3. [The library](#the-library)
4. [The director: from brief to prompt](#the-director-from-brief-to-prompt)
5. [The workflow: from prompt to ComfyUI graph](#the-workflow-from-prompt-to-comfyui-graph)
6. [The render queue](#the-render-queue)
7. [Cropping and export](#cropping-and-export)
8. [The page](#the-page)
9. [HTTP API](#http-api)
10. [Files on disk](#files-on-disk)
11. [Safety](#safety)
12. [Tests](#tests)
13. [Known limits](#known-limits)

## The problem

A card game needs hundreds of pictures that look like one set. With a plain prompt box, two
things go wrong:

- **Filling in by hand does not scale.** Camera, place, light and colours have to be written
  again for every card, and the set drifts apart.
- **Filling in at random makes nonsense.** The first version of this tool drew a random line for
  every feature the card left open. A wide landscape got a smile and a hairstyle, so the
  model drew a person. "Action" pictures stood still, because a random pose argued with the brief.

The answer here is to treat the brief as the only source of truth. The app works out what the
brief already says, and adds only what is missing and fits.

## Overview

```mermaid
flowchart LR
    B[Brief and recipe] --> D[Director]
    L[(library/*.json)] --> D
    D -->|prompt| W[Workflow filler]
    T[(workflows/*.json)] --> W
    W -->|graph| C[ComfyUI]
    C -->|picture| R[(output/renders)]
    R --> F[Crop and frame]
    F --> X[(output/exports)]
```

| File | Job |
|---|---|
| `server.py` | HTTP routes, and cleaning of everything the page sends |
| `forge/config.py` | `config.json` plus `config.local.json` |
| `forge/library.py` | Reads and checks entries, themes, formats, kinds; saves your own |
| `forge/director.py` | Turns a brief into a prompt, and spots briefs that will not work |
| `forge/workflow.py` | Puts prompt, seed, size, model and LoRAs into a ComfyUI graph |
| `forge/comfy.py` | Talks to ComfyUI: queue, progress, result, installed files |
| `forge/renders.py` | The render queue and the files in `output/` |
| `forge/framing.py` | Crop, frame and trim |
| `web/` | The page: one HTML file, one script, one stylesheet, no build step |

The server uses only the Python standard library, plus Pillow for images and, optionally,
`websocket-client` for live progress.

## The library

An **entry** is one thing to draw: a card, a loading screen, a picture idea. It points at a

- **format**: the size of the picture, the frame around it and the kinds it allows;
- **kind**: the sort of picture, such as *Action* or *Item*, with its camera lines;
- **theme**: the places, light, effects and colours that belong together.

The card's own data (cost, attack, rules text) is shown next to it but never sent to the model.

What you change on the page is a **recipe**. Only the differences from the defaults are stored.
If you improve a theme later, every entry that did not override it gets the improvement.

## The director: from brief to prompt

All of this is in [`forge/director.py`](../forge/director.py).

### 1. Who is in the picture?

`people()` answers *none*, *one* or *several*. It reads tags such as `1girl`, `multiple girls`,
`crowd` or `no humans`, and falls back on the kind. Nearly every later decision depends on it.

### 2. What does the brief already settle?

For each feature there is a list of words that settle it. `forest` settles the place, `moonlight`
the light, `armor` the outfit, `smirk` the expression. A settled feature is skipped, and the page
says why: *"not needed: forest"*.

### 3. What may be added?

| Fill level | Adds |
|---|---|
| Brief only | Nothing |
| Fill the scene | Camera, place, light, hair and eyes, item display |
| Fill everything | Also outfit, pose and expression |

A line you pick yourself is always used. If it argues with the brief, the page points that out.

### 4. Does the line fit?

`fits()` throws out lines that cannot be in the same picture:

- no candles or sunsets under water;
- no sunshine at night;
- no fireflies indoors, no stained glass in a forest;
- no library or tavern for an action scene, where there is no room to move.

The place is chosen first and then counts as part of the brief, so the light suits it.

### 5. Movement

For *Action*, the movement is pulled out of the brief and moved near the front with more weight:

```
1girl, solo, courier, long scarf, leaping between airships
→ 1girl, solo, adult, (leaping between airships:1.25), dynamic pose, full body, …, courier, long scarf
```

Still poses such as *standing* are dropped, and a camera without a framing gets `full body`, since
action otherwise collapses into half a figure. If the brief has no movement, one is chosen by
role: an archer draws a bow, a mage casts a spell.

### 6. The final order

Models weigh early tags most, so the order is fixed:

> rating · style · who · movement · camera · kind tags · the rest of the brief · look, outfit, pose … ·
> place · light · palette at low weight · extra tags · LoRA triggers

Repeated tags are removed; weighted groups like `(a, b:1.2)` stay whole.

### Choices that repeat

- Hair and eyes are picked by the entry's **id**, so a character keeps its face in every render.
- Everything else is picked by the **seed**. The same seed, recipe and library give the same prompt.
- Style and palette always use the first line of their pool, so the set looks like a set.

### Checks

`check()` looks for briefs that will fail before any graphics card time is spent: an empty brief,
*Action* without movement, several people in a portrait, a character in an item picture,
movement in a close-up, or too many tags. Where another kind would solve it, the page shows a button.

## The workflow: from prompt to ComfyUI graph

The default graph uses only nodes that come with ComfyUI:

```mermaid
flowchart LR
    CK[Checkpoint] --> LO[LoRAs] --> P1[First pass<br>35 steps] --> V1[Decode]
    V1 --> UP[4x upscale model] --> S[Scale x0.35] --> E[Encode] --> P2[Detail pass<br>30 steps, strength 0.5]
    P2 --> V2[Decode] --> O[Picture]
```

The first pass sets the composition at about one megapixel. The picture is then enlarged 1.4
times and half repainted, which sharpens faces and fine lines without changing the layout.

`forge/workflow.py` finds nodes by title (`@prompt`, `@base` …) instead of by number. That is what
makes it possible to [plug in your own workflow](CUSTOMIZING.md#your-own-comfyui-workflow). It also

- sets only inputs a node really has, so different sampler nodes work;
- inserts LoRA loaders after the checkpoint and reconnects everything that used it;
- swaps the upscale model for a plain resize if that upscaler is not installed.

The template is copied for every render and never changed.

## The render queue

One background thread renders one job at a time (`Queue` in `forge/renders.py`):

1. Build the prompt with the job's seed and fill in the graph.
2. Send it to ComfyUI and watch its websocket for step progress.
3. Ask for the result. ComfyUI may be busy with someone else's work, so there is no fixed time limit:
   the app gives up only when the job is in neither the queue nor the history.
4. Cut off black bars and save the PNG without ComfyUI's embedded workflow.
5. Save a JSON file next to it with the prompt, seed, model and recipe, so any picture can be
   made again with **Reuse this recipe and seed**.

Cancel removes only this app's own job from ComfyUI. An error ends one job, not the queue.

### Trimming black bars

Models trained on film stills like to draw letterbox bars. `trim_bars()` looks at each edge for
a dark, even band that ends abruptly across most of the width. A night sky fades out, so it is kept.

## Cropping and export

The crop has three numbers: zoom and a horizontal and vertical offset from -1 to 1. The offset is
relative to the spare picture area, so there is never a gap at the edge. The page previews the crop on a
canvas and the server does the real one with Pillow, using the same formula (`place()` in
`web/app.js`, `cover()` in `forge/framing.py`).

- **With a frame**, the art goes behind an oval opening, whose mask is drawn four times larger and
  scaled down for a smooth edge. The frame is laid on top.
- **Without one**, the art fills the export size and can be darkened, for backgrounds behind text.

Guides show where a game's own UI will sit. They are drawn on the preview only. Exporting again
moves the earlier file to `output/replaced/`, so nothing is lost.

## The page

Plain JavaScript, no framework. The page holds no knowledge of formats, kinds or themes: it draws
whatever the library contains. Prompts are written only by the server; after each edit the page
asks for a preview, so what you read is what gets rendered.

The steps follow the order in which they matter: **brief**, then **details**, then **model**.

Keys: `1` to `5` rate an open render, `0` clears the rating, `Esc` closes it.

## HTTP API

Everything the page does can be scripted. POST bodies are JSON.

| Route | |
|---|---|
| `GET /api/library` | Entries, formats, kinds and themes |
| `GET /api/options` | Installed models and LoRAs |
| `GET /api/entry?id=…` | One entry with its recipe and feature lines |
| `GET /api/renders?id=…` | Its renders with seeds and ratings |
| `GET /api/status` | Queue, progress, last error, ComfyUI online or not |
| `POST /api/preview` | `{id, recipe}` → prompt, notes and checks |
| `POST /api/generate` | `{id, recipe, count}` → saves the recipe and queues renders |
| `POST /api/batch` | `{ids, count}` → queues entries with their saved recipes |
| `POST /api/save` | `{id, recipe}` |
| `POST /api/new`, `/api/remove` | Make an entry; remove one made on the page |
| `POST /api/rate`, `/api/delete` | `{id, file, score}`, `{id, file}` |
| `POST /api/export` | `{id, file, zoom, ox, oy, dim}` |
| `POST /api/cancel` | Empties the queue and stops the current render |

```
curl -X POST http://127.0.0.1:5070/api/generate -H "Content-Type: application/json" \
     -d '{"id": "clockwork-owl", "count": 2, "recipe": {"fill": "scene"}}'
```

## Files on disk

```
library/            what can be drawn (in git)
data/               your entries, recipes and private LoRA list (not in git)
output/renders/     every render, one folder per entry, with its settings as JSON
output/exports/     finished pictures, one folder per format, named after the entry's id
output/replaced/    earlier versions of exported pictures
```

To use the pictures in a game, point `output_dir` at a folder in it, or copy `output/exports/`.

## Safety

- The server listens on your own machine only. It has no login; do not put it on the internet.
- Ids and file names are checked against a strict pattern, so a request cannot leave the project folder.
- Changes need a JSON content type, which a form on another website cannot send.
- `library/guards.json` keeps the pictures family friendly and characters adult. It is applied
  on the server to every render.

## Tests

```
python -m unittest discover tests
```

They need neither ComfyUI nor a graphics card. They build a prompt for every entry, kind and fill level,
check that the graph stays connected with LoRAs and without an upscaler, compare export
sizes, and call the HTTP API, including requests that must be refused.

## Known limits

- The brief is read by word lists, in English. An unusual word for a place is not recognised, and the
  app may add a second one. Choose the feature yourself, or set it to *Off*.
- The prompts are tuned for Illustrious models. Others work, but want another `style` line
  in `library/features.json`.
- Image models still get hands, weapons and counting wrong. Render four and pick one.
- Empty game boards are hard: models like to put something in the middle.
