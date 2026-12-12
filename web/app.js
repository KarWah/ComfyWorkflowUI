// Comfy Workflow UI page. Talks to server.py; the formats, kinds and themes all come from library/.
const $ = (id) => document.getElementById(id);

const state = {
  lib: { entries: [], formats: {}, kinds: {}, themes: {} },
  options: { models: [], loras: [] },
  group: "", view: null, recipe: null, renders: [],
  lastDone: 0, lastError: 0, online: null, status: {},
  crop: null, // the open render: {render, img, zoom, ox, oy, dim}
};

// ---------------------------------------------------------------- helpers

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  const res = await fetch(path, options);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}

let toastTimer;
function toast(text, bad = false) {
  const t = $("toast");
  t.textContent = text;
  t.className = "toast" + (bad ? " err" : "");
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), bad ? 7000 : 2500);
}

// Runs an action and shows its error instead of losing it
const attempt = (fn) => async (...args) => {
  try { return await fn(...args); } catch (e) { toast(e.message, true); }
};

function el(tag, props = {}, ...kids) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids);
  return e;
}

const option = (value, text) => el("option", { value, textContent: text });

function loadImage(src) {
  const img = new Image();
  img.onload = drawFrame;
  img.src = src;
  return img;
}

const images = {};
const asset = (path) => (images[path] ||= loadImage("/" + path));

function markOn(seg, key, value) {
  for (const b of seg.children) b.classList.toggle("on", b.dataset[key] === value);
}

// ---------------------------------------------------------------- list

const groupOf = (entry) => state.lib.formats[entry.format].group;

async function loadLibrary() {
  state.lib = await api("/api/library");
  const groups = [...new Set(Object.values(state.lib.formats).map((f) => f.group))];
  if (!groups.includes(state.group)) state.group = groups[0];
  $("groupSeg").replaceChildren(...groups.map((g) => {
    const b = el("button", { textContent: g, onclick: () => showGroup(g) });
    b.dataset.group = g;
    return b;
  }));
  showGroup(state.group);
}

function showGroup(group) {
  const changed = group !== state.group;
  state.group = group;
  markOn($("groupSeg"), "group", group);
  const { formats, themes, entries } = state.lib;

  const inGroup = Object.entries(formats).filter(([, f]) => f.group === group);
  const format = changed ? "" : $("formatFilter").value;
  $("formatFilter").replaceChildren(option("", "All formats"), ...inGroup.map(([id, f]) => option(id, f.name)));
  $("formatFilter").value = format;
  $("formatFilter").hidden = inGroup.length < 2;

  const used = new Set(entries.filter((e) => groupOf(e) === group).map((e) => e.theme));
  const theme = changed ? "" : $("themeFilter").value;
  $("themeFilter").replaceChildren(option("", "All themes"),
    ...Object.entries(themes).filter(([id]) => used.has(id)).map(([id, t]) => option(id, t.name)));
  $("themeFilter").value = theme;
  $("themeFilter").hidden = ![...used].some(Boolean);
  renderList();
}

function shown() {
  const q = $("search").value.trim().toLowerCase();
  const [theme, format, art] = ["themeFilter", "formatFilter", "artFilter"].map((id) => $(id).value);
  return state.lib.entries.filter((e) => groupOf(e) === state.group
    && (!theme || e.theme === theme) && (!format || e.format === format)
    && (!art || (art === "has") === e.exported) && (!q || e.name.toLowerCase().includes(q)));
}

function renderList() {
  const rows = shown();
  const { themes, formats } = state.lib;
  const several = Object.values(formats).filter((f) => f.group === state.group).length > 1;
  $("entryList").replaceChildren(...rows.map((e) => {
    const dot = el("span", { className: "tdot", title: themes[e.theme]?.name || "" });
    dot.style.background = themes[e.theme]?.color || "var(--line)";
    const li = el("li", { tabIndex: 0, onclick: () => openEntry(e.id) }, dot, el("span", { className: "nm", textContent: e.name, title: e.name }));
    li.onkeydown = (ev) => { if (ev.key === "Enter") openEntry(e.id); };
    li.dataset.id = e.id;
    if (several) li.append(el("span", { className: "tag", textContent: formats[e.format].name }));
    if (e.renders) li.append(el("span", { className: "tag", textContent: e.renders, title: `${e.renders} renders` }));
    if (e.exported) li.append(el("span", { className: "art", textContent: "✓", title: "Exported" }));
    li.classList.toggle("sel", e.id === state.view?.entry.id);
    return li;
  }));
  $("shownCount").textContent = `${rows.length} shown`;
}

