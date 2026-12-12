# Make it yours

Everything the app draws is described in JSON files under `library/`. They are read again when
they change, so reload the page to see an edit. If a file has a mistake, the page names the
file and the line.

- [Add a card or a picture idea](#add-a-card-or-a-picture-idea)
- [Write a good brief](#write-a-good-brief)
- [Import a spreadsheet](#import-a-spreadsheet)
- [Themes](#themes)
- [Formats: sizes, frames and guides](#formats-sizes-frames-and-guides)
- [Kinds of pictures](#kinds-of-pictures)
- [Models and LoRAs](#models-and-loras)
- [Your own ComfyUI workflow](#your-own-comfyui-workflow)
- [What the model should avoid](#what-the-model-should-avoid)
- [Settings](#settings)

## Add a card or a picture idea

**On the page.** Press **+ New**, give it a name, a format and a brief. It is saved in
`data/entries.json` and can be removed again on the page.

**In a file.** Put a JSON file with any name in `library/entries/`:

```json
[
  {
    "name": "Ember Fox",
    "format": "card",
    "kind": "action",
    "theme": "thornwood",
    "brief": "fox spirit, burning tail, leaping over a fallen tree, sparks, no humans",
    "camera": "from side, dynamic angle",
    "details": {
      "type": "Monster", "rarity": "Rare", "cost": 3, "attack": 4, "health": 2,
      "tags": ["Beast"], "rules": "Rush. When this attacks, deal 1 damage to your hero."
    }
  },
  { "name": "Harbour at dawn", "format": "wide", "brief": "fishing harbour, fog, sunrise, seagulls" }
]
```

| Field | Needed | What it does |
|---|---|---|
| `name` | yes | Shown in the list |
| `brief` | yes | What the picture shows |
| `format` | no, default `card` | A key of `library/formats.json` |
| `kind` | no, default the format's first | One of the kinds that format allows |
| `theme` | no | A key of `library/themes.json`; supplies places, light and colours |
| `camera` | no | A fixed camera line instead of one from the kind |
| `details` | no | Card data shown with the entry. It never reaches the prompt |
| `id` | no, made from the name | File name of the exported picture: `a-z`, `0-9` and `-` |

Files are read in alphabetical order. An entry with the same `id` as an earlier one replaces
it. To start from scratch, delete the files that ship in `library/entries/`.

## Write a good brief

The models this was tuned for read short comma separated tags. Order matters: the first
tags weigh most.

1. Who or what: `1girl, solo, knight` · `1boy, solo, dwarf smith` · `brass compass`
2. What they do: `raising a shield`, `leaping between airships`
3. What they wear and hold
4. Where it is, and the light

- Say **one** thing that happens. Two actions usually give you neither.
- Choose **Action** only with a movement in the brief. If there is none, the app adds one.
- For a picture without people, choose a kind such as *Item* or *Loading art*, or write `no humans`.
- Around 8 to 15 tags is a good length.
- Weights work as in ComfyUI: `(glowing sword:1.2)`.

The panel under the brief warns about the common mistakes and offers the fix as a button.

## Import a spreadsheet

```
python tools/import_csv.py my_cards.csv
```

The first row holds the column names. `name` and `brief` are needed; `format`, `kind`,
`theme`, `camera` and `id` are used if present. All other columns become `details`.

```csv
name,kind,theme,brief,type,cost,attack,health,rules
Ember Fox,action,thornwood,"fox spirit, burning tail, leaping, no humans",Monster,3,4,2,Rush.
```

Add `--check` to test the file without writing anything.

## Themes

A theme is a faction, a season, a world: whatever should look related. `library/themes.json`:

```json
"frost-court": {
  "name": "Frost Court",
  "color": "#7fb7d6",
  "setting":  ["ice palace, tall pillars, frozen floor", "snowfield, distant mountains, frozen lake"],
  "lighting": ["cold daylight, soft shadows", "moonlight, blue glow"],
  "effect":   ["drifting snow, ice particles"],
  "palette":  ["pale blue, silver, white"]
}
```

When an entry leaves the place or the light open, the app picks a line that suits its brief.
The first `palette` line is used for every picture of the theme, which is what holds a set
together. `library/features.json` has the lines that do not depend on a theme: style, look,
outfit, pose, expression and how items are displayed.

## Formats: sizes, frames and guides

A format says how big the picture is and what is put around it. `library/formats.json`:

```json
"banner": {
  "name": "Store banner",
  "group": "Pictures",
  "render": [1536, 640],
  "export": [1920, 800],
  "kinds": ["free", "scene", "loading"],
  "guides": [{ "x": 80, "y": 560, "w": 600, "h": 160, "text": "Title" }]
}
```

| Field | What it does |
|---|---|
| `group` | The tab it appears under. A new name makes a new tab |
| `render` | Size of the first pass. Multiples of 8, around one megapixel for SDXL models |
| `export` | Size of the finished file |
| `kinds` | The kinds offered, default first |
| `guides` | Boxes and labels drawn over the crop preview, in export pixels. Never exported |
| `preview_frame` | A transparent PNG shown over the preview only, for a frame your game draws itself |
| `frame` | A transparent PNG that becomes part of the export, with the art in its oval opening |

**Use your own card frame.** Save a PNG with a transparent oval opening in `assets/frames/`,
set `export` to the size of that PNG, and describe the opening in pixels: its centre (`cx`, `cy`)
and its radii (`rx`, `ry`). `bleed` lets the art run a few pixels under the rim.

```json
"frame": { "image": "assets/frames/card.png", "window": { "cx": 482.5, "cy": 464, "rx": 303.5, "ry": 437, "bleed": 5 } }
```

## Kinds of pictures

`library/kinds.json` holds what each kind needs:

| Field | What it does |
|---|---|
| `people` | `one`, `none` or `any`: who belongs in the picture. The brief has the last word |
| `features` | Which features it offers: `character`, `item` or `place` |
| `camera` | The camera lines Auto picks from |
| `tags` | Always added to the prompt |
| `avoid` | What the model should leave out for this kind |
| `movement` | `true` makes the movement in the brief the centre of the picture |

## Models and LoRAs

**Models** are listed in `config.json`. List only the file name; the subfolder does not matter.
The page offers the listed ones that ComfyUI has installed. If none of them is, it offers
every checkpoint ComfyUI has. The prompts are tuned for SDXL models of the Illustrious family.

**LoRAs** are listed in `library/loras.json`, or in `data/loras.json` if you do not want them in git:

```json
[
  {
    "id": "ink-lines", "name": "Ink lines", "file": "InkLines_Illustrious.safetensors",
    "strength": 0.6, "trigger": "ink lineart", "note": "heavier outlines"
  }
]
```

`trigger` is added to the prompt when the LoRA is on. LoRAs only work with the model family
they were trained for.

## Your own ComfyUI workflow

Any text to image workflow works. The app finds nodes by their **title**:

1. Open your workflow in ComfyUI. Right-click each node below, choose *Title*, and name it.
2. Export it in API format (*Workflow → Export (API)*; older versions call it *Save (API Format)*).
3. Save the file in `workflows/` and point `"workflow"` in `config.json` at it. Restart the app.

| Title | Node | Needed |
|---|---|---|
| `@prompt` | Text encoder for the prompt | yes |
| `@guard` | Text encoder for what to avoid | yes |
| `@base` | First sampler (`KSampler` or `KSamplerAdvanced`) | yes |
| `@output` | `Preview Image` or `Save Image` | yes |
| `@checkpoint` | Checkpoint loader | for the model and LoRA pickers |
| `@size` | Empty latent image | for the formats' sizes |
| `@refine` | Second sampler | for the detail pass settings |
| `@upscale_model`, `@upscale`, `@scale` | Load Upscale Model, Upscale Image (using Model), Upscale Image By | no |

Inputs the app does not know stay as you saved them, including samplers and schedulers.

## What the model should avoid

`library/guards.json` is sent with every render: quality problems, unwanted text, and a line
that keeps the pictures family friendly. It works behind the scenes and is not shown on the
page. For a single entry, use **Leave out** under *Seed, sampler and extra tags*.

## Settings

`config.json`, or `config.local.json` for your own machine. The local file is ignored by git
and replaces whatever keys it contains.

| Key | Default | |
|---|---|---|
| `host`, `port` | `127.0.0.1`, `5070` | Address of the page. There is no login, so keep it on your own machine |
| `comfy_url` | `http://127.0.0.1:8188` | Where ComfyUI runs; another computer is fine |
| `workflow` | `workflows/default.json` | The graph to fill in |
| `output_dir` | `output` | Renders and exports. May be an absolute path, such as your game's art folder |
| `data_dir` | `data` | Entries and recipes made on the page |
| `models` | three Illustrious checkpoints | The models to offer, default first |
