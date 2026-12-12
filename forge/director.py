"""
The prompt director: one picture, one idea.

Filling every open feature with a random line is how a knight ends up with wolf ears and a
"no humans" plant ends up with a smile. The director starts from the brief, and only adds
what cannot contradict it:

  fill "off"    nothing but the brief and the lines you picked yourself
       "scene"  camera, place and light, chosen to suit the brief (default)
       "full"   also outfit, pose and expression, when the brief has none

Lines you pick yourself are always used. What each kind of picture needs is in library/kinds.json.
"""
import random
import re

from . import library

FILL = ("off", "scene", "full")
SLOTS = {
    "character": ["style", "camera", "look", "outfit", "pose", "expression", "effect", "setting", "lighting", "palette"],
    "item": ["style", "camera", "display", "effect", "setting", "lighting", "palette"],
    "place": ["style", "camera", "effect", "setting", "lighting", "palette"],
}
PEOPLE_SLOTS = {"look", "outfit", "pose", "expression"}
THEME_SLOTS = {"setting", "lighting", "effect", "palette"}
ALWAYS_FIXED = {"style", "palette"}            # line 1 of the pool, so a set looks like a set
ALLOWED = {
    "off": set(),
    "scene": {"camera", "setting", "lighting", "look", "display"},
    "full": {"camera", "setting", "lighting", "look", "display", "outfit", "pose", "expression"},
}


def words(*patterns):
    return re.compile(r"\b(?:" + "|".join(patterns) + r")\b", re.I)


ACTION = words(
    r"leap\w*", r"lung\w+", r"charg(?:e|es|ing)", r"swing\w*", r"slash\w*", r"strik\w+", r"drawing bow", r"aiming",
    r"shooting", r"casting(?: spell)?", r"throw\w*", r"div(?:e|es|ing)", r"run(?:s|ning)?", r"jump\w*", r"fly(?:ing)?",
    r"swimming", r"explod\w+", r"explosion", r"lash\w*", r"burst\w*", r"pounc\w*", r"kick\w*", r"punch\w*", r"spinning",
    r"dodg\w+", r"fighting", r"battle stance", r"attack\w*", r"hurl\w*", r"howling", r"sweeping", r"stab\w*", r"danc\w+",
    r"rush\w*", r"parry\w*", r"summoning", r"unleash\w*", r"fencing pose", r"releasing \w+", r"darting", r"climbing",
    r"shatter\w*", r"rising", r"melting", r"pouring")
STATIC = words(
    r"sitting", r"standing", r"kneeling", r"lying", r"lounging", r"reclining", r"sleeping", r"arms crossed",
    r"looking at viewer", r"meditating", r"leaning")
COUNT = re.compile(r"(\d\+?(girls?|boys?|others?)|multiple (girls|boys)|solo|adult)", re.I)
ONE = words(r"1girl", r"1boy")
SEVERAL = words(
    r"\d\+?others?", r"[2-9]\+?(?:girls?|boys?)", r"multiple (?:girls|boys)", r"row of", r"figures", r"crowd",
    r"group of", r"soldiers", r"sailors", r"courtiers", r"couple", r"duo")
FRAMING = words(r"close-up", r"upper body", r"cowboy shot", r"full body", r"wide shot", r"portrait")
UNDERWATER = words(r"underwater", r"deep sea", r"seabed")
NIGHT = words(r"moonlight", r"moonlit", r"night", r"full moon", r"midnight")
INDOOR = words(
    r"lab(?:oratory)?", r"\w*room", r"hall", r"chapel", r"cathedral", r"church", r"crypt", r"library", r"tavern",
    r"dungeon", r"shop", r"manor", r"study", r"salon", r"indoors", r"workshop", r"palace", r"barn", r"brewery")
OUTDOOR = words(
    r"forest", r"clearing", r"graveyard", r"battlefield", r"sky", r"sea", r"ocean", r"beach", r"cliff", r"mountains?",
    r"meadow", r"glade", r"grove", r"ruins", r"outdoors", r"garden", r"swamp", r"moonwell", r"road", r"street",
    r"valley", r"river", r"lake", r"desert", r"city", r"village", r"clouds")