for (const id of ["search", "themeFilter", "formatFilter", "artFilter"]) $(id).oninput = renderList;

$("batchBtn").onclick = attempt(async () => {
  const ids = shown().map((e) => e.id), count = +$("batchCount").value || 1;
  if (!ids.length || !confirm(`Queue ${ids.length * count} renders? Each takes about a minute or two.`)) return;
  toast(`Queued ${(await api("/api/batch", { ids, count })).queued} renders`);
  pollSoon();
});

// ---------------------------------------------------------------- editor

const openEntry = attempt(async (id, kind) => {
  const view = await api(`/api/entry?id=${id}` + (kind ? `&kind=${kind}` : ""));
  const same = state.view?.entry.id === id;
  if (same && kind) view.recipe = { ...state.recipe, kind, features: view.recipe.features };   // keep unsaved edits
  Object.assign(state, { view, recipe: view.recipe });
  if (!same) state.renders = [];
  fillEditor();
  for (const li of $("entryList").children) li.classList.toggle("sel", li.dataset.id === id);
  $("entryList").querySelector(".sel")?.scrollIntoView({ block: "nearest" });
  if (!same) { location.hash = id; await loadRenders(); }
});

function fillEditor() {
  const { entry, format } = state.view, r = state.recipe, d = entry.details;
  $("empty").hidden = true;
  $("editorBody").hidden = false;
  $("entryName").textContent = entry.name;
  $("entryMeta").textContent = [
    state.lib.themes[entry.theme]?.name, d.type, d.rarity, d.cost != null && `${d.cost} mana`,
    d.attack != null && d.health != null && `${d.attack}/${d.health}`, [d.tags].flat().join(", "), `${format.name}, ${format.export.join("×")} px`,
  ].filter(Boolean).join(" · ");
  $("entryRules").textContent = d.rules || "";
  $("removeBtn").hidden = !entry.own;

  $("kindSeg").replaceChildren(...format.kinds.map((k) => {
    const b = el("button", { textContent: state.lib.kinds[k].name, onclick: () => k !== state.recipe.kind && openEntry(entry.id, k) });
    b.dataset.kind = k;
    return b;
  }));
  markOn($("kindSeg"), "kind", r.kind);
  $("brief").value = r.brief;
  for (const id of ["extra", "avoid", "steps", "refine_steps", "cfg", "denoise"]) $(id).value = r[id];
  $("seed").value = r.seed || "";
  $("lockSeed").checked = r.lock_seed;
  markOn($("fillSeg"), "fill", r.fill);
  fillModels();
  fillSlots();
  showExported();
  preview();
}

function fillModels() {
  const r = state.recipe, { models, loras } = state.options;
  $("model").replaceChildren(...models.map((m) => option(m.file, m.name + (m.note ? `: ${m.note}` : ""))));
  if (!models.length) $("model").append(option("", "No model found. Start ComfyUI and reload."));
  $("model").value = models.some((m) => m.file === r.model) ? r.model : models[0]?.file || "";
  $("loras").replaceChildren(...loras.map((l) => {
    const on = r.loras.find((x) => x.id === l.id);
    const box = el("input", { type: "checkbox", checked: !!on });
    const strength = el("input", { type: "number", min: 0, max: 1.2, step: 0.05, value: on?.strength ?? l.strength, title: "Strength" });
    const row = el("label", { className: on ? "on" : "", title: l.note || "" }, box, l.name, strength);
    box.onchange = () => {
      if (box.checked && state.recipe.loras.length >= 3) { box.checked = false; return toast("Three LoRAs at most", true); }
      state.recipe.loras = state.recipe.loras.filter((x) => x.id !== l.id);
      if (box.checked) state.recipe.loras.push({ id: l.id, strength: +strength.value });
      row.className = box.checked ? "on" : "";
      changed();
    };
    strength.onchange = () => {
      const hit = state.recipe.loras.find((x) => x.id === l.id);
      if (hit) hit.strength = +strength.value;
    };
    return row;
  }));
}

function fillSlots() {
  const r = state.recipe;
  $("slots").replaceChildren(...state.view.slots.flatMap(({ name, lines }) => {
    const value = r.features[name];
    const select = el("select", {}, option("auto", "Auto"), option("random", "Random"), option("off", "Off"), ...lines.map((l) => option(l, l)));
    if (!["auto", "random", "off"].includes(value) && !lines.includes(value)) select.append(option(value, value));
    select.value = value;
    select.onchange = () => { r.features[name] = select.value; changed(); };
    const status = el("span", { className: "sstat" });
    status.dataset.slot = name;
    return [el("span", { className: "sname", textContent: name }), select, status];
  }));
}

const FILL_HINTS = {
  off: "nothing is added to your brief",
  scene: "camera, place and light are chosen to suit the brief",
  full: "also outfit, pose and expression, where the brief has none",
};

function readForm() {
  const r = state.recipe;
  for (const id of ["brief", "extra", "avoid", "model"]) r[id] = $(id).value;
  for (const id of ["steps", "refine_steps", "cfg", "denoise"]) r[id] = +$(id).value;
  r.seed = +$("seed").value.replace(/\D/g, "") || null;
  r.lock_seed = $("lockSeed").checked;
  return r;
}

let previewTimer, previewRun = 0;
function changed() {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(preview, 250);
}

// The server writes the prompt, so the page shows exactly what will be rendered
const preview = attempt(async () => {
  const run = ++previewRun;
  const made = await api("/api/preview", { id: state.view.entry.id, recipe: readForm() });
  if (run !== previewRun) return;
  $("pvPrompt").textContent = made.prompt;
  $("pvSeed").textContent = state.recipe.seed ? `seed ${made.seed}` : "example; open features are drawn again for every render";
  $("fillHint").textContent = FILL_HINTS[state.recipe.fill];
  $("checks").replaceChildren(...made.checks.map((c) => {
    const row = el("div", {}, el("span", { textContent: c.text }));
    if (c.kind) row.append(el("button", { className: "ghost small", textContent: c.label, onclick: () => openEntry(state.view.entry.id, c.kind) }));
    return row;
  }));

  const words = { added: (n) => n.why, dropped: (n) => `leaves out “${n.why}”`, clash: (n) => `the brief already says “${n.why}”`,
    skipped: (n) => `not needed: ${n.why}`, open: () => "left open" };
  for (const s of document.querySelectorAll(".sstat")) {
    const n = made.notes.find((x) => x.slot === s.dataset.slot);
    s.textContent = s.title = n ? words[n.status](n) : "";
    s.className = "sstat" + (n ? " " + n.status : "");
  }
  const chips = made.notes.filter((n) => ["added", "dropped", "clash"].includes(n.status) && !["style", "palette"].includes(n.slot))
    .map((n) => el("span", { className: n.status }, el("b", { textContent: n.slot }), words[n.status](n)));
  $("summary").replaceChildren(...(chips.length ? chips : [el("span", { className: "none", textContent: "Nothing added: the brief covers it." })]));
});

for (const id of ["brief", "extra", "avoid", "seed"]) $(id).oninput = changed;
$("lockSeed").onchange = changed;
$("fillSeg").onclick = (e) => {
  if (!e.target.dataset.fill) return;
  state.recipe.fill = e.target.dataset.fill;
  markOn($("fillSeg"), "fill", state.recipe.fill);
  changed();
};
$("resetBrief").onclick = () => { $("brief").value = state.view.entry.brief; changed(); };
$("resetSlots").onclick = () => {
  for (const { name, lines } of state.view.slots) {
    state.recipe.features[name] = ["style", "palette"].includes(name) ? lines[0] || "off" : name === "effect" ? "off" : "auto";
  }
  const { entry } = state.view;
  if (entry.camera && state.recipe.kind === entry.kind) state.recipe.features.camera = entry.camera;
  fillSlots();
  changed();
};
$("saveBtn").onclick = attempt(async () => {
  await api("/api/save", { id: state.view.entry.id, recipe: readForm() });
  toast("Recipe saved");
});
$("genBtn").onclick = attempt(async () => {
  const { queued } = await api("/api/generate", { id: state.view.entry.id, recipe: readForm(), count: +$("count").value });
  toast(queued === 1 ? "Queued 1 render" : `Queued ${queued} renders`);
  pollSoon();
});
$("removeBtn").onclick = attempt(async () => {
  if (!confirm(`Remove “${state.view.entry.name}” from the list? Its pictures stay in the output folder.`)) return;
  await api("/api/remove", { id: state.view.entry.id });
  state.view = null;
  location.hash = "";
  $("editorBody").hidden = true;
  $("empty").hidden = false;
  $("exported").replaceChildren();
  $("renders").replaceChildren();
  $("renderCount").textContent = "";
  await loadLibrary();
});