# What in a brief already settles a feature
COVERS = {
    "setting": [INDOOR, OUTDOOR, UNDERWATER, words(
        r"cave", r"grotto", r"temple", r"throne", r"castle", r"altar", r"stage", r"shrine", r"cavern", r"pool", r"tower",
        r"mausoleum", r"tomb", r"cloister", r"gate", r"arena", r"market(?: stall)?", r"stables", r"cellar", r"morgue",
        r"ossuary", r"underdark", r"forge", r"vestry", r"spring", r"corridor", r"confessional", r"camp",
        r"\w+ background")],
    "lighting": [words(
        r"\w* ?lighting", r"moonlight", r"moonlit", r"candlelight", r"sunlight", r"sunset", r"sunrise", r"backlighting",
        r"light rays", r"god rays", r"spotlight", r"hellfire", r"torchlight", r"firelight", r"lamplight", r"golden hour",
        r"daylight", r"sunbeams?", r"\w+ (?:light|glow)", r"night", r"lightning")],
    "outfit": [words(
        r"\w*dress", r"armou?r", r"robes?", r"habit", r"uniform", r"cloth(?:es|ing)", r"bodysuit", r"kimono", r"apron",
        r"shirt", r"cloak", r"cape", r"veil", r"\w*coat", r"\w*gown", r"tunic", r"hood(?:ed)?", r"outfit", r"vestments",
        r"jacket", r"vest", r"waistcoat", r"shroud", r"scarf")],
    "pose": [STATIC, ACTION, words(
        r"floating", r"praying", r"crouching", r"holding", r"carrying", r"arms \w+", r"hands? \w+", r"enthroned",
        r"beckoning", r"drinking", r"reaching", r"seated")],
    "expression": [words(
        r"smil\w*", r"smirk\w*", r"smug", r"grin\w*", r"laugh\w*", r"angry", r"serious", r"stern", r"calm", r"serene",
        r"glar\w*", r"determined", r"focused", r"surprised", r"startled", r"stoic", r"regal", r"cold stare", r"grim",
        r"fierce", r"wink", r"crying", r"tongue out", r"eyes closed", r"giggling", r"singing", r"proud", r"\w+ expression")],
    "effect": [words(
        r"magic(?: circle)?", r"aura", r"sparkles", r"runes", r"\w+ smoke", r"particles", r"energy", r"pollen", r"steam",
        r"mist", r"explosion", r"lightning")],
    "display": [words(
        r"cushion", r"pedestal", r"table", r"stand", r"case", r"pillow", r"box", r"perched", r"lying on", r"resting",
        r"floating")],
}
HAIR = words(r"\w+ hair", r"hair \w+", r"ponytail", r"braids?", r"bun", r"bald", r"hood(?:ed)?", r"helmet")
EYES = words(r"\w+ eyes")

# What a role does when a picture is switched to Action and its brief has no movement in it
ROLE_ACTION = [
    (words(r"archer", r"ranger", r"huntress", r"hunter", r"bow"), "drawing bow, aiming"),
    (words(r"mage", r"witch", r"sorceress", r"wizard", r"druid", r"alchemist", r"priestess", r"cleric", r"lich"),
     "casting spell, outstretched arm, swirling magic"),
    (words(r"knight", r"warrior", r"paladin", r"templar", r"greatsword", r"sword", r"axe", r"inquisitor"),
     "swinging weapon, lunging forward"),
    (words(r"wolf", r"cat", r"fox", r"shark", r"harpy", r"beast"), "leaping forward, claws out"),
]


def split(text: str) -> list:
    """Tags at the top level: commas inside (a, b:1.2) do not split."""
    out, depth, cur = [], 0, ""
    for ch in text or "":
        depth += (ch == "(") - (ch == ")")
        if ch in ",\n" and depth <= 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return [t.strip() for t in out + [cur] if t.strip()]


def tidy(parts: list) -> str:
    """One prompt line without repeated tags."""
    seen, out = set(), []
    for tag in split(", ".join(p for p in parts if p)):
        key = re.sub(r"[_\s]+", " ", tag).lower()
        if key not in seen:
            seen.add(key)
            out.append(tag)
    return ", ".join(out)