// ---------------------------------------------------------------- new entry

const fillNewKinds = () => {
  const f = $("newFormat").value;
  $("newKind").replaceChildren(...state.lib.formats[f].kinds.map((k) => option(k, state.lib.kinds[k].name)));
  $("newCard").hidden = !state.lib.formats[f].frame;
};
$("newFormat").onchange = fillNewKinds;
$("newBtn").onclick = () => {
  $("newForm").reset();
  $("newFormat").replaceChildren(...Object.entries(state.lib.formats).map(([id, f]) => option(id, f.name)));
  $("newFormat").value = $("formatFilter").value || Object.keys(state.lib.formats).find((f) => state.lib.formats[f].group === state.group);
  $("newTheme").replaceChildren(option("", "None"), ...Object.entries(state.lib.themes).map(([id, t]) => option(id, t.name)));
  fillNewKinds();
  $("newModal").hidden = false;
  $("newForm").elements.name.focus();
};
$("newCancel").onclick = () => ($("newModal").hidden = true);
$("newForm").onsubmit = attempt(async (e) => {
  e.preventDefault();
  const data = { details: {} };
  for (const [key, value] of new FormData($("newForm"))) {
    if (!value.trim()) continue;
    if (key.startsWith("d_")) data.details[key.slice(2)] = /^d_(cost|attack|health)$/.test(key) ? +value : value.trim();
    else data[key] = value.trim();
  }
  const entry = await api("/api/new", data);
  $("newModal").hidden = true;
  $("search").value = "";
  state.group = state.lib.formats[entry.format].group;
  await loadLibrary();
  openEntry(entry.id);
});

// ---------------------------------------------------------------- renders

const isWide = () => { const [w, h] = state.view.format.export; return w > h; };

function showExported() {
  const { entry, exported } = state.view;
  $("exported").replaceChildren(exported
    ? el("img", { src: `/export?id=${entry.id}&t=${Date.now()}`, alt: entry.name })
    : el("span", { className: "hint", textContent: "Nothing yet. Open a render to crop and export it." }));
  $("exported").classList.toggle("wide", isWide());
}

const loadRenders = attempt(async () => {
  const id = state.view.entry.id;
  const list = await api(`/api/renders?id=${id}`);
  if (state.view?.entry.id !== id) return;
  state.renders = list;
  drawRenders();
});

function stars(node, render) {
  node.replaceChildren(...[1, 2, 3, 4, 5].map((n) => el("span", {
    textContent: "★", className: n <= (render.score || 0) ? "on" : "",
    onclick: (e) => { e.stopPropagation(); rate(render, render.score === n ? 0 : n); },
  })));
  return node;
}

const rate = attempt(async (render, score) => {
  await api("/api/rate", { id: state.view.entry.id, file: render.file, score });
  render.score = score;
  drawRenders();
  if (state.crop?.render === render) stars($("mStars"), render);
});

function drawRenders() {
  const list = [...state.renders];
  if ($("renderSort").value === "best") list.sort((a, b) => (b.score || 0) - (a.score || 0));
  const [w, h] = state.view.format.render;
  $("renders").classList.toggle("wide", w > h);
  $("renderCount").textContent = list.length || "";
  const tiles = list.map((r) => {
    const tile = el("div", { className: "r", onclick: () => openCrop(r) },
      el("img", { src: r.url, loading: "lazy", alt: `Seed ${r.seed}` }), stars(el("div", { className: "stars tileStars" }), r));
    if (r.exported) tile.append(el("span", { className: "badge", textContent: "exported" }));
    return tile;
  });
  if (state.status.current === state.view.entry.id) tiles.unshift(el("div", { className: "r pending", id: "pending", textContent: "Rendering" }));
  for (const t of tiles) t.style.aspectRatio = `${w} / ${h}`;
  $("renders").replaceChildren(...tiles);
}
$("renderSort").onchange = () => state.view && drawRenders();

// ---------------------------------------------------------------- crop and export

function openCrop(render) {
  const { format } = state.view, e = render.exported || {};
  state.crop = { render, img: loadImage(render.url), zoom: e.zoom || 1, ox: e.ox || 0, oy: e.oy || 0, dim: e.dim || 0 };
  [$("canvas").width, $("canvas").height] = format.export;
  $("canvas").classList.toggle("wide", isWide());
  $("fitTitle").textContent = format.frame ? "Fit into the frame" : `Crop to ${format.export.join("×")}`;
  $("dimBox").hidden = !!format.frame;
  $("guideBox").hidden = !(format.guides || format.preview_frame);
  $("mPrompt").textContent = render.prompt || "";
  stars($("mStars"), render);
  syncCrop();
  $("modal").hidden = false;
}

function closeCrop() { $("modal").hidden = true; state.crop = null; }

function syncCrop() {
  const c = state.crop;
  [$("fZoom").value, $("fX").value, $("fY").value, $("fDim").value] = [c.zoom, c.ox, c.oy, c.dim];
  drawFrame();
}

// Where the scaled art goes inside a w x h window. Same numbers as cover() in forge/framing.py
function place(c, w, h) {
  const scale = Math.max(w / c.img.naturalWidth, h / c.img.naturalHeight) * c.zoom;
  const sw = c.img.naturalWidth * scale, sh = c.img.naturalHeight * scale;
  return { sw, sh, x: (w - sw) / 2 + (c.ox * (sw - w)) / 2, y: (h - sh) / 2 + (c.oy * (sh - h)) / 2 };
}

const cropWindow = () => {
  const { format } = state.view, win = format.frame?.window;
  return win ? { x: win.cx - win.rx, y: win.cy - win.ry, w: 2 * win.rx, h: 2 * win.ry } : { x: 0, y: 0, w: format.export[0], h: format.export[1] };
};

function drawFrame() {
  const c = state.crop;
  if (!c?.img.naturalWidth) return;
  const { format } = state.view, g = $("canvas").getContext("2d"), [w, h] = format.export, win = cropWindow();
  const at = place(c, win.w, win.h);
  g.clearRect(0, 0, w, h);
  g.save();
  if (format.frame) {
    const o = format.frame.window, bleed = o.bleed || 0;
    g.beginPath();
    g.ellipse(o.cx, o.cy, o.rx + bleed, o.ry + bleed, 0, 0, 7);
    g.clip();
  }
  g.drawImage(c.img, win.x + at.x, win.y + at.y, at.sw, at.sh);
  g.restore();
  if (format.frame) {
    const frame = asset(format.frame.image);
    if (frame.naturalWidth) g.drawImage(frame, 0, 0, w, h);
    return;
  }
  if (c.dim) { g.fillStyle = `rgba(0,0,0,${c.dim})`; g.fillRect(0, 0, w, h); }
  if (!$("fGuide").checked) return;
  if (format.preview_frame) {
    const frame = asset(format.preview_frame);
    if (frame.naturalWidth) g.drawImage(frame, 0, 0, w, h);
  }
  g.font = "28px system-ui";
  g.textAlign = "center";
  for (const b of format.guides || []) {
    g.fillStyle = "rgba(255,255,255,.12)";
    g.strokeStyle = "rgba(255,255,255,.55)";
    if (b.w) { g.fillRect(b.x, b.y, b.w, b.h); g.strokeRect(b.x, b.y, b.w, b.h); }
    g.fillStyle = "rgba(255,255,255,.9)";
    if (b.text) g.fillText(b.text, b.x + (b.w || 0) / 2, b.y + (b.h || 0) / 2 + 10);
  }
}

for (const [id, key] of [["fZoom", "zoom"], ["fX", "ox"], ["fY", "oy"], ["fDim", "dim"]]) {
  $(id).oninput = () => { state.crop[key] = +$(id).value; drawFrame(); };
}
$("fGuide").onchange = drawFrame;

const clamp = (v, low, high) => Math.min(high, Math.max(low, v));
$("canvas").onpointerdown = (e) => $("canvas").setPointerCapture(e.pointerId);
$("canvas").onpointermove = (e) => {
  const c = state.crop;
  if (!e.buttons || !c?.img.naturalWidth) return;
  const win = cropWindow(), { sw, sh } = place(c, win.w, win.h), px = $("canvas").width / $("canvas").clientWidth;
  if (sw - win.w > 1) c.ox = clamp(c.ox + (2 * e.movementX * px) / (sw - win.w), -1, 1);
  if (sh - win.h > 1) c.oy = clamp(c.oy + (2 * e.movementY * px) / (sh - win.h), -1, 1);
  syncCrop();
};
$("canvas").addEventListener("wheel", (e) => {
  e.preventDefault();
  state.crop.zoom = clamp(state.crop.zoom * (e.deltaY < 0 ? 1.05 : 1 / 1.05), 1, 2.5);
  syncCrop();
}, { passive: false });