def covered(slot: str, brief: str) -> str:
    """The words in the brief that already settle a feature, or ""."""
    for rule in COVERS.get(slot, ()):
        found = rule.search(brief)
        if found:
            return found.group(0)
    return ""


def people(brief: str, kind: dict) -> str:
    """none | one | several: who is in the picture."""
    if "no humans" in brief.lower():
        return "none"
    if SEVERAL.search(brief) and (ONE.search(brief) or kind["people"] != "none" or "multiple" in brief):
        return "several"
    if ONE.search(brief) or kind["people"] == "one":
        return "one"
    return "none"


def fits(line: str, context: str, movement: bool = False) -> bool:
    """False for a place or a light that cannot be in the same picture as the context."""
    has = lambda pattern: re.search(pattern, line, re.I)
    if UNDERWATER.search(context) and has(r"candle|torch|fire|lantern|hearth|sunset|golden hour|window"):
        return False
    if NIGHT.search(context) and has(r"sun|golden hour|daylight"):
        return False
    indoor, outdoor = bool(INDOOR.search(context)), bool(OUTDOOR.search(context))
    if indoor and not outdoor and has(r"through trees|dappled|fireflies"):
        return False
    if outdoor and not indoor and has(r"through window|hearth|stained glass|candle"):
        return False
    return not (movement and has(r"study|armchair|library|shop|salon|tavern"))      # no room to move


def pool(slot: str, entry: dict, kind: dict) -> list:
    """The lines a feature can pick from."""
    if slot == "camera":
        return kind["camera"]
    if slot in THEME_SLOTS:
        return library.themes().get(entry.get("theme") or "", {}).get(slot, [])
    return library.features().get(slot, [])


def defaults(entry: dict, kind_id: str) -> dict:
    """The starting value of every feature: "auto", "off" or a fixed line."""
    kind, out = library.kinds()[kind_id], {}
    for slot in SLOTS[kind["features"]]:
        lines = pool(slot, entry, kind)
        if slot in ALWAYS_FIXED:
            out[slot] = lines[0] if lines else "off"
        else:
            out[slot] = "off" if slot == "effect" else "auto"
    if entry.get("camera") and kind_id == entry["kind"]:
        out["camera"] = entry["camera"]
    return out


def look_for(entry: dict, brief: str, lines: list) -> str:
    """Hair and eyes picked by the entry's id, so a character keeps one face across renders."""
    if not lines:
        return ""
    line = random.Random(entry["id"]).choice(lines)
    return ", ".join(t for t in split(line) if not (EYES if "eyes" in t else HAIR).search(brief))


def chosen_loras(recipe: dict) -> list:
    known = {l["id"]: l for l in library.loras()}
    return [{**known[p["id"]], "strength": p["strength"]} for p in recipe.get("loras", []) if p["id"] in known][:3]