$("exportBtn").onclick = attempt(async () => {
  const { render, zoom, ox, oy, dim } = state.crop, { entry } = state.view;
  const { path } = await api("/api/export", { id: entry.id, file: render.file, zoom, ox, oy, dim });
  toast(`Saved to ${path}`);
  closeCrop();
  state.view.exported = true;
  state.lib.entries.find((e) => e.id === entry.id).exported = true;
  showExported();
  renderList();
  loadRenders();
});
$("seedBtn").onclick = () => {
  const { render } = state.crop;
  state.recipe = structuredClone({ ...state.recipe, ...render.recipe, seed: render.seed, lock_seed: true });
  closeCrop();
  openWith(state.recipe);
};
// A render may have been made with another kind, so its feature list is fetched first
const openWith = attempt(async (recipe) => {
  state.view = await api(`/api/entry?id=${state.view.entry.id}&kind=${recipe.kind}`);
  state.recipe = recipe;
  fillEditor();
  toast("Recipe and seed loaded");
});
$("rawBtn").onclick = () => window.open(state.crop.render.url);
$("delBtn").onclick = attempt(async () => {
  if (!confirm("Delete this render?")) return;
  await api("/api/delete", { id: state.view.entry.id, file: state.crop.render.file });
  state.lib.entries.find((e) => e.id === state.view.entry.id).renders--;
  closeCrop();
  renderList();
  loadRenders();
});
$("closeModal").onclick = closeCrop;
$("modal").onclick = (e) => { if (e.target === $("modal")) closeCrop(); };
document.onkeydown = (e) => {
  if (e.key === "Escape") { closeCrop(); $("newModal").hidden = true; }
  if (state.crop && /^[0-5]$/.test(e.key)) rate(state.crop.render, +e.key);
};

// ---------------------------------------------------------------- queue

let pollTimer;
function pollSoon() { clearTimeout(pollTimer); poll(); }

async function poll() {
  try {
    const s = await api("/api/status"), before = state.status;
    state.status = s;
    $("comfyDot").classList.toggle("ok", s.comfy);
    $("comfyDot").title = s.comfy ? "ComfyUI is running" : "ComfyUI is not running";
    const name = state.lib.entries.find((e) => e.id === s.current)?.name || "";
    $("queueText").textContent = s.running ? `${Math.min(s.done + 1, s.total)} of ${s.total}  ${name}` : s.comfy ? "Ready" : "ComfyUI is offline";
    $("queueBar").style.width = (s.running ? ((s.done + s.progress) / Math.max(1, s.total)) * 100 : 0) + "%";
    $("cancelBtn").hidden = !s.running;
    if ($("pending")) $("pending").textContent = `Rendering ${Math.round(s.progress * 100)}%`;
    if (s.error && s.error.time > state.lastError) {
      if (state.online !== null) toast(s.error.text, true);      // not the ones from before this page was opened
      state.lastError = s.error.time;
    }
    if (s.comfy !== state.online) {
      if (s.comfy && state.online === false) { state.options = await api("/api/options"); if (state.view) fillModels(); }
      state.online = s.comfy;
    }
    if (before.done !== undefined && (s.done !== before.done || s.current !== before.current)) {
      const { entries } = await api("/api/library");
      state.lib.entries = entries;
      renderList();
      if (state.view && [s.current, before.current].includes(state.view.entry.id)) loadRenders();
    }
  } catch {
    $("comfyDot").classList.remove("ok");
    $("queueText").textContent = "The server is not answering";
  }
  clearTimeout(pollTimer);
  pollTimer = setTimeout(poll, state.status.running ? 1000 : 4000);
}
$("cancelBtn").onclick = attempt(async () => { await api("/api/cancel", {}); pollSoon(); });

// ---------------------------------------------------------------- start

attempt(async () => {
  const id = decodeURIComponent(location.hash.slice(1));
  state.options = await api("/api/options");
  await loadLibrary();
  const entry = state.lib.entries.find((e) => e.id === id);
  if (entry) { showGroup(groupOf(entry)); await openEntry(id); }
  poll();
})();