def compose(entry: dict, recipe: dict, seed: int) -> dict:
    """{"prompt", "guard", "notes", "loras"} for one render. The guard line goes to the
    sampler only; nothing on the page shows it."""
    kind = library.kinds()[recipe["kind"]]
    brief_text = recipe["brief"]
    cast = people(brief_text, kind)
    notes = []

    def note(slot, status, why=""):
        notes.append({"slot": slot, "status": status, "why": why})

    brief = split(brief_text)
    who = [t for t in brief if COUNT.fullmatch(t)]
    rest = [t for t in brief if t not in who and t.lower() != "no humans"]
    if cast == "one" and not who:
        who = ["1girl", "solo"]

    movement = ""
    if kind.get("movement") and cast != "none":
        still = [t for t in rest if STATIC.search(t) and not ACTION.search(t)]
        if still:
            note("pose", "dropped", ", ".join(still))
        moves = [t for t in rest if ACTION.search(t)]
        if not moves:
            moves = [next((a for rule, a in ROLE_ACTION if rule.search(brief_text)), "striding forward, reaching out")]
            note("pose", "added", moves[0])
        rest = [t for t in rest if t not in still and t not in moves]
        movement = f"({', '.join(moves)}:1.25), dynamic pose"

    picked, context = {}, brief_text
    for slot in SLOTS[kind["features"]]:
        value = (recipe["features"].get(slot) or "off").strip()
        if value == "off":
            continue
        if slot in PEOPLE_SLOTS and cast == "none":
            note(slot, "skipped", "nobody in the picture")
            continue
        found = covered(slot, brief_text)
        if value not in ("auto", "random"):
            picked[slot] = value
            note(slot, "clash" if found else "added", found or value)
            continue
        if value == "auto":
            if slot not in ALLOWED[recipe["fill"]]:
                note(slot, "open")
                continue
            if found or (slot == "pose" and movement):
                note(slot, "skipped", found or "the movement")
                continue
            if cast == "several" and slot in PEOPLE_SLOTS:
                note(slot, "skipped", "several characters")
                continue
        lines = pool(slot, entry, kind)
        if slot == "look" and value == "auto":
            line = look_for(entry, brief_text, lines)
        else:
            good = [x for x in lines if slot not in THEME_SLOTS or fits(x, context, bool(movement))]
            line = random.Random(f"{seed}:{slot}").choice(good) if good else ""
        if line:
            picked[slot] = line
            note(slot, "added", line)
            if slot == "setting":
                context += ", " + line          # the light has to suit the place
        else:
            note(slot, "skipped", "nothing in the pool suits the brief")

    camera = picked.get("camera", "")
    if movement and not FRAMING.search(camera):
        camera = tidy(["full body", camera])    # without a framing, action collapses to a half figure
    if cast == "none" and kind["features"] != "item":
        camera = re.sub(r"\b(full body|cowboy shot|upper body)\b", "wide shot", camera, flags=re.I)

    loras = chosen_loras(recipe)
    prompt = tidy(
        ["general", picked.get("style", ""), ", ".join(who), "(no humans:1.3)" if cast == "none" else "adult",
         movement, camera, kind.get("tags", ""), ", ".join(rest),
         "" if cast == "none" else "(fully clothed, high collar:1.15)"]
        + [picked.get(s, "") for s in ("look", "outfit", "display", "pose", "expression", "effect", "setting", "lighting")]
        + [f"({picked['palette']}:0.6)" if picked.get("palette") else "", "detailed background", recipe.get("extra", "")]
        + [l.get("trigger", "") for l in loras])

    g = library.guards()
    by_cast = {"none": g.get("no_people", ""), "one": g.get("one_person", ""), "several": ""}
    guard = tidy([g.get("always", ""), g.get("family_friendly", ""), kind.get("avoid", ""), by_cast[cast],
                  recipe.get("avoid", "")])
    return {"prompt": prompt, "guard": guard, "notes": notes, "loras": loras}


def check(entry: dict, recipe: dict) -> list:
    """What will make this picture useless, in plain words, with a fix the page can apply."""
    kinds, fmt = library.kinds(), library.formats()[entry["format"]]
    kind, brief, out = kinds[recipe["kind"]], recipe["brief"], []

    def say(text, switch=None):
        item = {"text": text}
        if switch in fmt["kinds"]:
            item.update(kind=switch, label=f"Switch to {kinds[switch]['name']}")
        out.append(item)

    if not brief.strip():
        return [{"text": "The brief is empty, so the model would invent a picture."}]
    cast, moving = people(brief, kind), ACTION.search(brief)
    if kind.get("movement") and not moving:
        say("Action needs a movement and the brief has none. One that suits the character is added; "
            "your own will look better.")
    if kind["people"] == "one" and cast == "several":
        say(f"The brief has several people, which {kind['name'].lower()} crops badly.", "scene")
    if kind["people"] == "one" and cast == "none":
        say("The brief says nobody is in the picture, but this kind is for a character.", "scene")
    if recipe["kind"] == "item" and cast != "none":
        say("Item pictures leave people out, but the brief has a character.", "portrait")
    if recipe["kind"] == "closeup" and moving:
        say(f"“{moving.group(0)}” will mostly fall outside a close-up.", "action")
    if len(split(brief)) > 22:
        say("Long brief: past about 20 tags the model starts dropping some. Put the most important first.")
    return out
