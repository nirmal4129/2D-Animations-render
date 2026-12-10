"""Stage a video: videos/<id>/script.json plus its narration timing -> videos/<id>/manifest.json and storyboard.json.

python engine/adapt.py <video_id>

The script says, line by line, who speaks, who acts, how each of them feels and what they do (schemas/script_schema.py);
beats.json says when each scene is spoken and timestamps.json when each word is. This file turns that into
performance (lips on the speaker's words, faces and body language for each feeling, actions on the line's first word,
listeners turning to the speaker), coverage (shots cut at lines, framed on whoever the line is about) and lettering
(name labels; in the motion comic, speech balloons and sound effects). The world is 1920x1080 with the
ground at y=850 and figures ~190 units tall at s=1.
"""
from __future__ import annotations

import difflib
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"  # the art always comes from this checkout (tests point ROOT at temporary videos)
sys.path.insert(0, str(ASSETS.parent / "schemas"))
import script_schema as SS  # noqa: E402

FPS, GF = 30, 850  # frame rate, world ground line
FR = dict(W=1920, H=1080, S0=1.5, CY=-20, CS=0.8, title_y=400)  # frame, default scale, crowd, text
SIZES = {"child": 0.62, "urchin": 0.7, "master": 1.06, "jesus": 1.06, "golem": 2.0, "jack": 1.15, "duke": 1.02,
         "ben": 1.12, "mephisto": 1.1, "doom_god": 1.1, "king": 1.04,
         **{d: 1.04 for d in ("doom", "doombot", "doom_ultimate", "doom_1602", "doom_iron", "doom_2099", "doom_6160")}}
# performance: (gesture size, tempo) per art. Holy figures and elders move less and slower, a child bigger and
# quicker; every instance also gets a seeded +-8% so two figures of one kind never gesture identically.
PROFILE = {"jesus": (0.85, 1.5), "master": (0.75, 1.6), "angel": (0.9, 1.3), "elder": (0.85, 1.3), "monk": (0.8, 1.4),
           "nun": (0.85, 1.3), "widow": (0.85, 1.3), "child": (1.15, 0.75), "nasruddin": (1.15, 0.9), "dancer": (1.1, 0.8),
           "golem": (1.2, 1.7), "rabbi": (0.85, 1.3), "jack": (1.25, 0.65), "herojack": (1.15, 0.75),
           "mayor": (0.8, 1.4), "duke": (0.8, 1.3), "emperor": (0.8, 1.5), "urchin": (1.15, 0.75), "soldier": (1.0, 0.85),
           "king": (0.8, 1.4), "householder": (0.95, 1.1), "pharisee": (0.85, 1.3), "beggar": (0.9, 1.2), "blind": (0.8, 1.3),
           "mephisto": (1.1, 0.9), "ben": (1.15, 1.2), "johnny": (1.15, 0.8), "strange": (0.9, 1.1), "cynthia": (0.95, 1.1),
           **{d: (0.85, 1.3) for d in ("doom", "doombot", "doom_ultimate", "doom_1602", "doom_god", "doom_iron", "doom_2099", "doom_6160")}}
GESTURE_JOINTS = {"arm_left", "forearm_left", "arm_right", "forearm_right", "head"}
VEHICLES = {"jet", "helicopter", "tank", "truck", "car"}  # arrive when the narration names them
SKY_OBJECTS = {"star", "moon", "sun", "cloud", "dove", "birds", "eagle"}  # never framed by the camera
FLICKER = {"lamp", "candle", "fire"}
FLYERS = {"angel"}  # no contact shadow
POSES = {
    "rest": {"arm_left": 0, "forearm_left": 0, "arm_right": 0, "forearm_right": 0, "head": 0},
    "raise": {"arm_left": 150, "forearm_left": 0, "arm_right": -150, "forearm_right": 0, "head": -3},
    "reach": {"arm_left": 0, "forearm_left": 0, "arm_right": -80, "forearm_right": -10, "head": -4},
    "bless": {"arm_left": 0, "forearm_left": 0, "arm_right": -130, "forearm_right": 30, "head": 4},
    "pray": {"arm_left": -25, "forearm_left": -60, "arm_right": 25, "forearm_right": 60, "head": 5},
    "explain": {"arm_left": 15, "forearm_left": -70, "arm_right": -15, "forearm_right": 70},
    "open": {"arm_left": 35, "forearm_left": -20, "arm_right": -60, "forearm_right": -30},
    "gather": {"arm_left": 55, "forearm_left": -95, "arm_right": -55, "forearm_right": 95, "head": 6},  # both hands lift the hem / gather the robe
    "embrace": {"arm_left": -60, "forearm_left": -40, "arm_right": 60, "forearm_right": 40, "head": 4},
    "fear": {"arm_left": 70, "forearm_left": -70, "arm_right": -70, "forearm_right": 70, "head": -4},
    "sad": {"arm_left": -15, "forearm_left": -40, "arm_right": 15, "forearm_right": 40, "head": 10},
    "sit_arms": {"arm_left": 15, "forearm_left": -50, "arm_right": -15, "forearm_right": 50, "head": 0},
    "read": {"arm_left": -30, "forearm_left": -95, "arm_right": 30, "forearm_right": 95, "head": 12},
    "carry": {"arm_left": -20, "forearm_left": -75, "arm_right": 20, "forearm_right": 75, "head": 4},
    "eat": {"arm_left": 0, "forearm_left": 0, "arm_right": 20, "forearm_right": 150, "head": -3},
    "knead_a": {"arm_left": -30, "forearm_left": -40, "arm_right": 30, "forearm_right": 40, "head": 12},
    "knead_b": {"arm_left": -15, "forearm_left": -70, "arm_right": 15, "forearm_right": 70, "head": 10},
    "wave": {"arm_left": 0, "forearm_left": 0, "arm_right": -155, "forearm_right": -20, "head": -3},
    "shoulder": {"arm_left": 125, "forearm_left": -105, "arm_right": -125, "forearm_right": 105, "head": 4},  # hands up on the load
    "sweep_a": {"arm_left": -45, "forearm_left": -25, "arm_right": 5, "forearm_right": 35, "head": 10, "torso": -3},
    "sweep_b": {"arm_left": -5, "forearm_left": -35, "arm_right": 45, "forearm_right": 25, "head": 10, "torso": 3},
    "fly": {"arm_left": 10, "forearm_left": 0, "arm_right": -165, "forearm_right": 0, "head": -4, "leg_left": 8, "leg_right": -6},
    "thrust": {"arm_left": 0, "forearm_left": 0, "arm_right": -90, "forearm_right": 0, "head": -3},
}
# Body language of each feeling (intensity 2 at 70%, 3 in full; 1 is the face alone). None: the face says it all.
# The face of each is stage.html FACE; the names are script_schema.EMOTIONS.
EMOTION_BODY = {
    "neutral": None, "calm": {"arm_left": -15, "forearm_left": -55, "arm_right": 15, "forearm_right": 55, "head": 3},
    "serene": {"arm_left": -15, "forearm_left": -55, "arm_right": 15, "forearm_right": 55, "head": 2},
    "happy": {"arm_left": 30, "forearm_left": -10, "arm_right": -30, "forearm_right": 10, "head": -3},
    "joy": {"arm_left": 70, "forearm_left": -10, "arm_right": -70, "forearm_right": 10, "head": -5},
    "love": {"arm_left": -30, "forearm_left": -85, "arm_right": 30, "forearm_right": 85, "head": 7},  # hands to the heart
    "hope": {"arm_left": -25, "forearm_left": -65, "arm_right": 25, "forearm_right": 65, "head": -8},  # clasped, looking up
    "awe": {"arm_left": 40, "forearm_left": 20, "arm_right": -40, "forearm_right": -20, "head": -9},
    "curious": {"arm_left": 0, "forearm_left": 0, "arm_right": 20, "forearm_right": 140, "head": 9},  # hand to the chin
    "amused": {"arm_left": -15, "forearm_left": -45, "arm_right": 15, "forearm_right": 45, "head": 5},
    "surprise": {"arm_left": 50, "forearm_left": -40, "arm_right": -50, "forearm_right": 40, "head": -5},
    "shocked": {"arm_left": 60, "forearm_left": -60, "arm_right": -60, "forearm_right": 60, "head": -5},
    "fear": POSES["fear"],
    "worried": {"arm_left": -20, "forearm_left": -70, "arm_right": 20, "forearm_right": 70, "head": 5},  # wringing hands
    "sad": POSES["sad"], "grief": {"arm_left": -20, "forearm_left": -130, "arm_right": 20, "forearm_right": 130, "head": 14},
    "shame": {"arm_left": -10, "forearm_left": -30, "arm_right": 10, "forearm_right": 30, "head": 15},
    "weary": {"arm_left": -5, "forearm_left": -10, "arm_right": 5, "forearm_right": 10, "head": 9},
    "despair": {"arm_left": -5, "forearm_left": -140, "arm_right": 5, "forearm_right": 140, "head": 16},  # hands to the head
    "angry": {"arm_left": 22, "forearm_left": 18, "arm_right": -22, "forearm_right": -18, "head": -2},  # fists out, tense
    "rage": {"arm_left": 22, "forearm_left": 18, "arm_right": -125, "forearm_right": -30, "head": -4},  # a fist raised
    "contempt": {"arm_left": 38, "forearm_left": -95, "arm_right": -38, "forearm_right": 95, "head": -7},  # hands on hips
    "pride": {"arm_left": 38, "forearm_left": -95, "arm_right": -38, "forearm_right": 95, "head": -9},
    "cunning": {"arm_left": -20, "forearm_left": -100, "arm_right": 20, "forearm_right": 100, "head": 5},  # steepled fingers
    "determined": {"arm_left": 8, "forearm_left": 6, "arm_right": -8, "forearm_right": -6, "head": -3},
    "menace": {"arm_left": 30, "forearm_left": 30, "arm_right": -30, "forearm_right": -30, "head": 6},
}
STRONG = {"joy", "love", "awe", "surprise", "shocked", "fear", "sad", "grief", "despair", "angry", "rage", "shame", "menace", "hope"}
LEAP = {"jack": 300, "herojack": 220}  # how high a leap goes (x figure scale); others hop ~30
LEGS_STAND = {"leg_left": 0, "leg_right": 0}
LEGS_SIT = {"leg_left": -75, "leg_right": 75}  # folded inward: reads as cross-legged in front view
LEGS_RIDE = {"leg_left": 38, "leg_right": -38}  # astride: one leg down each flank
CROWD_POSES = {"raise": POSES["raise"], "laugh": POSES["raise"], "wave": POSES["wave"], "cower": POSES["fear"], "scream": POSES["fear"],
               "bow": {**POSES["pray"], "head": 14}, "pray": POSES["pray"], "point": POSES["reach"], "reach": POSES["reach"], "bless": POSES["bless"]}
# The words that say an action happens: a narrated action lands on its verb, not on the line's first word
VERB_WORDS = {k: re.compile(v) for k, v in {
    "fly": r"fl(y|ew|ies|ying|own)|soar\w*|launch\w*|rocket\w*|swoop\w*|zoom\w*", "land": r"land\w*|touch\w*",
    "punch": r"punch\w*|hits?|struck|strikes?|knock\w*|smash\w*|slam\w*|fought|beat|beats|crash\w*|threw|throws?",
    "strike": r"strikes?|struck|hits?|swung|swing\w*|smash\w*|beat\w*|knock\w*|punch\w*",
    "blast": r"blast\w*|fire[sd]?|firing|shot|shoots?|spray\w*|beam\w*|burn\w*", "power": r"power\w*|glow\w*|charg\w*|switch\w*|roar\w*",
    "fall": r"f[ae]ll\w*|crash\w*|collaps\w*|tumbl\w*|slid|slips?|dropped|flying", "dash": r"dash\w*|blur\w*|sped|zip\w*|flash\w*",
    "run": r"ran|run\w*|rush\w*|rac(e|ed|es|ing)|fled|flee\w*|hurri\w*|charg\w*", "jump": r"jump\w*|leap\w*|sprang|hop\w*",
    "walk": r"walk\w*|came|comes|went|goes|step\w*|stroll\w*|limp\w*|wander\w*|climb\w*",
    "raise": r"rais\w*|lift\w*|held|hold\w*|toss\w*|threw|throws?|cheer\w*", "point": r"point\w*|show\w*|order\w*",
    "laugh": r"laugh\w*|chuckl\w*|grin\w*|smil\w*|whoop\w*", "weep": r"wept|weep\w*|cr(y|ied|ies)|tears|sob\w*",
    "nod": r"nod\w*|agree\w*", "shake": r"shook|shak\w*|refus\w*", "embrace": r"embrac\w*|hug\w*|arms", "hug": r"embrac\w*|hug\w*|held|arms",
    "kneel": r"kneel\w*|knelt", "sit": r"sat|sits?|sitting|seated", "stand": r"stood|stands?|standing|rose|climb\w*|jump\w*|got|gets",
    "look": r"look\w*|star(e|ed|es|ing)|watch\w*|saw|sees?|gaz\w*|turn\w*|noticed", "listen": r"listen\w*|heard|hears?",
    "give": r"gave|giv\w*|hand\w*|offer\w*", "hold": r"held|holds?|took|takes?|picked|grab\w*|carr\w*|clicked",
    "drop": r"drop\w*|threw|throws?|smash\w*", "work": r"work\w*|buil[dt]\w*|hammer\w*|weld\w*|cut\w*|chisel\w*|row\w*",
    "pray": r"pray\w*", "bow": r"bow\w*", "bless": r"bless\w*", "gather": r"gather\w*|hitch\w*|tuck\w*", "cower": r"cower\w*|hid\w*|flinch\w*|shr[ai]nk|crouch\w*",
    "scream": r"scream\w*|shout\w*|yell\w*|cried", "read": r"read\w*|found", "eat": r"ate|eat\w*", "sleep": r"sl(ept|eep\w*)|asleep",
    "wave": r"wav\w*", "dance": r"danc\w*", "reach": r"reach\w*|grab\w*|pull\w*", "meditate": r"meditat\w*",
    "sweep": r"sweep\w*|swept", "shoulder": r"shoulder\w*|lift\w*|carr\w*", "ride": r"r[oi]de\w*|riding", "lie": r"l(ie|ay|ying)\w*",
}.items()}


def stresses(ws: list[dict], lo: int, hi: int, gap: int, lead: int = 8) -> list[int]:
    """Frames for gestures that land on the stressed words (long words, names, numbers, a word before a comma or a
    full stop), at least `gap` apart; a long run without one gets an evenly spaced beat so nobody freezes."""
    out = []
    for k, w in enumerate(ws):
        core = re.sub(r"[^\w]", "", w["word"])
        if len(core) >= 6 or re.search(r"[,;:!?.]$", w["word"]) or (k and core[:1].isupper()) or any(c.isdigit() for c in core):
            g = F(w["start"]) - lead
            if lo <= g <= hi and (not out or g - out[-1] >= gap):
                out.append(g)
    pts, fill = [lo - gap] + out + [hi + gap], []
    for a, b in zip(pts, pts[1:]):
        k = int((b - a) // (1.8 * gap))
        fill += [round(a + (b - a) * j / (k + 1)) for j in range(1, k + 1)]
    return sorted(out + [g for g in fill if lo <= g <= hi])


def on_verb(ws: list[dict], act: str, after: int = 0) -> int | None:
    """The frame of the first word (from `after`) that says this action happens, if the line has one."""
    rx = VERB_WORDS.get(act.partition(":")[0])
    return next((F(w["start"]) for w in ws[after:] if rx and rx.fullmatch(norm(w["word"]))), None) if rx else None


STRIKE_L, STRIKE_R = {"arm_left": 95, "forearm_left": 10, "arm_right": 20}, {"arm_right": -95, "forearm_right": -10, "arm_left": -20}
LEGS_KNEEL = {"leg_left": -40, "leg_right": 40}
SINK = {"stand": 0, "sit": 28, "kneel": 14}  # how far the hips drop (x figure scale)
MOUTH = {"a": "D", "e": "C", "i": "C", "o": "E", "u": "F", "y": "C", "m": "A", "b": "A", "p": "A", "f": "G", "v": "G", "l": "H", "w": "F"}
PACE = {"lore": (1.4, 3.0), "gospel": (1.0, 1.5), "zen": (2.2, 4.0)}  # seconds per shot: min, max (explainer pace)
MOVE = {"lore": 1.0, "gospel": 0.75, "zen": 0.5}  # how far a motivated camera move travels: zen barely moves
EST_MAX = 3.0  # seconds an establishing shot holds before cutting in to the people
JOIN = {"and", "but", "then", "when", "while", "so", "until", "because", "as", "who", "which"}
PROP_WORDS = {"lamp": r"lamps?|lanterns?", "candle": r"candles?", "scroll": r"scrolls?|parchment|letters?|books?",
              "fire": r"fires?|flames?|bonfire", "bread": r"bread|loaf|loaves", "cup": r"cup|chalice|wine",
              "cross": r"cross", "net": r"nets?", "boat": r"boats?", "bell": r"bells?", "drum": r"drums?",
              "mirror": r"mirror", "bucket": r"bucket", "stone": r"stone|boulder", "lotus": r"lotus|flower",
              "sheep": r"sheep|lambs?|flock", "donkey": r"donkey", "manger": r"manger", "tomb": r"tomb|grave",
              "table": r"table|desk", "mask": r"mask", "crown": r"crown", "portal": r"portal|gate",
              "basket": r"baskets?", "fish": r"fish|fishes", "coin": r"coins?|denarii|denarius", "coins": r"coins?|silver|denarii",
              "purse": r"purse|money", "ring": r"ring", "robe": r"robe", "sandals": r"sandals?", "broom": r"brooms?",
              "calf": r"calf", "horse": r"horses?", "pods": r"pods", "pig": r"pigs?|swine", "jar": r"jars?",
              "pot": r"pots?", "chest": r"chest|treasure", "seed": r"seeds?", "well": r"well", "rope": r"rope",
              "sword": r"swords?", "book": r"books?", "bowl": r"bowls?", "bag": r"bags?|sacks?", "knife": r"knife|knives",
              "staff": r"staff|rod", "palm": r"palms?|branch(es)?", "key": r"keys?", "bed": r"beds?", "throne": r"thrones?",
              "crate": r"crates?|weapons", "car": r"cars?", "truck": r"trucks?", "jet": r"jets?", "helicopter": r"helicopters?",
              "tank": r"tanks?", "tv": r"television|tv|news", "computer": r"computers?|screens?", "camera": r"cameras?",
              "case": r"case", "phone": r"phones?", "torch": r"torch(es)?",
              "teapot": r"teapot|tea", "rock": r"rock", "pearl": r"pearls?", "baby": r"baby|child|infant", "birds": r"birds?", "thorns": r"thorns?",
              "plant": r"plants?|grain|wheat|blade", "tree": r"tree", "dove": r"dove", "eagle": r"eagle", "oxen": r"oxen|ox", "flock": r"flock", "stones": r"stones|rocky", "vine": r"vines?|vineyard"}
_VB = {}
ARRIVE = {"came", "come", "comes", "arrived", "arrive", "arrives", "gathered", "joined", "flocked", "streamed"}
GROUPS = r"crowd|people|collectors|sinners|pharisees|scribes|multitude|villagers|disciples|neighbou?rs|throng|soldiers|fishermen|farmers|widows"
EDGE = (-170, 2090)  # just outside the frame: where entrances start and exits end
ARMS = {"arm_left", "forearm_left", "arm_right", "forearm_right"}
def carry_spot(th: dict, p: dict, kind: str) -> tuple[float, float]:
    """(base y offset from the holder's feet, prop scale) for a carried prop. In the hands: its base at chest height,
    as drawn. Across the shoulders (an animal): centred on the neck behind the head, widened to show past both sides
    of it; anything else shouldered is carried on the head."""
    pw, ph = prop_box(th["art"])
    if kind == "hold":
        return (-4 if th["art"] in LONG_TOOLS else -62) * p["s"], th["s"]  # a broom stands on the floor in the hands
    if th["art"] not in GRAZERS:  # an upright load (jar, basket, bundle) rides on the head, as drawn
        return -186 * p["s"], th["s"]
    ps = max(th["s"], 2.6 * 88 * p["s"] / pw)  # ~2.6 head widths: the load shows well past both sides of the head
    return -112 * p["s"] + 0.5 * ph * ps, ps
LONG_TOOLS = {"broom", "spear", "staff", "crook"}
SWAYERS = {"tree", "bush", "plant", "bamboo", "lily", "lotus", "vine", "thorns", "reed"}
GRAZERS = {"sheep", "flock", "pig", "oxen", "donkey", "hen", "calf", "frog", "fish", "wolf"}  # small idle life
FX_DEFAULT = "blue"
SKIPPED = []  # scripted actions that staged nothing (test_pipeline keeps this empty)
ACTED = []  # every scripted action: (id, act, cue frame, staged frame); a busy figure makes it land late


def F(t: float) -> int:
    return max(0, round(t * FPS))


def norm(w: str) -> str:
    return re.sub(r"[^a-z]", "", w.lower())


def act_beats(c: dict, person: bool, t0: float, t1: float, x: float, y: float, s: float) -> tuple[list, dict]:
    """Timed staging moves (script cast/prop `acts`) -> engine beats, and overrides (enter/exit/scale/idle)."""
    beats, extra = [], {}
    for a in c.get("acts", []):
        do, at = a["do"], t0 + (a.get("at") or 0)
        dur = a.get("dur") or (1.5 if do == "run" else 3.0)
        f = F(at)
        if do in ("walk", "limp", "run", "climb", "fly", "drift", "glide", "roll"):
            if do == "climb":
                tx, ty = x, (GF + (a["to"] - GF)) if a.get("to") is not None else y
            else:
                tx = a["to"] if a.get("to") is not None else x
                ty = a["toy"] if a.get("toy") is not None else y
            tr = {"y": ty} if do == "climb" else {"x": tx, "y": ty}
            if do == "roll":
                tr["rotation"] = -math.degrees((tx - x) / (60 * s))
            gait = {"gait": do} if do in ("walk", "limp", "run") and person else {}  # stage.html cycles the legs
            beats.append({"frame": f, "ease": F(dur), "transform": tr, **gait})
            if do == "climb" and person:
                k = 0
                for g in range(f, F(at + dur), 8):  # hand over hand: limbs swing every 8 frames
                    sw = 18 if k % 2 else -18
                    beats.append({"frame": g, "pose": {"leg_left": sw, "leg_right": -sw, "arm_left": -sw / 2, "arm_right": -sw / 2, "head": sw / 6}})
                    k += 1
                beats.append({"frame": F(at + dur), "pose": {**LEGS_STAND, "arm_left": 0, "arm_right": 0}})
            x, y = tx, ty
        elif do in ("raise", "reach", "bless"):
            beats.append({"frame": f, "pose": POSES[do]})
        elif do in ("lower", "stand"):
            beats.append({"frame": f, "pose": {**POSES["rest"], **(LEGS_STAND if do == "stand" else {})},
                          **({"transform": {"y": y, "rotation": 0}} if do == "stand" else {})})
        elif do in ("kneel", "bow"):
            sink = (SINK["kneel"] if do == "kneel" else 6) * s
            beats.append({"frame": f, "pose": {**POSES["pray"], **(LEGS_KNEEL if do == "kneel" else {})}, "transform": {"y": y + sink}})
        elif do == "sit":
            beats.append({"frame": f, "pose": {**LEGS_SIT, **POSES["sit_arms"]}, "transform": {"y": y + SINK["sit"] * s}})
        elif do == "breathe":
            beats.append({"frame": f, "expression": "calm"})
        elif do in ("lie", "collapse"):
            beats.append({"frame": f, "ease": 6 if do == "collapse" else 10, "transform": {"rotation": -90, "y": y - 40 * s}})
        elif do in ("rock", "dance", "whirl"):
            amp, period = 4 if do == "rock" else 8, 1.2
            end, k, g = F(min(t1, at + (a.get("dur") or t1 - at))), 0, f
            while g < end:
                sw = amp if k % 2 else -amp
                b = {"frame": g, "ease": max(2, F(period / 2)), "transform": {"rotation": sw}}
                if do != "rock" and person:
                    b["pose"] = POSES["raise"] if k % 2 else POSES["rest"]
                beats.append(b)
                g, k = g + max(2, F(period / 2)), k + 1
            beats.append({"frame": end, "transform": {"rotation": 0}})
        elif do == "sink":
            beats.append({"frame": f, "ease": F(dur), "transform": {"y": y + 60 * s}})
        elif do == "grow":
            extra["scale0"] = 0.15 * s
            beats.append({"frame": f, "ease": F(dur), "transform": {"scale": s}})
        elif do == "appear":
            extra["enter_frame"] = f
        elif do == "vanish":
            extra["exit_frame"] = f
        elif do == "flicker":
            extra["idle"] = "flicker"
    return beats, extra


def posture(beats: list[dict], f: int) -> str:
    """stand / sit / kneel at frame f, read from the last leg pose so far."""
    p = "stand"
    for b in sorted(beats, key=lambda b: b["frame"]):
        if b["frame"] > f:
            break
        leg = (b.get("pose") or {}).get("leg_left")
        if leg is not None and abs(leg) != 18:  # 18 = a climbing swing, not a posture
            p = "sit" if abs(leg) >= 70 else "kneel" if abs(leg) >= 30 else "stand"
    return p


def rest_arms(p: str) -> dict:
    return {"stand": POSES["rest"], "sit": POSES["sit_arms"], "kneel": POSES["pray"]}[p]


def walk_frames(dist: float, how: str) -> int:
    """How long a walk/run of `dist` units takes: ~150 units a second walking, ~330 running (never over 5 s)."""
    return max(18, min(150, round(dist / (5 if how == "walk" else 11))))


def perform_lines(people: list[dict], crowd: list[dict], said: list[dict], lines: list[dict], start_f: int, end_f: int,
                  things: dict | None = None, extra_props: list | None = None, fxs: dict | None = None,
                  stay: set | None = None) -> tuple[list, list]:
    """Act the scene's lines. people: {item, who, kind, x, y, s} (beats are added to item in place); things: prop id ->
    {item, id, art, x, y, s}. Everyone and everything comes on and goes off on the line that cues it (`enter`/`exit`,
    or, for a person, the first line that uses them), props move and are carried (hold/shoulder/give/drop).
    Returns talk [(speaker item, first frame, last frame)] and cues, one per line: (f0, f1, subject item or None,
    emotion of the subject, intensity, speaker item or None, the crowd acts, items acting on the line) for the shot planner."""
    things, extra_props, fxs = things or {}, extra_props if extra_props is not None else [], fxs or {}
    byid = {p["who"]: p for p in people}
    attached = []  # [thing, holder, kind, from frame, to frame or None]
    riding = []  # [rider, animal, backwards, seat offset] while mounted
    feeling = {p["who"]: p["item"]["rig"].get("expression", "neutral") for p in people}

    scripted = [False]  # set while a scripted action is staged: its beats outrank the automatic gestures

    def add(p, f, **b):
        if start_f <= f <= end_f:
            p["item"]["beats"].append({"frame": f, **b, **({"_act": True} if scripted[0] else {})})

    # ---- who and what is on screen when: entrances on their cue, everything else from the start
    lf = []
    for ln in lines:
        ws = said[ln["w0"]:ln["w1"] + 1]
        lf.append((F(ws[0]["start"]), F(ws[-1]["end"])) if ws else None)
    first, entr, exits, named_at = {}, [], [], {}  # entr / exits: (who, line, how) in script order; someone may leave and come back
    for li, ln in enumerate(lines):
        uses = {ln["by"], ln.get("to"), *ln["actors"], *ln["emotion"], *ln["action"]} - {"narrator", None}
        uses |= {a.split(":")[1] for a in ln["action"].values() if ":" in a and a.split(":")[1] in things}
        for w in uses | set(ln.get("move") or {}):
            first.setdefault(w, li)
        for tid, t in things.items():  # where each thing is first named
            rx = PROP_WORDS.get(t["art"])
            if rx and tid not in named_at and t["art"] not in SKY_OBJECTS and tid not in (ln.get("offscreen") or ()) \
                    and t["art"] not in (ln.get("offscreen") or ()) and any(re.fullmatch(rx, norm(w)) for w in ln["say"].split()):
                named_at[tid] = li
        for e in ln.get("enter") or []:
            who, _, how = e.partition(":")
            entr.append((who, li, how or None))
        for e in ln.get("exit") or []:
            who, _, how = e.partition(":")
            exits.append((who, li, how or None))
    for tid, li in named_at.items():  # the words name a thing: it is there while they do
        cued = [k for k, e in enumerate(entr) if e[0] == tid]
        if cued and entr[cued[0]][1] > li and not any(x[0] == tid and x[1] < entr[cued[0]][1] for x in exits):
            entr[cued[0]] = (tid, li, entr[cued[0]][2])  # named before its cue: it arrives on the word that names it
        elif not cued and li > 0 and first.get(tid, li + 1) > li and not any(x[0] == tid for x in exits) \
                and (things[tid]["art"] in VEHICLES or prop_box(things[tid]["art"])[1] * things[tid]["s"] < 140):
            entr.append((tid, li, None))  # a vehicle or a small thing first named partway through arrives on its word
    for who, li in first.items():  # a person the script first uses after the opening line walks on for it
        if li > 0 and who not in {e[0] for e in entr} and who not in (stay or ()) and (who in byid or who == "crowd"):  # (unless still here from the last scene)
            entr.append((who, li, None))

    # ---- arrivals: "X came / arrived" with a crowd in the scene walks the crowd on in waves (one group per such line)
    waves = {}  # line -> (first, last+1) crowd members who walk on for it
    arrive = [li for li, ln in enumerate(lines) if crowd and not any(e[0] == "crowd" and e[1] == li and e[2] for e in entr)
              and any(norm(w) in ARRIVE for w in ln["say"].split())
              and ("crowd" in ln["actors"] or "crowd" in ln["action"] or re.search(GROUPS, ln["say"].lower()))]
    if arrive:
        entr[:] = [e for e in entr if e[0] != "crowd" or e[2]]  # replace the all-at-once crowd entrance
        step = max(1, len(crowd) // len(arrive))
        for k, li in enumerate(arrive):
            waves[li] = (k * step, len(crowd) if k == len(arrive) - 1 else (k + 1) * step)
            entr.append(("crowd", li, "walk"))

    def edge(x):
        return EDGE[0] if x < 960 else EDGE[1]

    def come_on(it, x, y, s, how, f, person, back=False, maxf=999):
        how = how or ("walk" if person else "pop")
        f = max(start_f, f - (8 if how in ("walk", "run") else 0))
        tr = it["rig"]["transform"] if "rig" in it else it["transform"]
        fl = bool(it.get("flip"))
        if back:  # back again after leaving earlier in the scene: waits off stage meanwhile
            it["beats"].append({"frame": min(f, it.pop("exit_frame", f)), "transform": {"x": edge(x)}})
            if how == "fly":
                it["beats"].append({"frame": f, "ease": 30, "transform": {"x": x, "y": y}, "gait": "fly"})
            else:
                it["beats"].append({"frame": f + go(it, x, None, f, "run" if how == "run" else "walk", s) + 4, "flip": fl})
            return
        if how in ("walk", "run"):
            tr["x"] = edge(x)
            dur = go(it, x, None, f, how, s, minf=30, maxf=maxf)  # an entrance is always visible: 1 s+ of walking
            it["beats"].append({"frame": f + dur + 4, "flip": fl})  # arrived: turn to face the scene again
            it.update(enter_frame=f, animation="none")
        elif how == "fly":
            tr["y"], tr["x"] = y - 900, x
            it["beats"].append({"frame": f, "ease": 30, "transform": {"y": y}, "gait": "fly"})
            it.update(enter_frame=f, animation="none")
        else:
            it.update(enter_frame=f, animation=how if how in ("pop", "fade") else "fade")

    def go_off(it, x, y, s, how, f, person):
        how = how or ("walk" if person else "vanish")
        if how in ("walk", "run"):
            go(it, edge(x), None, f, how, s, gone=True)
        elif how == "fly":
            it["beats"].append({"frame": f, "ease": 30, "transform": {"y": y - 900}, "gait": "fly"})
            it["exit_frame"] = min(end_f, f + 30)
        else:
            it["exit_frame"] = min(end_f, f + 8)

    def cue_frame(li, word_rx=None):
        if lf[li] is None:
            return start_f
        if word_rx:  # a prop pops in on the word that names it
            for w in said[lines[li]["w0"]:lines[li]["w1"] + 1]:
                if re.fullmatch(word_rx, norm(w["word"])):
                    return F(w["start"])
        return lf[li][0]


    def near(p, f, gap=18):  # something already moves this character around f
        return any(abs(b["frame"] - f) <= gap and (set(b.get("pose") or {}) - {"head", "torso"} or "transform" in b)  # head bobs don't count
                   for b in p["item"]["beats"])

    def transient(p, f, pose, hold=40):
        if near(p, f):  # busy (arriving, nudged): do the gesture a beat later rather than drop it
            f += 20
            if near(p, f):
                return
        add(p, f, pose=pose)
        add(p, f + hold, pose=rest_arms(posture(p["item"]["beats"], f)))

    def set_posture(p, f, new):
        if posture(p["item"]["beats"], f) == new or near(p, f, 30):
            return
        legs = {"stand": LEGS_STAND, "sit": LEGS_SIT, "kneel": LEGS_KNEEL}[new]
        add(p, f, ease=12, pose={**legs, **rest_arms(new)}, transform={"y": p["y"] + SINK[new] * p["s"], "rotation": 0})

    def other(p, to=None, f=None):  # who an action is aimed at: the line's addressee, else the nearest figure
        if to in byid and byid[to] is not p:
            return byid[to]
        return min((q for q in people if q is not p and (f is None or q["item"].get("enter_frame", 0) <= f)),  # only those on stage by then
                   key=lambda q: abs(q["x"] - p["x"]), default=None)

    def perform(p, act, f, to=None):
        """A scripted action always happens: automatic gestures in its way give up their poses, and if the figure is
        still busy (arriving, walking, mid-action) the action waits for the next free moment instead of being lost."""
        for b in p["item"]["beats"]:
            if not b.get("_act") and f - 30 <= b["frame"] <= f + 60 and b.get("pose") and not set(b) & {"transform", "gait", "flip"}:  # 30 = near()'s reach
                del b["pose"]
        cue = f
        f = next((g for g in range(f, end_f - 10, 6) if g > f + 90 or not near(p, g, 30)), f)
        ACTED.append((p["item"]["id"], act, cue, f))
        was, scripted[0] = scripted[0], True
        staged = lambda: (sum(len(q["item"]["beats"]) for q in people), len(extra_props), len(attached), len(riding),
                          sum(len(t["item"]["beats"]) for t in (things or {}).values()))
        n = staged()
        try:
            _perform(p, act, f, to)
        finally:
            scripted[0] = was
        if staged() == n and act.partition(":")[0] not in ("appear", "vanish", "stand", "sit", "kneel", "ride"):  # those may already hold
            SKIPPED.append((p["item"]["id"], act, f))

    def _perform(p, act, f, to=None):
        act, _, arg = act.partition(":")
        target = float(arg) if re.fullmatch(r"-?\d+(\.\d+)?", arg) else None
        thing = things.get(arg)
        if act == "hug":
            act = "embrace"
        s, standing = p["s"], posture(p["item"]["beats"], f) == "stand"
        if (act in ("embrace", "give", "punch", "strike") or act == "reach" and to in byid) and standing and not moving(p, f):  # contact: close the gap first
            o = byid.get(to) if act == "give" else other(p, to, f)
            gap = (150 if act == "embrace" else 170 if act == "reach" else 190) * s
            if o is not None and o is not p and abs(o["x"] - p["x"]) > gap + 60:
                tx = o["x"] - gap * (1 if o["x"] > p["x"] else -1)
                dur = max(24, round(abs(tx - p["x"]) / 4.5))
                add(p, f, flip=o["x"] < p["x"])  # walk forwards, toward them
                add(p, f, ease=dur, transform={"x": tx}, gait="walk")
                p["x"], f = tx, f + dur
        mount = next((r for r in riding if r[0] is p), None)
        if mount and (act in ("walk", "limp", "run", "stand", "jump", "dash", "fall") or act == "drop" and thing is mount[1]):  # climb down first
            riding.remove(mount)
            p["x"] = mount[1]["x"] + 110 * s * (-1 if facing_left(p, f) else 1)
            if act == "fall":  # thrown: flung clear and down in one motion, no polite step
                p["x"] = mount[1]["x"] + 200 * s * (-1 if facing_left(p, f) else 1)
                add(p, f, ease=6, pose={**LEGS_STAND, **POSES["fear"]}, transform={"x": p["x"], "y": p["y"] - 60 * s, "rotation": 0}, gait="walk")
                add(p, f + 7, ease=8, transform={"rotation": 82 * (-1 if p["x"] >= 960 else 1), "y": p["y"] - 30 * s}, pose=POSES["rest"])
                return
            add(p, f, ease=12, pose={**LEGS_STAND, **POSES["rest"]}, transform={"x": p["x"], "y": p["y"]}, gait="walk")
            if act in ("drop", "stand"):
                return
            f += 14
        if act == "ride" and thing and not mount:  # sit astride the animal's back, then go wherever it goes
            back = 0.55 * prop_box(thing["art"])[1] * thing["s"]
            dx = -40 * s * sum(r[1] is thing for r in riding)  # a second rider sits behind the first
            gap = thing["x"] + dx - p["x"]
            if abs(gap) > 40:  # walk up beside the animal before climbing on
                dur = max(12, round(abs(gap) / 4.5))
                add(p, f, flip=gap < 0)
                add(p, f, ease=dur, transform={"x": thing["x"] + dx - 30 * s * (1 if gap > 0 else -1)}, gait="walk")
                f += dur
            add(p, f, ease=14, pose={**LEGS_RIDE, **POSES["rest"]}, transform={"x": thing["x"] + dx, "y": thing["y"] - back + 34 * s})
            p["x"] = thing["x"] + dx
            p["item"]["z"] = max(p["item"]["z"], thing["item"]["z"] + 0.5)  # astride: in front of the animal's body
            riding.append([p, thing, facing_left(p, f) != bool(thing["item"].get("flip")), dx])
            return
        held = next((a[0] for a in attached if a[1] is p and a[4] is None), None)
        if act == "reach" and held and held["art"] in ("teapot", "jar", "pot", "bucket", "cup"):  # reaching with a vessel = pouring: tip it
            tip, x0 = -40 if facing_left(p, f) else 40, x_at(p, f)
            held["item"]["beats"] += [{"frame": f + 4, "ease": 10, "transform": {"rotation": tip, "x": x0 + 1.75 * tip * s}},
                                      {"frame": f + 70, "ease": 12, "transform": {"rotation": 0, "x": x0}}]
            return
        if act in ("pray", "raise", "reach", "point", "bless", "embrace", "gather", "read", "carry", "eat"):
            transient(p, f, POSES["reach" if act == "point" else act], {"pray": 70, "read": 70, "carry": 70}.get(act, 45))
        elif act in ("kneel", "sit", "stand"):
            set_posture(p, f, act)
        elif act == "meditate":
            set_posture(p, f, "sit")
            add(p, f, expression="calm")
        elif act == "bow":
            transient(p, f, {**POSES["pray"], "head": 14}, 36)
        elif act in ("nod", "shake"):
            a = 7 if act == "nod" else -7
            for k, d in enumerate((a, -a if act == "shake" else -1, a, 0)):
                add(p, f + k * 6, ease=5, pose={"head": d})
        elif act in ("look", "listen"):
            o = other(p, to, f)  # nobody else there: looks up and out
            transient(p, f, {"head": ((-6 if o["x"] > p["x"] else 6) if o else -9) + (4 if act == "listen" else 0)}, 50)
        elif act == "laugh":
            for k in range(4):
                add(p, f + k * 6, ease=4, pose={"head": -6 if k % 2 else 2, "torso": 2 if k % 2 else -2})
            add(p, f + 26, ease=8, pose={"head": 0, "torso": 0})
        elif act == "weep":
            transient(p, f, EMOTION_BODY["grief"], 75)
        elif act == "jump" and standing and not near(p, f, 24):
            up = LEAP.get(p["kind"], 30) * s
            add(p, f, ease=4, pose={"leg_left": 12, "leg_right": -12, **POSES["fear"]}, transform={"y": p["y"] + 6 * s})
            add(p, f + 4, ease=10, pose={"leg_left": -25, "leg_right": 25, **POSES["raise"]}, transform={"y": p["y"] - up})
            add(p, f + 22, ease=9, transform={"y": p["y"]})
            add(p, f + 31, ease=6, pose={**LEGS_STAND, **POSES["rest"]})
        elif act == "strike" and standing and not near(p, f, 20):
            o = other(p, to, f)
            d = 1 if (o["x"] if o else 1920) > p["x"] else -1
            arm = {"arm_right": -95, "forearm_right": -10} if d > 0 else {"arm_left": 95, "forearm_left": 10}
            add(p, f - 4, ease=4, pose={"arm_right": 20, "arm_left": -20, "head": -4})  # wind-up
            add(p, f, ease=3, pose=arm, transform={"x": p["x"] + 24 * s * d})
            add(p, f + 16, ease=10, pose=POSES["rest"], transform={"x": p["x"]})
            if o and not near(o, f + 3, 10):
                add(o, f + 3, ease=4, pose=POSES["fear"], transform={"x": o["x"] + 18 * o["s"] * d})
                add(o, f + 30, ease=12, pose=rest_arms(posture(o["item"]["beats"], f)), transform={"x": o["x"]})
        elif act == "work" and not near(p, f, 30):
            for k in range(6):
                add(p, f + k * 10, ease=8, pose=POSES["knead_a" if k % 2 else "knead_b"])
            add(p, f + 62, ease=10, pose=rest_arms(posture(p["item"]["beats"], f)))
        elif act == "fall" and not near(p, f, 20):
            d = -1 if p["x"] >= 960 else 1
            add(p, f, ease=4, pose=POSES["fear"])
            add(p, f + 6, ease=12, transform={"rotation": 82 * d, "y": p["y"] - 30 * s}, pose=POSES["rest"])
        elif act == "cower" and not near(p, f, 20):
            o = other(p, to, f)
            d = -1 if o and o["x"] > p["x"] else 1
            add(p, f, ease=6, pose={**POSES["fear"], "head": 8}, transform={"x": p["x"] + 22 * s * d, "y": p["y"] + 8 * s})
            add(p, f + 60, ease=14, pose=rest_arms(posture(p["item"]["beats"], f)), transform={"x": p["x"], "y": p["y"]})
        elif act == "scream":
            add(p, f, mouth="D")
            add(p, f + 20, mouth="X")
            transient(p, f, POSES["fear"], 40)
        elif act in ("sleep", "lie") and not near(p, f, 20):
            add(p, f, ease=14, transform={"rotation": -90, "y": p["y"] - 40 * s})
            if act == "sleep":
                add(p, f, expression="calm")
        elif act == "wave" and not near(p, f, 20):
            for k in range(4):
                add(p, f + k * 7, ease=6, pose={**POSES["wave"], "forearm_right": -35 if k % 2 else -5})
            add(p, f + 34, ease=10, pose=rest_arms(posture(p["item"]["beats"], f)))
        elif act in ("walk", "limp", "run"):
            if not standing:  # sitting, kneeling or lying: get up first
                add(p, f, ease=12, pose={**LEGS_STAND, **rest_arms("stand")}, transform={"y": p["y"], "rotation": 0})
                f += 14
            dx =(target - p["x"]) if target is not None else (200 if act == "run" else 60 if act == "limp" else 100) * s * (1 if p["x"] < 960 else -1)
            for q in sorted((q for q in people if q is not p), key=lambda q: abs(q["x"] - p["x"])):  # personal space: never end inside someone
                tx = p["x"] + dx
                if abs(tx - q["x"]) < 150 * s and (q["x"] - p["x"]) * dx > 0:
                    dx = q["x"] - 150 * s * (1 if dx > 0 else -1) - p["x"]
            dur = max(24, round(abs(dx) / {"run": 10, "limp": 2.5}.get(act, 4.5)))  # walking ~135 units a second, limping ~75
            if abs(dx) > 1:
                add(p, f, flip=dx < 0)  # walk forwards, never backwards
            add(p, f, ease=dur, transform={"x": p["x"] + dx}, gait=act)
            p["x"] += dx  # later lines act from where they stopped
        elif act == "appear":
            p["item"].update(enter_frame=min(max(f, start_f), end_f), animation="fade")
        elif act == "vanish":
            p["item"]["exit_frame"] = min(max(f, start_f), end_f)
        elif act in ("hold", "shoulder") and thing:
            holder = next((a[1] for a in attached if a[0] is thing and a[4] is None), None)
            if holder is not None and holder is not p:  # taken from someone: they hand it over
                return _perform(holder, f"give:{arg}", f, p["who"])
            if holder is None and standing and not moving(p, f):  # from the ground: walk to it, bend, lift it
                gap = thing["x"] - p["x"]
                if abs(gap) > 90 * s:
                    tx = thing["x"] - 60 * s * (1 if gap > 0 else -1)
                    dur = max(16, round(abs(tx - p["x"]) / 4.5))
                    busy = max((b["frame"] + (b.get("ease") or 0) for b in p["item"]["beats"]
                                if b["frame"] <= f and (b.get("_act") or "transform" in b)), default=start_f)
                    go_f = max(start_f, busy, f - dur)  # set off early, so the hands close on it as the words say so
                    add(p, go_f, flip=gap < 0)
                    add(p, go_f, ease=dur, transform={"x": tx}, gait="walk")
                    p["x"], f = tx, max(f, go_f + dur)
                add(p, f, ease=6, pose={"arm_right": -40, "forearm_right": -15, "arm_left": 15, "torso": 10, "head": 8}, transform={"y": p["y"] + 10 * s})
                add(p, f + 10, ease=8, pose={"torso": 0, "head": 0}, transform={"y": p["y"]})
                f += 6
            attach(thing, p, act, f)
        elif act == "give" and thing and to in byid:  # hand to hand: it crosses between them at arm's length
            o = byid[to]
            add(p, f, flip=o["x"] < p["x"])
            add(o, f, flip=p["x"] < o["x"])
            add(p, f, ease=8, pose=POSES["reach"])
            add(o, f + 6, ease=8, pose=POSES["reach"])
            release(thing, f + 8)
            thing["item"]["beats"].append({"frame": f + 2, "ease": 8, "transform": {"x": (p["x"] + o["x"]) / 2, "y": p["y"] - 80 * s}})
            attach(thing, o, "hold", f + 12)
            add(p, f + 30, ease=10, pose=rest_arms(posture(p["item"]["beats"], f)))
        elif act == "drop" and thing:  # it falls and bounces once where it lands
            release(thing, f)
            d = -1 if facing_left(p, f) else 1
            x1, gy, ts = p["x"] + 50 * s * d, thing["y"], thing["s"]
            thing["item"]["beats"] += [{"frame": f, "ease": 9, "transform": {"x": x1, "y": gy}},
                                       {"frame": f + 9, "ease": 4, "transform": {"y": gy - 14 * ts}},
                                       {"frame": f + 13, "ease": 4, "transform": {"y": gy}}]
            thing["x"] = x1
            add(p, f, ease=8, pose=POSES["reach"])
            add(p, f + 24, ease=10, pose=rest_arms(posture(p["item"]["beats"], f)))
        elif act == "sweep" and not near(p, f, 30):
            tool = next((a[0] for a in attached if a[1] is p and a[4] is None), None)
            for k in range(8):
                add(p, f + k * 9, ease=8, pose=POSES["sweep_a" if k % 2 else "sweep_b"], _keep=True)
                if tool:  # the broom swings about the hands: tilt it and slide its foot the other way (it pivots on its foot)
                    a = 16 if k % 2 else -16
                    lean = prop_box(tool["art"])[1] * tool["s"] * math.sin(math.radians(a))
                    tool["item"]["beats"].append({"frame": f + k * 9, "ease": 8, "transform": {"rotation": a, "x": p["x"] - lean}})
            if tool:
                tool["item"]["beats"].append({"frame": f + 76, "ease": 10, "transform": {"rotation": 0, "x": p["x"]}})
            add(p, f + 76, ease=10, pose=rest_arms(posture(p["item"]["beats"], f)))
        elif act == "dance" and standing:
            for k in range(8):
                add(p, f + k * 9, ease=8, pose=POSES["raise" if k % 2 else "open"], transform={"rotation": 6 if k % 2 else -6, "y": p["y"] - (10 * s if k % 2 else 0)})
            add(p, f + 74, ease=10, pose=POSES["rest"], transform={"rotation": 0, "y": p["y"]})
        elif act == "fly":  # rise and hover (fly:x travels there at that height); "land" comes down
            up = p["y"] - 170 * s
            tx = target if target is not None else p["x"]
            if tx != p["x"]:
                add(p, f, flip=tx < p["x"])
            add(p, f, ease=max(16, walk_frames(abs(tx - p["x"]), "run") // 2), pose=POSES["fly"], transform={"x": tx, "y": up, "rotation": 0}, gait="fly")
            p["item"]["shadow"] = p["item"].get("shadow", True)
            p["x"], p["air"] = tx, True
        elif act == "land":
            if not p.get("air") and p["y"] < GF - 60:  # perched (a tree, a wall): climb down to the ground
                p["y"] = GF
            add(p, f, ease=16, pose={**LEGS_STAND, **POSES["rest"]}, transform={"y": p["y"], "rotation": 0})
            p["air"] = False
        elif act == "dash":  # superspeed: there in a blink, a streak left behind
            tx = target if target is not None else p["x"] + 600 * (-1 if facing_left(p, f) else 1)
            x0 = p["x"]
            add(p, f, flip=tx < x0)
            add(p, f, ease=6, transform={"x": tx}, gait="run")
            fx = fxs.get(p["who"]) or FX_DEFAULT
            extra_props.append({"id": f"{p['item']['id']}-streak{f}", "asset": f"streak_{'gold' if fx == 'bolt' else fx}",
                                "transform": {"x": min(x0, tx), "y": p["y"] - 90 * s, "scale": abs(tx - x0) / 400, "rotation": 0},
                                "flip": False, "z": p["item"]["z"] - 0.2, "enter_frame": f, "exit_frame": f + 16,
                                "animation": "wipe", "beats": []})
            p["x"] = tx
        elif act in ("blast", "power", "punch"):
            fx = fxs.get(p["who"]) or FX_DEFAULT
            o = other(p, to, f)
            if act == "power":
                add(p, f, ease=10, pose=POSES["raise"])
                add(p, f + 50, ease=12, pose=rest_arms(posture(p["item"]["beats"], f)))
                extra_props.append({"id": f"{p['item']['id']}-aura{f}", "asset": f"aura_{'white' if fx == 'bolt' else fx}",
                                    "transform": {"x": p["x"], "y": p["y"] - 95 * s, "scale": s, "rotation": 0}, "flip": False,
                                    "z": p["item"]["z"] - 0.3, "enter_frame": f, "exit_frame": f + 60, "animation": "pop",
                                    "idle": "flicker", "beats": []})
            elif act == "punch":
                perform(p, "strike", f, to)
                if o:
                    hx = (p["x"] + o["x"]) / 2
                    extra_props.append({"id": f"{p['item']['id']}-hit{f}", "asset": "impact", "transform": {"x": hx, "y": p["y"] - 110 * s, "scale": s * 0.9, "rotation": 0},
                                        "flip": False, "z": 3000, "enter_frame": f + 2, "exit_frame": f + 16, "animation": "pop", "beats": []})
            else:
                eyes = p.get("beam_from") == "eyes"
                d = 1 if (o["x"] if o else (0 if facing_left(p, f) else 1920)) > p["x"] else -1
                hy = p["y"] - (172 if eyes else 118) * s
                tx, ty = (o["x"], o["y"] - 100 * o["s"]) if o else (p["x"] + 800 * d, hy)
                hx = p["x"] + (12 if eyes else 115) * s * d
                length = max(60.0, math.hypot(tx - hx, ty - hy))
                ang = math.degrees(math.atan2(ty - hy, tx - hx))
                add(p, f, flip=d < 0)  # flip mirrors the rig, so one arm pose aims both ways
                add(p, f - 3, ease=4, pose={"head": -4} if eyes else {"arm_right": -90, "forearm_right": 0, "head": -3})
                add(p, f, expression="rage" if eyes else "determined")
                add(p, f + 34, ease=10, pose=rest_arms(posture(p["item"]["beats"], f)))
                extra_props.append({"id": f"{p['item']['id']}-beam{f}", "asset": "bolt" if fx == "bolt" else f"beam_{fx}",
                                    "transform": {"x": hx, "y": hy, "scale": length / 400, "rotation": round(ang, 1)}, "flip": False,
                                    "z": 3000, "enter_frame": f, "exit_frame": f + 28, "animation": "wipe", "idle": "flicker", "beats": []})
                if o and not near(o, f + 8, 10):
                    add(o, f + 8, ease=4, pose=POSES["fear"], transform={"x": o["x"] + 26 * o["s"] * d})
                    add(o, f + 40, ease=12, pose=rest_arms(posture(o["item"]["beats"], f)), transform={"x": o["x"]})
                    extra_props.append({"id": f"{p['item']['id']}-hit{f}", "asset": "impact", "transform": {"x": tx, "y": ty, "scale": 0.8, "rotation": 0},
                                        "flip": False, "z": 3001, "enter_frame": f + 6, "exit_frame": f + 22, "animation": "pop", "beats": []})

    def facing_left(p, f):
        left = bool(p["item"].get("flip"))
        for b in sorted(p["item"]["beats"], key=lambda b: b["frame"]):
            if b["frame"] > f:
                break
            if b.get("flip") is not None:
                left = b["flip"]
        return left

    def x_at(p, f):  # where p is at frame f, part way through any move (linear: close enough for a pickup)
        x = p["item"]["rig"]["transform"]["x"]
        for b in sorted(p["item"]["beats"], key=lambda b: b["frame"]):
            bx = (b.get("transform") or {}).get("x")
            if bx is None or b["frame"] > f:
                continue
            e = b.get("ease") or 1
            x = bx if f >= b["frame"] + e else x + (bx - x) * (f - b["frame"]) / e
        return x

    def attach(th, p, kind, f):
        release(th, f)
        it = th["item"]
        dy, ps = carry_spot(th, p, kind)
        it["beats"].append({"frame": f + 4, "ease": 12, "transform": {"x": x_at(p, f + 4), "y": p["y"] + dy, "scale": ps}})
        it["z"] = p["item"]["z"] + (0.5 if kind == "hold" else -0.5)  # in the hands in front; across the shoulders behind the head
        add(p, f, ease=10, pose=POSES["carry" if kind == "hold" else "shoulder"], _keep=True)
        attached.append([th, p, kind, f, None])

    def release(th, f):
        for a in attached:
            if a[0] is th and a[4] is None:
                a[4] = f
                th["item"]["beats"].append({"frame": f, "ease": 10, "transform": {"scale": th["s"]}})
                add(a[1], f + 10, ease=10, pose=rest_arms(posture(a[1]["item"]["beats"], f)), _keep=True)

    def go(it, x, y, f, how, s, gone=False, minf=0, maxf=999):  # walk/run/fly an item to x (y) from frame f, facing the way it goes
        x0 = it["rig"]["transform"]["x"] if "rig" in it else it["transform"]["x"]
        for b in sorted(it["beats"], key=lambda b: b["frame"]):
            if b["frame"] <= f and "x" in (b.get("transform") or {}):
                x0 = b["transform"]["x"]
        dur = max(minf, min(maxf, walk_frames(abs(x - x0), "run" if how in ("run", "fly") else "walk")))
        if abs(x - x0) > 1:
            it["beats"].append({"frame": f, "flip": x < x0})
        it["beats"].append({"frame": f, "ease": dur, "transform": {"x": x, **({"y": y} if y is not None else {})},
                            **({"gait": how} if how in ("walk", "limp", "run", "fly", "ride", "lift") else {})})
        if gone:
            it["exit_frame"] = min(end_f, f + dur)
        return dur

    def moving(p, f):  # on the way somewhere (walk/run/fly): the feeling shows in the face, not the arms
        return any(b.get("gait") and b["frame"] - 4 <= f <= b["frame"] + (b.get("ease") or 8) for b in p["item"]["beats"])

    def free(p, g):  # standing or sitting on the ground, not walking, lying, kneeling or busy: can take a sub-beat
        bs = sorted((b for b in p["item"]["beats"] if b["frame"] <= g and b.get("transform")), key=lambda b: b["frame"])
        tilt = next((b["transform"]["rotation"] for b in reversed(bs) if "rotation" in b["transform"]), 0)
        y = next((b["transform"]["y"] for b in reversed(bs) if "y" in b["transform"]), p["item"]["rig"]["transform"]["y"])
        return (abs(tilt) <= 30 and y > p["item"]["rig"]["transform"]["y"] - 50 * p["s"] and not moving(p, g)
                and not near(p, g, 24) and posture(p["item"]["beats"], g) != "kneel")

    def feel(p, emo, k, f0, f1, keep):
        add(p, f0, expression=emo)
        feeling[p["who"]] = emo
        body, s = EMOTION_BODY.get(emo), p["s"]
        if moving(p, f0) or moving(p, f0 + 20):
            return
        if k >= 2 and body and not near(p, f0, 6):
            amt = 1.0 if k == 3 else 0.7
            add(p, f0, ease=10, pose={j: round(v * amt, 1) for j, v in body.items()})
            if not keep:
                add(p, f1 + 15, ease=14, pose=rest_arms(posture(p["item"]["beats"], f1)))
        if k == 3 and posture(p["item"]["beats"], f0) == "stand" and not any(abs(b["frame"] - f0) <= 20 and "transform" in b for b in p["item"]["beats"]):
            o = other(p, f=f0)
            d = 1 if o and o["x"] > p["x"] else -1
            if emo in ("joy", "happy", "amused"):  # a little hop
                add(p, f0 + 2, ease=5, transform={"y": p["y"] - 12 * s})
                add(p, f0 + 9, ease=6, transform={"y": p["y"]})
            elif emo in ("fear", "shocked", "surprise"):  # recoil
                add(p, f0 + 1, ease=5, transform={"x": p["x"] - 20 * s * d})
                add(p, max(f0 + 40, f1), ease=14, transform={"x": p["x"]})
            elif emo in ("angry", "rage", "menace", "determined"):  # lean in
                add(p, f0 + 2, ease=8, transform={"x": p["x"] + 16 * s * d})
                add(p, max(f0 + 40, f1 + 10), ease=14, transform={"x": p["x"]})
            elif emo in ("grief", "despair"):
                set_posture(p, f0 + 4, "kneel")

    def enter(who, li, how, back=False):
        if who in byid:
            p = byid[who]
            come_on(p["item"], p["x"], p["y"], p["s"], how, cue_frame(li), True, back)
        elif who == "crowd":
            lo, hi = waves.get(li, (0, len(crowd)))
            for j, c in enumerate(crowd[lo:hi]):  # staggered: each walks on a few frames after the last, in 2-3 s
                tr = c["rig"]["transform"]
                come_on(c, tr["x"], tr["y"], tr["scale"], how, cue_frame(li) + (11 if li in waves else 5) * j, True, back, 90 if li in waves else 999)
        elif who in things:
            t = things[who]
            rx = next((rx for rx, arts in SS.DEMANDS.items() if t["art"] in arts), re.escape(t["art"])) + r"|" + re.escape(t["id"])
            come_on(t["item"], t["x"], t["y"], t["s"], how, cue_frame(li, rf"(?:{rx})"), False, back)

    returns = [e for e in entr if any(x[0] == e[0] and x[1] < e[1] for x in exits)]  # leave, then return: staged in line order
    for who, li, how in entr:
        if (who, li, how) not in returns:
            enter(who, li, how)
    talk, cues = [], []
    for li, ln in enumerate(lines):
        for who, el, how in returns:
            if el == li:
                enter(who, li, how, True)
        ws = said[ln["w0"]:ln["w1"] + 1]
        if not ws:
            continue
        f0, f1 = F(ws[0]["start"]), F(ws[-1]["end"])
        nxt = lines[li + 1] if li + 1 < len(lines) else {}
        for k, (who, m) in enumerate((ln.get("move") or {}).items()):  # props (and people) moved by the line
            ent = things.get(who) or byid.get(who)
            if ent is None:
                continue
            if m == "hop":
                ent["item"]["beats"] += [{"frame": f0 + 2 * k, "ease": 6, "transform": {"y": ent["y"] - 40 * ent["s"]}},
                                         {"frame": f0 + 2 * k + 7, "ease": 6, "transform": {"y": ent["y"]}}]
            else:
                how, x = m.split(":")
                lift = how == "lift"  # carried in someone's arms: raised and tipped back, at the carrier's walking pace
                go(ent["item"], float(x), ent["y"] - (200 if how == "fly" else max(70 * ent["s"], 105) if lift else 0), f0 + 2 * k, how, ent["s"])
                for rp, an, back, dx in riding:  # a rider goes where the animal goes (facing its way, or the other way)
                    if an is ent:
                        go(rp["item"], float(x) + dx, None, f0 + 2 * k, "ride", rp["s"])
                        rp["x"] = float(x) + dx
                        fl = [b for b in rp["item"]["beats"] if b.get("flip") is not None and b["frame"] == f0 + 2 * k]
                        for b in fl:
                            b["flip"] = b["flip"] != back
                if lift or ent.pop("_lifted", None):
                    ent["item"]["beats"][-1]["transform"]["rotation"] = -20 if lift else 0
                    ent["_lifted"] = lift or None
                ent["x"] = float(x)
        fa = f0  # narrated actions land on their verbs, in order (a speaker acts as they start to speak)
        for k, (who, act) in enumerate(ln["action"].items()):
            fa = max(fa + 8 * bool(k), (on_verb(ws, act) if ln["by"] == "narrator" else None) or f0 + 3 * k)
            fa = min(fa, max(f0, F(ws[-1]["end"]) - 10))
            if who in byid:
                aim = ln.get("to") or next((a for a in ln["actors"] if a != who and a in byid), None)  # else the line's other actor
                perform(byid[who], act, fa, aim)
            elif who == "crowd" and act == "dance":
                for j, c in enumerate(crowd):
                    for k in range(8):
                        g = fa + j * 4 + k * 10
                        if start_f <= g <= end_f:
                            c["beats"].append({"frame": g, "ease": 9, "pose": POSES["raise" if (k + j) % 2 else "open"],
                                               "transform": {"rotation": 6 if (k + j) % 2 else -6}})
                    c["beats"].append({"frame": min(end_f, f0 + j * 4 + 84), "ease": 10, "pose": POSES["rest"], "transform": {"rotation": 0}})
            elif who == "crowd" and (act in CROWD_POSES or act == "strike"):
                for j, c in enumerate(crowd):  # strike = a punching drill, alternating fists
                    poses = [STRIKE_R if k % 2 else STRIKE_L for k in range(4)] if act == "strike" else [CROWD_POSES[act]]
                    bs = [{"frame": fa + j % 5 + 12 * k, "ease": 4 if act == "strike" else 8, "pose": pz} for k, pz in enumerate(poses)]
                    c["beats"] += [b for b in (*bs, {"frame": fa + 36 + 12 * len(poses) + j % 5, "pose": POSES["rest"]}) if start_f <= b["frame"] <= end_f]
        for i, (who, emo) in enumerate(ln["emotion"].items()):
            if who in byid:  # each actor a few frames apart: two figures never move as one
                feel(byid[who], emo, ln["intensity"], f0 + 3 * i, f1 + 5 * i, keep=(nxt.get("emotion") or {}).get(who) == emo)
            elif who == "crowd":  # the crowd's faces follow the line's feeling; strong ones move the body too
                for j, c in enumerate(crowd):
                    bs = [{"frame": f0 + j % 5, "expression": emo}]
                    if emo in ("joy", "fear", "awe", "shocked", "surprise", "angry"):
                        bs += [{"frame": f0 + j % 5, "pose": POSES["raise" if emo in ("joy", "awe") else "fear"]},
                               {"frame": f0 + 40 + j % 5, "pose": POSES["rest"]}]
                    c["beats"] += [b for b in bs if start_f <= b["frame"] <= end_f]
        speaker = byid.get(ln["by"])
        if speaker is not None:  # lips on the spoken words, hands talking in the line's feeling, listeners turn
            for k, w in enumerate(ws):
                a, b = F(w["start"]), F(w["end"])
                letters = norm(w["word"]) or "a"
                n = max(1, round((b - a) / 3))
                for m in range(n):
                    add(speaker, a + m * 3, mouth=MOUTH.get(letters[min(len(letters) - 1, m * len(letters) // n)], "B"))
                after = F(ws[k + 1]["start"]) if k + 1 < len(ws) else b + 99
                if after - b > 4:
                    add(speaker, b, mouth="X")
            body = EMOTION_BODY.get(feeling.get(speaker["who"])) or POSES["explain"]
            for k, g in enumerate(stresses(ws, f0 - 6, f1 - 10, 30)):  # hands beat on the stressed words
                if not near(speaker, g, 10):
                    add(speaker, g, ease=10, pose=body if k % 2 == 0 else POSES["open"])
            add(speaker, f1 + 6, ease=10, pose=rest_arms(posture(speaker["item"]["beats"], f1)))
            if ln.get("to") in byid:  # face the one spoken to
                o = byid[ln["to"]]
                add(speaker, f0 - 6, look=(o["x"] > speaker["x"]) - (o["x"] < speaker["x"]))  # eyes lead the head
                if not near(speaker, f0 - 4, 4):
                    add(speaker, f0 - 4, ease=8, pose={"head": -5 if o["x"] > speaker["x"] else 5})
            for n_, q in enumerate(p for p in people if p is not speaker):
                toward = -6 if speaker["x"] > q["x"] else 6
                add(q, f0 + 1 + 2 * n_, look=(speaker["x"] > q["x"]) - (speaker["x"] < q["x"]))  # listeners' eyes go to the speaker
                if not near(q, f0 + 4 + 3 * n_, 12):
                    add(q, f0 + 4 + 3 * n_, ease=14, pose={"head": toward})
                if q["who"] == ln.get("to") and not near(q, f1 + 6, 12):  # heard: a small nod
                    for k, d in enumerate((5, -1, 4, 0)):
                        add(q, f1 + 6 + k * 6, ease=5, pose={"head": d})
            talk.append((speaker["item"], f0, f1))
        if f1 - f0 > 100:  # sub-beats: a long line's actors keep acting through it, not only on its first word
            for i, w in enumerate(a for a in ln["actors"] if a in byid and byid[a] is not speaker):
                p, done = byid[w], False
                body = EMOTION_BODY.get(feeling.get(w)) or POSES["explain"]
                for n, g in enumerate(stresses(ws, f0 + 40 + 9 * i, f1 - 25, 50)):  # on the stressed words
                    if not free(p, g):
                        continue
                    o = other(p, f=g)
                    look = (-6 if o["x"] > p["x"] else 6) if o and n % 2 else 3
                    add(p, g, ease=14, pose={**({j: round(v * 0.6, 1) for j, v in body.items()} if n % 2 == 0 else POSES["open"]), "head": look})
                    done = True
                if done:
                    add(p, f1 + 12 + 4 * i, ease=14, pose=rest_arms(posture(p["item"]["beats"], f1)))
        for k, (who, xl, how) in enumerate(exits):
            if xl != li:
                continue
            if who in byid:
                p = byid[who]
                go_off(p["item"], p["x"], p["y"], p["s"], how, (on_verb(ws, how) or f0 + 4) + 3 * k, True)
            elif who == "crowd":
                for j, c in enumerate(crowd):
                    go_off(c, c["rig"]["transform"]["x"], c["rig"]["transform"]["y"], 1, how, f0 + 4 + 5 * j, True)
            elif who in things:
                t = things[who]
                release(t, f0)
                go_off(t["item"], t["x"], t["y"], t["s"], how, f0 + 4 + 3 * k, False)
        subject = speaker or next((byid[w] for w in list(ln["action"]) + ln["actors"] + list(ln["emotion"]) if w in byid), None)
        emo = feeling.get(subject["who"]) if subject else None
        cues.append((f0, f1, subject["item"] if subject else None, emo, ln["intensity"], speaker["item"] if speaker else None,
                     "crowd" in ln["actors"] or "crowd" in ln["action"], [byid[w]["item"] for w in ln["action"] if w in byid]))

    for k, p in enumerate(people):  # small life between bigger moves: head tilts, weight shifts, every third a body sub-beat
        for n, g in enumerate(range(start_f + 20 + 11 * k, end_f - 20, 80)):
            if n % 3 == 2 and free(p, g) and free(p, g + 50):
                emo = next((b["expression"] for b in sorted(p["item"]["beats"], key=lambda b: -b["frame"]) if b["frame"] <= g and b.get("expression")),
                           p["item"]["rig"].get("expression"))  # the feeling at that moment, not the scene's last
                body = EMOTION_BODY.get(emo) or EMOTION_BODY["calm"]
                add(p, g, ease=20, pose={**{j: round(v * 0.5, 1) for j, v in body.items()}, "head": 4 if n % 2 else -4})
                add(p, g + 50, ease=20, pose=rest_arms(posture(p["item"]["beats"], g)))
            elif not near(p, g, 26):
                add(p, g, ease=20, pose={"head": 3 if n % 2 else -3, "torso": 1.2 if n % 2 else -1.2})
    for k, c in enumerate(crowd):
        for n, g in enumerate(range(start_f + (k * 17) % 90, end_f - 10, 90)):
            c["beats"].append({"frame": g, "ease": 20, "pose": {"head": 4 if (n + k) % 2 else -4}})
    for p in people:  # a walk owns the x: drop stale "settle back" x beats queued by earlier lines that land inside it
        walks = [(b["frame"], b["frame"] + (b.get("ease") or 8) + 20) for b in p["item"]["beats"] if b.get("gait") and "x" in (b.get("transform") or {})]
        for b in p["item"]["beats"]:
            tr = b.get("transform") or {}
            if "x" in tr and not b.get("gait") and any(g0 <= b["frame"] <= g1 for g0, g1 in walks):
                b["transform"] = {k: v for k, v in tr.items() if k != "x"}
                if not b["transform"]:
                    del b["transform"]
    for th, p, kind, fa, fb in attached:  # a carried thing goes where its holder goes; the holder's hands stay on it
        fb = end_f if fb is None else fb
        x, y = p["item"]["rig"]["transform"]["x"], p["item"]["rig"]["transform"]["y"]
        for b in sorted(p["item"]["beats"], key=lambda b: b["frame"]):
            tr = b.get("transform") or {}
            x, y = tr.get("x", x), tr.get("y", y)
            if fa + 4 < b["frame"] < fb and ("x" in tr or "y" in tr):
                th["item"]["beats"].append({"frame": b["frame"], "ease": b.get("ease", 8), "transform": {"x": x, "y": y + carry_spot(th, p, kind)[0]}})
            elif b["frame"] <= fa + 4 < b["frame"] + (b.get("ease") or 0) - 16 and "x" in tr:  # picked up mid-walk: keep walking with them
                th["item"]["beats"].append({"frame": fa + 16, "ease": b["frame"] + b["ease"] - fa - 16, "transform": {"x": x}})
            if fa < b["frame"] < fb and b.get("pose") and not b.get("_keep"):
                b["pose"] = {j: v for j, v in b["pose"].items() if j not in ARMS}
    for p in people:
        for b in p["item"]["beats"]:
            b.pop("_keep", None)
            b.pop("_act", None)
            if b.get("pose") == {}:
                del b["pose"]
        p["item"]["beats"] = [b for b in p["item"]["beats"] if set(b) - {"frame", "ease"}]
    for it in [p["item"] for p in people] + crowd + [t["item"] for t in (things or {}).values()] + list(extra_props or []):
        it["beats"] = [b for b in it.get("beats", []) if start_f <= b["frame"] <= end_f]  # timed moves never spill out of the scene
    return talk, cues


def build_cast(beat: dict, chars: dict, t0: float, t1: float, start_f: int, end_f: int, said: list[dict], sid: str,
               stay: set | None = None):
    """Scene cast and props -> manifest characters and props, acted. Returns (characters, props, focus xs, talk, cues)."""
    characters, props, focus, people, crowd = [], [], [], [], []
    for j, c in enumerate(beat["cast"]):
        x, y = c["x"], c["y"] if c.get("y") is not None else GF
        if c["who"] == "crowd":
            n, cs, cy = c.get("n") or 12, c.get("s") or FR["CS"], c["y"] if c.get("y") is not None else GF + FR["CY"]
            prefix = {"victorian": "crowd_v", "prague": "crowd_p"}.get(beat.get("era"), "crowd_")  # period dress
            for i in range(n):
                h = (i * 7919 + len(sid) * 31) % 97 / 97  # deterministic jitter
                fx = x + (i - (n - 1) / 2) * 62 * cs + (h - 0.5) * 20
                characters.append({"id": f"{sid}-crowd{j}-{i}", "asset": f"{prefix}{1 + (i + j) % 6}", "z": cy + h * 14 - 30,
                                   "rig": {"transform": {"x": fx, "y": cy + h * 14, "scale": cs * (0.85 + 0.25 * h)}},
                                   "animation": "none", "beats": []})
                crowd.append(characters[-1])
            focus.append(x)
            continue
        ch = chars[c["who"]]
        kind = c.get("art") or ch.art  # a costume for this scene (rags), else their own art
        s = (c.get("s") or FR["S0"]) * SIZES.get(kind, 1.0)
        z = y + j * 0.01 + (2000 if y < GF - 60 else 0)  # perched up high: in front of the props
        beats, extra = act_beats(c, True, t0, t1, x, y, s)
        item = {"id": f"{sid}-{c['who']}", "asset": kind, "flip": bool(c.get("flip")), "z": z,
                "rig": {"transform": {"x": x, "y": y, "scale": extra.get("scale0", s)}, "expression": ch.default_emotion},
                "beats": [b for b in beats if start_f <= b["frame"] <= end_f], "animation": "none"}
        if kind in FLYERS or z >= 2000:
            item["shadow"] = False
        if "enter_frame" in extra:
            item.update(enter_frame=min(max(extra["enter_frame"], start_f), end_f), animation="fade")
        if "exit_frame" in extra:
            item["exit_frame"] = min(max(extra["exit_frame"], start_f), end_f)
        item["mark"] = [x, y, s]  # where they stand in the scene (the camera frames marks, not entrance edges)
        people.append({"item": item, "who": c["who"], "kind": kind, "x": x, "y": y, "s": s,
                       "beam_from": getattr(ch, "beam_from", "hands")})
        characters.append(item)
        focus += [x] + [b["transform"]["x"] for b in beats if "x" in b.get("transform", {})]
    things = {}
    for j, p in enumerate(beat["props"]):
        x, y, s = p["x"], p["y"] if p.get("y") is not None else GF, p.get("s") or 1.2
        beats, extra = act_beats(p, False, t0, t1, x, y, s)
        idle = "flicker" if p["art"] in FLICKER else "sway" if p["art"] in SWAYERS else "graze" if p["art"] in GRAZERS else None
        item = {"id": f"{sid}-p{j}-{p['art']}", "asset": p["art"], "flip": bool(p.get("flip")), "z": y + j * 0.01 - 1,
                "transform": {"x": x, "y": y, "scale": extra.get("scale0", s)}, "beats": [b for b in beats if start_f <= b["frame"] <= end_f],
                "animation": "none", "idle": extra.get("idle", idle), "mark": [x, y, s]}
        things[p.get("id") or p["art"]] = {"item": item, "id": p.get("id") or p["art"], "art": p["art"], "x": x, "y": y, "s": s}
        if "enter_frame" in extra:
            item.update(enter_frame=min(max(extra["enter_frame"], start_f), end_f), animation="pop")
        if "exit_frame" in extra:
            item["exit_frame"] = min(max(extra["exit_frame"], start_f), end_f)
        props.append(item)
        if p["art"] not in SKY_OBJECTS:
            focus.append(x)
    fxs = {cid: getattr(ch, "fx", None) for cid, ch in chars.items()}
    extra_props: list = []
    talk, cues = perform_lines(people, crowd, said, beat["lines"], start_f, end_f, things, extra_props, fxs, stay)
    for t in things.values():
        t["item"]["beats"].sort(key=lambda b: b["frame"])
        t["item"]["beats"] = [b for b in t["item"]["beats"] if start_f <= b["frame"] <= end_f]
    props += [e for e in extra_props if e["enter_frame"] < end_f]
    for c in characters:
        c["beats"].sort(key=lambda b: b["frame"])
        if not c["asset"].startswith("crowd"):
            amp, tempo = PROFILE.get(c["asset"], (1.0, 1.0))
            amp *= 0.92 + 0.16 * (sum(map(ord, c["id"])) % 101) / 100
            for b in c["beats"]:
                if b.get("pose") and not b.get("gait"):
                    b["pose"] = {j: round(v * amp, 1) if j in GESTURE_JOINTS else v for j, v in b["pose"].items()}
                    b.setdefault("ease", max(4, round(8 * tempo)))
    focus += [b["transform"]["x"] for p in people for b in p["item"]["beats"] if "x" in b.get("transform", {})]
    return characters, props, focus, talk, cues


def prop_box(asset: str) -> tuple[float, float]:
    """(width, height) of a prop's art, from its SVG viewBox."""
    if asset not in _VB:
        m = re.search(r'viewBox="[-\d.]+ [-\d.]+ ([\d.]+) ([\d.]+)"', (ASSETS / f"props/{asset}.svg").read_text())
        _VB[asset] = (float(m.group(1)), float(m.group(2))) if m else (120.0, 120.0)
    return _VB[asset]


def segments(said: list[dict], lines: list[dict], sf: int, ef: int, theme: str, pace: dict = PACE) -> list[tuple[int, int, int, int]]:
    """Cut points inside one scene: at its lines, and in a long line at the comma nearest the middle. Returns (first
    word, last word, start frame, end frame) per shot; shots shorter than the theme's minimum join their neighbour."""
    lo, hi = pace.get(theme, pace["gospel"])
    if not said:
        return [(0, -1, sf, ef)]
    groups = [list(range(ln["w0"], ln["w1"] + 1)) for ln in lines if ln["w1"] < len(said)]
    who = {k: (ln["by"], (ln["actors"] or [None])[0]) for ln in lines for k in range(ln["w0"], ln["w1"] + 1)}
    same = lambda a, b: who.get(a[-1]) == who.get(b[0])  # a short line by someone else gets its own shot
    def cut(g):  # a long line splits at the comma (else the "and"/"but"...) nearest its middle, until it fits
        dur = said[g[-1]]["end"] - said[g[0]]["start"]
        if dur <= hi or len(g) < 6:
            return [g]
        inner = g[2:-2]
        at = [k for k in inner if said[k]["word"].endswith((",", ";", ":"))] or [k - 1 for k in inner if norm(said[k]["word"]) in JOIN]
        t0, t1 = said[g[0]]["start"], said[g[-1]]["end"]
        at = [k for k in at if said[k]["end"] - t0 >= lo and t1 - said[k + 1]["start"] >= lo]  # both halves a real shot
        if not at:  # no comma or joining word: cut between any two words, preferring a breath near the middle
            at = [k for k in inner if said[k]["end"] - t0 >= lo and t1 - said[k + 1]["start"] >= lo]
            if not at:
                return [g]
            mid = t0 + dur / 2
            return (lambda c: cut([k for k in g if k <= c]) + cut([k for k in g if k > c]))(
                min(at, key=lambda k: abs(said[k]["end"] - mid) - 4 * (said[k + 1]["start"] - said[k]["end"])))
        c = min(at, key=lambda k: abs(said[k]["end"] - (t0 + dur / 2)))
        return cut([k for k in g if k <= c]) + cut([k for k in g if k > c])

    span = lambda g: said[g[-1]]["end"] - said[g[0]]["start"]
    out = []  # gather pieces into shots of at least `lo` seconds, closing a shot before it runs past `hi`
    for g in (h for g in groups for h in cut(g)):
        if out and same(out[-1], g) and (span(out[-1]) < lo or (span(g) < 0.8 and span(out[-1]) + span(g) <= hi)):
            out[-1] = out[-1] + g
        else:
            out.append(g)
    if len(out) > 1 and span(out[-1]) < 0.6 * lo and same(out[-2], out[-1]):  # only a real scrap joins the shot before
        out[-2:] = [out[-2] + out[-1]]
    forced = []  # force a cut: a shot (it lasts until the next one starts) over `hi` splits into equal-time parts at word starts
    for i, g in enumerate(out):
        t0 = said[g[0]]["start"]
        dur = (said[out[i + 1][0]]["start"] if i + 1 < len(out) else said[g[-1]]["end"]) - t0
        n, cuts = math.ceil(dur / hi - 1e-6), []
        for j in range(1, min(n, len(g))):
            k = min((k for k in g[1:] if not cuts or k > cuts[-1]), key=lambda k: abs(said[k]["start"] - (t0 + j * dur / n)), default=None)
            if k is not None:
                cuts.append(k)
        bounds = [g[0]] + cuts + [g[-1] + 1]
        forced += [g[a - g[0]:b - g[0]] for a, b in zip(bounds, bounds[1:])]
    out = forced
    starts = [sf] + [max(sf, F(said[g[0]]["start"]) - 3) for g in out[1:]]  # cut a beat before the words
    return [(g[0], g[-1], s0, s1) for g, s0, s1 in zip(out, starts, starts[1:] + [ef])]


ZMIN, ZMAX = 1.0, 1.9  # camera zoom range for framing people (close-ups go further)


def fit(group: list[tuple], fill: float, xs_extra=()) -> tuple[float, float, float]:
    """zoom and centre so the group [(x, feet y, scale)] fills `fill` of the frame height and fits its width, feet ~78% down."""
    W, H = FR["W"], FR["H"]
    xs = [g[0] for g in group] + list(xs_extra)
    smax = max([g[2] for g in group] or [1.5])
    width = max(xs) - min(xs) + 220 * smax if xs else 2400
    feet = max([g[1] for g in group] or [GF])
    top = min([g[1] - 205 * g[2] for g in group] or [feet - 205 * smax])  # the highest head (someone flying, on a rock)
    z = max(ZMIN, min(ZMAX, W * 0.85 / width, fill * H / (200 * smax), 0.88 * H / max(1.0, feet - top)))
    cy = feet - 0.28 * H / z
    if cy - H / (2 * z) > top - 25:  # that head would leave the frame: lower the framing to keep it in
        cy = top - 25 + H / (2 * z)
    return z, (max(xs) + min(xs)) / 2 if xs else 960, cy


def cam(z: float, cx: float, cy: float) -> dict:  # keep the 2400x1080 backdrop covering the frame
    W, H = FR["W"], FR["H"]
    mx, my = max(0.0, 1200 - W / (2 * z) - 0.5), max(0.0, 540 - H / (2 * z) - 0.5)
    return {"x": round(max(-mx, min(mx, cx - 960)), 1), "y": round(max(-my, min(my, cy - 540)), 1),
            "zoom": round(z, 3), "easing": "easeInOutCubic"}


EXPO_RX = re.compile(r"\b(?:that is (?:because|why)|that's (?:because|why)|which means|in other words|what if|why (?:would|did|do|does|is|was|were)|"
                     r"how (?:could|can|did|would)|the (?:reason|point|lesson|truth|secret)|because|meaning)\b", re.I)


def treatments(lines: list[dict]) -> list[str]:
    """How each script line is shown: dialogue (a character speaks: mouth + close-up), action (animated), exposition
    (reasoning: a text callout), text (a question, or narration nobody on screen acts: a callout, questions emphasised),
    description (people named without acting: they are revealed, entering on their line)."""
    out = []
    for ln in lines:
        text = ln["say"].strip().strip('"')
        acts = ln.get("action") or ln.get("enter") or ln.get("exit") or ln.get("move")
        if ln["by"] != "narrator":
            out.append("dialogue")
        elif acts:
            out.append("action")
        elif text.endswith("?"):
            out.append("text")
        elif EXPO_RX.search(text):
            out.append("exposition")
        else:
            out.append("description" if ln["actors"] else "text")
    return out


def callout_text(say: str, most: int = 90) -> str:
    """The sentence, cut at a clause boundary if it is long: a callout is read in a glance."""
    say = say.strip().strip('"')
    if len(say) <= most:
        return say
    cut = max(say.rfind(c, 0, most) for c in ",;:")
    return (say[:cut] if cut > 30 else say[:say.rfind(" ", 0, most)]).rstrip(" ,;:") + "..."


def callouts(lines: list[dict], kinds: list[str], said: list[dict], sid: str, sf: int, ef: int, busy: list[dict]) -> dict[int, dict]:
    """line index -> text overlay for the lines shown as text (questions pop, exposition fades). Skipped when the line
    is too short to read or an overlay / graphic / quote already holds the screen then."""
    out, taken = {}, [(t["enter_frame"], t["exit_frame"]) for t in busy if t["style"] in ("graphic", "quote", "cc", "caption", "title", "subtitle")]
    for k, (ln, kind) in enumerate(zip(lines, kinds)):
        ws = said[ln["w0"]:ln["w1"] + 1]
        if kind not in ("text", "exposition") or not ws:
            continue
        a, b = max(sf, F(ws[0]["start"]) - 2), min(ef, F(ws[-1]["end"] + 0.6))
        if b - a < FPS or any(a < y and x < b for x, y in taken):
            continue
        q = ln["say"].strip().strip('"').endswith("?")
        out[k] = {"id": f"{sid}-t{k}", "text": callout_text(ln["say"]), "x": FR["W"] / 2, "y": FR["title_y"] + 60 if q else FR["H"] - 150,
                  "enter_frame": a, "exit_frame": b, "style": "caption" if q else "cc", "animation": "pop" if q else "fade"}
        taken.append((a, b))
    return out


def plan_coverage(chars: list, props: list, focus: list[float], said: list[dict], lines: list[dict], talk: list, cues: list,
                  new_place: bool, prev: dict | None, i: int, sf: int, ef: int, theme: str,
                  kinds: list[str] | None = None) -> tuple[list[dict], list[dict]]:
    """Cover one scene like a film editor: cut it into shots at its lines, and frame each on what that line does.

    establishing  first shot in a new place: wide on everything, a slow pull-back reveal
    tracking      someone walks: follow them for the length of the walk
    close         a spoken line: the speaker, head and shoulders (a long speech cuts to the listener and back)
    reaction      the listener, while a long speech runs on
    insert        the words name a prop in the shot: cut in on it
    push          a strong feeling (intensity 2-3): move in from medium to close on who feels it
    medium        a line acted by someone: on them (and who they face), knees up
    full          otherwise: the people framed full-figure, held still
    pan/drift-in  no one in the shot: travel across or ease into the scenery
    Two shots in a row never have the same size on the same subject (no jump cuts).
    Every shot also gets the `visual_treatment` of the line it covers (see `treatments`) and that line's index."""
    kinds = kinds or treatments(lines)
    W, H = FR["W"], FR["H"]
    base, mv = ZMIN, MOVE.get(theme, 1.0)
    people = [c for c in chars if not c["asset"].startswith("crowd")]
    now = [sf]  # the frame the current shot frames people at

    def at(c, f=None) -> tuple:  # where c stands at frame f (default: the shot's middle): its mark, then any walk/move so far
        x, y, s = c["mark"] if c.get("mark") else (c["rig"]["transform"]["x"], c["rig"]["transform"]["y"], c["rig"]["transform"]["scale"])
        f = now[0] if f is None else f
        for b in sorted(c.get("beats", []), key=lambda b: b["frame"]):
            if b["frame"] > f:
                break
            tr = b.get("transform") or {}
            x, y = tr.get("x", x), tr.get("y", y)  # height too: flying, standing in a boat, seated
        return x, y, s
    on = lambda c, a, b: (c.get("enter_frame") or sf) < b - 8 and (c.get("exit_frame") is None or c["exit_frame"] > a + 8)

    def close(c) -> tuple[float, float, float]:  # head and shoulders: the top ~70% of the figure fills the frame
        x, y, s = at(c)
        z = max(base, min(1.45 * H / (200 * s), W / (150 * s), 4.2))
        return z, x, y - 195 * s + 0.42 * H / z

    leads = [at(c) for c in people]
    main = next((c for c in people), None)
    movers = people + [p for p in props if p["asset"] not in SKY_OBJECTS]  # a walking sheep is followed like a walking man
    walks = sorted(((b["frame"], b["frame"] + (b.get("ease") or 8), c, b["transform"]["x"]) for c in movers
                    for b in c.get("beats", []) if b.get("gait") and "x" in (b.get("transform") or {})), key=lambda w: w[0])
    busy = lambda p, a, b: any(a <= q["frame"] < b and "transform" in q for q in p.get("beats", []))
    shots, notes, last = [], [], (prev["shot"], prev["subject"]) if prev else (None, None)
    pace = PACE if people else {k: (max(lo, 3.0), max(hi, 6.0)) for k, (lo, hi) in PACE.items()}  # empty set: longer moves
    segs = segments(said, lines, sf, ef, theme, pace)
    if people and new_place and (not prev or prev["shot"] != "establishing") and segs[0][3] - segs[0][2] > (EST_MAX + 2) * FPS:
        w0, w1, a, b = segs[0]  # hold the wide shot ~3 s, then cut in to the people for the rest of the line
        k = next((k for k in range(w0 + 1, w1 + 1) if F(said[k]["start"]) >= a + EST_MAX * FPS), None)
        if k is not None:
            segs = [(w0, k - 1, a, F(said[k]["start"]) - 3), (k, w1, F(said[k]["start"]) - 3, b)] + list(segs[1:])
    every, all_leads = people, leads
    for n, (w0, w1, s0, s1) in enumerate(segs):
        people = [c for c in every if on(c, s0, s1)]  # only who is on screen during this shot
        now[0] = (s0 + s1) // 2
        leads = [at(c) for c in people]
        main = people[0] if people else None
        wl = [norm(w["word"]) for w in said[w0:w1 + 1]] if w1 >= w0 else []
        cue = next((c for c in cues if c[0] < s1 - 6 and c[1] > s0 + 6), None) or next((c for c in reversed(cues) if c[0] <= s1), None)
        subject = (cue[2] if cue and cue[2] is not None and cue[2] in people else None) or main
        speaker = next((it for it, g0, g1 in talk if g0 < s1 - 6 and g1 > s0 + 6), None)
        doers = [c for c in (cue[7] if cue else []) if c in people]  # who acts on this line: all of them stay in shot
        strong = len(doers) < 2 and cue and cue[2] is not None and cue[3] in STRONG and cue[4] >= 2 and s1 - cue[0] > 20
        acting = next((c for c in people for b in c["beats"] if s0 <= b["frame"] < s1 and
                       (b.get("pose") and len(b["pose"]) > 2 or b.get("expression") not in (None, "neutral"))), None)
        thing = next((p for p in sorted(props, key=lambda p: not busy(p, s0, s1)) if p["asset"] in PROP_WORDS and p["asset"] not in SKY_OBJECTS and on(p, s0, s1)
                      and any(re.fullmatch(PROP_WORDS[p["asset"]], x) for x in wl)), None)
        if thing is not None and doers and all(abs(at(c)[0] - (thing.get("mark") or [thing["transform"]["x"]])[0]) > 700 for c in doers):
            thing = None  # the action is the story: do not cut away to a thing across the set
        if thing is None:  # a small thing that appears on this line is shown appearing
            thing = next((p for p in props if p["asset"] not in SKY_OBJECTS and s0 - 4 <= (p.get("enter_frame") or -99) < s1 - 20
                          and prop_box(p["asset"])[1] * p["transform"]["scale"] < 140), None)
        mob = [at(c) for c in chars if c["asset"].startswith("crowd") and on(c, s0, s1)] if cue and cue[6] and cue[2] is None else []
        walking = max((w for w in walks if min(w[1], s1) - max(w[0], s0) >= 12 and on(w[2], s0, s1)),
                      key=lambda w: min(w[1], s1) - max(w[0], s0), default=None)  # overlapping moves: follow the longest
        frames = None
        kind, why, subj = "full", "the people in the scene, held still", subject
        if n == 0 and new_place and (not prev or prev["shot"] != "establishing"):
            kind, why = "establishing", "new place: show where we are"
        elif walking:
            kind, why, subj = "tracking", f"{walking[2]['asset']} walks: follow the move", walking[2]
        elif speaker is not None and any(c is speaker for c in people):
            spk = speaker
            listener = min((c for c in people if c is not spk), key=lambda c: abs(at(c)[0] - at(spk)[0]), default=None)
            line = next((ln for ln in lines if ln["w0"] <= w0 <= ln["w1"]), None)
            mid_speech = line is not None and w0 > line["w0"] and not any(k.split("-", 1)[-1] == line["by"] for k in (line.get("action") or {}))
            if last == ("close", spk["asset"]) and listener is not None and mid_speech:  # cut away only inside one long speech
                kind, why, subj = "reaction", f"{listener['asset']} listens to {spk['asset']}", listener
            else:
                kind, why, subj = "close", f"{spk['asset']} speaks: on the speaker", spk
        elif thing is not None and (s1 - s0) >= 1.4 * FPS and last[0] != "insert":
            kind, why, subj = "insert", f"the words name the {thing['asset']}: cut in on it", thing
        elif strong and subject is not None and last[0] != "push" and not any(w[2] is subject and w[1] > s0 for w in walks):  # no push on a walker
            kind, why = "push", f"{subject['asset']} feels {cue[3]}: move in on the line"
            a = max(s0, cue[0] - 6)
            frames = [a, min(s1, max(a + 45, cue[0] + 75))]
        elif mob:  # the crowd acts and no one named leads the line: show the crowd doing it
            kind, why, subj = "full", "the crowd acts: frame them with the people", None
        elif (acting or cue and cue[2] is not None) and subject is not None:
            subj = subject if cue and cue[2] is not None else acting
            kind, why = "medium", f"{subj['asset']} acts: on the action"
        if subj is not None and kind in ("medium", "close", "full") and last == (kind, subj["asset"]):
            kind, why = ("full" if kind != "full" else "medium"), why + " (size changed: no jump cut)"
        if kind == "full" and len(people) == 1 and last[0] == "full" and subj is not None:
            kind = "medium"

        if kind == "establishing":
            z, cx, cy = fit(leads, 0.3, focus)
            c0, c1, frames = cam(z * (1 + 0.12 * mv), cx, cy), cam(z, cx, cy), [s0, min(s1, s0 + 120)]
        elif kind == "tracking":
            f0, f1, mover, x1 = walking
            group = people + ([] if mover in people else [mover])
            start = [at(c, max(s0, f0) - 1) for c in group]
            moved = [(x1, at(c, min(s1, f1))[1], p[2]) if c is mover else p for c, p in zip(group, start)]
            z, cx, cy = fit(start + moved, 0.5)
            c0, c1, frames = cam(z, *fit(start, 0.5)[1:]), cam(z, *fit(moved, 0.5)[1:]), [max(s0, f0), min(s1, f1)]
        elif kind in ("close", "reaction"):  # held still: the face does the work
            z, cx, cy = close(subj)
            if kind == "reaction":
                z *= 0.85
            c0 = c1 = cam(z, cx, cy)
        elif kind == "insert":
            x, y, s = subj.get("mark") or (subj["transform"]["x"], subj["transform"]["y"], subj["transform"]["scale"])
            pw, ph = prop_box(subj["asset"])
            twins = [(p.get("mark") or [p["transform"]["x"]])[:1] for p in props if p["asset"] == subj["asset"] and on(p, s0, s1)]  # "twelve baskets": frame them all
            if len(twins) > 1:
                x, pw = (min(t[0] for t in twins) + max(t[0] for t in twins)) / 2, (max(t[0] for t in twins) - min(t[0] for t in twins)) / s + pw
            near_by = subject if subject is not None and subject in people else None
            if near_by is not None:  # the person the line is about stays in the shot with the thing
                z, cx, cy = fit([at(near_by), (x, y, s * max(1.0, ph / 200))], 0.62)
                c0 = c1 = cam(z, cx, cy)
            else:  # the thing alone: a slow look closer
                z = max(base, min(H * 0.5 / (ph * s), W * 0.5 / (pw * s), 4.0))
                c0, c1 = cam(z, x, y - ph * s * 0.45), cam(z * (1 + 0.08 * mv), x, y - ph * s * 0.45)
        elif kind == "push":
            z0, cx0, cy0 = fit([at(subject)], 0.62)
            z1, cx1, cy1 = close(subject)
            z1, x0 = max(z1, z0 * 1.15), at(subject)[0]  # a calmer genre stops part way in (mv of the way, in log zoom)
            c0, c1 = cam(z0, x0, cy0), cam(z0 * (z1 / z0) ** mv, x0 + (cx1 - x0) * mv, cy0 + (cy1 - cy0) * mv)
        elif kind == "medium":
            sx, sy, ss = at(subj)
            partner = min((at(c) for c in people if c is not subj), key=lambda p: abs(p[0] - sx), default=None)
            group = [at(c) for c in doers] if len(doers) > 1 else [(sx, sy, ss)] + ([partner] if partner and abs(partner[0] - sx) < 500 else [])
            z, cx, cy = fit(group, 0.7)
            c0 = c1 = cam(z, cx, cy)  # locked off: the acting moves, the camera does not
        elif leads or mob:  # explainer framing: people fill the frame (waist-up when they stand close)
            z, cx, cy = fit(leads + mob, 0.66)
            c0 = c1 = cam(z, cx, cy)
        else:  # scenery or objects only: a slow pan across them (alternating direction), else ease in
            z, cx, cy = fit([], 0.3, focus or [960])
            z = max(z, base * 1.15)
            kind, why = "pan", "no one in shot: travel across the scenery"
            span = (1 if (i + n) % 2 else -1) * 0.06 * mv * W / z
            c0, c1 = cam(z, cx - span, cy), cam(z, cx + span, cy)
            if c0 == c1:
                kind, why, c1 = "drift-in", "no one in shot, no room to pan: ease in on the scenery", cam(z * (1 + 0.12 * mv), cx, cy)
        sub_name = subj["asset"] if subj is not None else None
        li = next((k for k, ln in enumerate(lines) if ln["w0"] <= w0 <= ln["w1"]), None)
        treat = kinds[li] if li is not None else "description"
        shot = {"start_frame": s0, "shot": kind, "camera": c0, "camera_end": c1, "visual_treatment": treat,
                **({"subject": sub_name} if sub_name else {})}
        if frames:
            shot["camera_frames"] = frames
        if kind in ("close", "reaction", "insert", "push"):
            shot["focus"] = True  # shallow depth of field: the backdrop softens behind the subject
        shots.append(shot)
        notes.append({"shot": kind, "why": why, "subject": sub_name, "visual_treatment": treat, "line": li, "start": round(s0 / FPS, 2), "end": round(s1 / FPS, 2),
                      "say": " ".join(w["word"] for w in said[w0:w1 + 1]) if w1 >= w0 else ""})
        last = (kind, sub_name)
    return shots, notes


def align(say: str, heard: list[dict], t0: float, t1: float) -> list[dict]:
    """Script words with times borrowed from Whisper (which misspells names, e.g. "O Show" for Osho)."""
    key = lambda w: re.sub(r"[^a-z0-9]", "", w.lower())
    words = say.split()
    times: list = [None] * len(words)
    sm = difflib.SequenceMatcher(None, [key(w) for w in words], [key(h["word"]) for h in heard], autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                times[i1 + k] = (heard[j1 + k]["start"], heard[j1 + k]["end"])
        elif op == "replace":
            a, b, n = heard[j1]["start"], heard[j2 - 1]["end"], i2 - i1
            for k in range(n):
                times[i1 + k] = (a + (b - a) * k / n, a + (b - a) * (k + 1) / n)
    k = 0
    while k < len(words):  # words Whisper missed: spread them between their timed neighbours
        if times[k] is None:
            e = k
            while e < len(words) and times[e] is None:
                e += 1
            a = times[k - 1][1] if k else t0
            b = times[e][0] if e < len(words) else max(a, t1)
            for m in range(k, e):
                times[m] = (a + (b - a) * (m - k) / (e - k), a + (b - a) * (m - k + 1) / (e - k))
            k = e
        k += 1
    return [{"word": w, "start": t[0], "end": t[1]} for w, t in zip(words, times)]


def chunks(ws: list[dict], most: int) -> list[list[dict]]:
    """Split a line's words into pieces of at most `most`, breaking after punctuation where it can."""
    out, cur = [], []
    for k, w in enumerate(ws):
        cur.append(w)
        left = len(ws) - k - 1
        if len(cur) >= most or (len(cur) >= most * 0.6 and w["word"][-1:] in ".,;:!?" and left >= 4):
            out.append(cur)
            cur = []
    if cur:
        if out and len(cur) < 4:
            out[-1] += cur
        else:
            out.append(cur)
    return out


def lettering(beat: dict, chars: dict, said: list[dict], sid: str, s0: float, s1: float, theme: str, named: set) -> list[dict]:
    """The words on screen for a scene. Narration is voice only (explainer style: no subtitles); a name label points at
    each person the first time they act. Motion comic: speech in balloons over the speaker, sound effects and focus
    lines. Zen: a teaching held as a quote card; gospel: a line's verse beneath the frame. `named` carries across scenes."""
    sf, ef, out = F(s0), F(s1), []
    clip = lambda f: min(max(f, sf), ef)
    for ln in beat["lines"]:
        ws = said[ln["w0"]:ln["w1"] + 1]
        for who in ([ln["by"]] if ln["by"] != "narrator" else []) + ln["actors"]:
            if ws and who in chars and who not in named and who not in (ln.get("offscreen") or []):
                named.add(who)
                name = chars[who].name.lower()
                out.append({"text": name if len(name) <= 16 else name.split()[0], "x": 0, "y": 0, "enter_frame": clip(F(ws[0]["start"]) + 6),
                            "exit_frame": clip(F(ws[0]["start"]) + 6 + 3 * FPS), "style": "label", "animation": "none", "speaker": f"{sid}-{who}"})
    if theme != "lore":
        quoted = set()
        for ln in beat["lines"]:
            ws = said[ln["w0"]:ln["w1"] + 1]
            if not ws:
                continue
            if ln.get("teaching"):  # the saying itself, large and still, instead of subtitles
                quoted |= set(range(ln["w0"], ln["w1"] + 1))
                a, b = clip(F(ws[0]["start"]) - 4), clip(F(ws[-1]["end"] + 0.8 + ln.get("pause", 0)))
                if b > a + 6:
                    out.append({"text": " ".join(w["word"] for w in ws).strip('"'), "x": FR["W"] / 2, "y": 210,
                                "enter_frame": a, "exit_frame": b, "style": "quote", "animation": "fade"})
            if ln.get("verse") and ln["verse"] != (out[-1]["text"] if out and out[-1]["style"] == "ref" else None):
                a = clip(F(ws[0]["start"]))
                out.append({"text": ln["verse"], "x": FR["W"] - 170, "y": 110, "enter_frame": a,
                            "exit_frame": clip(a + 4 * FPS), "style": "ref", "animation": "fade"})
        return [t for t in out if t["exit_frame"] > t["enter_frame"]]
    for ln in beat["lines"]:
        ws = said[ln["w0"]:ln["w1"] + 1]
        if not ws:
            continue
        f0 = F(ws[0]["start"])
        if ln["by"] != "narrator":
            c = chars[ln["by"]]
            shape = ln.get("balloon") or {"shout": "shout", "whisper": "whisper"}.get(ln["delivery"]) or c.balloon.shape
            for piece in chunks(ws, 18):
                out.append({"text": " ".join(w["word"] for w in piece).replace('"', ""), "x": 0, "y": 0,
                            "enter_frame": clip(F(piece[0]["start"]) - 4), "exit_frame": clip(F(piece[-1]["end"] + 0.5)),
                            "style": "balloon", "animation": "none", "speaker": f"{sid}-{ln['by']}", "kind": shape,
                            "fill": c.balloon.fill, "border": c.balloon.border, "color": c.balloon.color})
        who = ln["by"] if ln["by"] != "narrator" else next(iter(ln["actors"] + list(ln["action"])), None)
        fv = next((x for x in (on_verb(ws, a) for a in (ln.get("action") or {}).values()) if x), None) if ln["by"] == "narrator" else None
        f0 = fv or f0  # the sound lands with the action it belongs to
        if ln.get("sfx"):
            out.append({"text": ln["sfx"], "x": 0, "y": 0, "enter_frame": clip(f0), "exit_frame": clip(f0 + 42), "style": "sfx",
                        "animation": "none", **({"speaker": f"{sid}-{who}"} if who and who != "crowd" else {})})
        if ln.get("focus"):
            out.append({"text": "", "x": 0, "y": 0, "enter_frame": clip(f0), "exit_frame": clip(min(F(ws[-1]["end"]), f0 + 50)),
                        "style": "focus", "animation": "none"})
    return [t for t in out if t["exit_frame"] > t["enter_frame"]]


NUM = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                                   "sixteen seventeen eighteen nineteen twenty".split())} | {"thirty": 30, "forty": 40, "fifty": 50,
       "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "a": 1}
MULT = {"hundred": 100, "thousand": 1000, "million": 1_000_000, "billion": 1_000_000_000}
YEAR_RX = re.compile(r"\b(?:in|by|of|around|until|since|from)\s+(\d{1,4}\s?(?:AD|BC|BCE|CE)|(?:1[0-9]{3}|20[0-9]{2})(?!,\d))\b|"
                     r"\b(?:in|around|until|since)\s+(?:the year\s+)?(\d{3,4})(?![\d]|,\d)(?!\s+(?:men|people|years|miles|metres|feet))\b|"
                     r"\b((?:1[5-9]|20)[0-9]{2})(?![\d]|,\d)(?!\s+(?:men|people|years|miles|metres|feet|of))\b", re.I)
TV_RX = re.compile(r"\bon (?:the )?(?:television|tv|news)\b|\bnews (?:report|broadcast|channels?)\b", re.I)
NOT_NOUN = JOIN | {"the", "of", "and", "more", "was", "were", "had", "have", "has", "are", "is", "did", "for", "from", "with", "into"}
GRAPHIC_GAP = 6 * FPS  # at most one explainer graphic every 6 s: it punctuates, it does not wallpaper


def adapt_year(raw: str, nxt: str) -> bool:  # 1500-2099 with no unit after it is a year, not a count
    return bool(re.fullmatch(r"(1[5-9]|20)[0-9]{2}", raw)) and nxt not in ("men", "people", "years", "miles", "metres", "feet", "of")


def count_in(ws: list[dict]) -> tuple[int, int, str] | None:
    """(index of the number's first word, value, what is counted) for a big number in the words: "five thousand men",
    "5,000 people", "a hundred and twenty sheep" (100 and up; smaller numbers read fine as speech)."""
    plain = [norm(w["word"]) for w in ws]
    for k, t in enumerate(plain):
        raw = ws[k]["word"].strip(".,;:!?")
        if re.fullmatch(r"\d{1,3}(,\d{3})+|\d{3,}", raw) and not adapt_year(raw, plain[k + 1] if k + 1 < len(plain) else ""):
            val, j = int(raw.replace(",", "")), k + 1
        elif t in NUM and t != "a" or t == "a" and k + 1 < len(plain) and plain[k + 1] in MULT:
            val, cur, j = 0, 0, k
            while j < len(plain):
                w = plain[j]
                if w in NUM and not (w == "a" and j > k):
                    cur += NUM[w]
                elif w in MULT:
                    cur = max(cur, 1) * MULT[w]
                    if MULT[w] >= 1000:
                        val, cur = val + cur, 0
                elif not (w == "and" and j + 1 < len(plain) and plain[j + 1] in NUM):
                    break
                j += 1
            val += cur
        else:
            continue
        if val >= 100:
            nxt = plain[j] if j < len(plain) else ""
            what = nxt if len(nxt) > 2 and nxt not in NUM and nxt not in MULT and not nxt.endswith("ed") and nxt not in NOT_NOUN else ""
            return k, val, what
    return None


def graphics(beat: dict, said: list[dict], sf: int, ef: int, last: dict) -> list[dict]:
    """Explainer graphics for a scene: a tagged line's (year / map / count / tv), else what the narration says: a
    year ("in 1963", "30 AD"), a big number ("five thousand men"), the news ("on the television"). Each lands on its
    words and holds at least 3.5 s; `last` (frame of the last one) carries across scenes."""
    out = []
    for ln in beat["lines"]:
        ws = said[ln["w0"]:ln["w1"] + 1]
        if not ws or ln.get("teaching"):  # a teaching already holds the top of the frame as a quote card
            continue
        text = " ".join(w["word"] for w in ws)
        kind = word = None
        if ln.get("graphic"):
            kind, _, word = ln["graphic"].partition(":")
            at = F(ws[0]["start"]) + 6
        elif (m := YEAR_RX.search(text)):
            g = next(i for i in (1, 2, 3) if m.group(i))
            kind, word = "year", m.group(g)
            at = F(ws[min(len(ws) - 1, len(text[:m.start(g)].split()))]["start"]) - 4
        elif (c := count_in(ws)):
            k, val, what = c
            kind, word, at = "count", f"{val} {what}".strip(), F(ws[k]["start"]) - 4
        elif TV_RX.search(text):
            kind, word, at = "tv", "NEWS", F(ws[0]["start"])
        if kind is None or at - last["f"] < GRAPHIC_GAP or (kind, word) in last.setdefault("seen", set()):
            continue  # spaced out, and the same fact is never shown twice in a video
        a = min(max(at, sf), ef - 1)
        b = min(max(a + int(3.5 * FPS), F(ws[-1]["end"] + 0.6)), ef)
        if kind == "tv":
            b = min(F(ws[-1]["end"] + 0.4), ef)  # the TV frame is the whole line, then back to the story
        if b - a > 20:
            out.append({"text": word, "x": 0, "y": 0, "enter_frame": a, "exit_frame": b, "style": "graphic", "graphic": kind, "animation": "none"})
            last["f"] = a
            last["seen"].add((kind, word))
    return out


CLOSING = {"gospel": "Which person in this story are you most like?", "zen": "What would you have done in their place?",
           "lore": "Who wins the rematch?"}  # every video ends on a question to the viewer (unless the script asks its own)
SUBSCRIBE_AT = 40  # seconds: the subscribe nudge comes at the first scene change after the hook
END_CARD = 10  # seconds of end screen (room for YouTube's end-screen links)


def engagement(beat: dict, said: list[dict], sf: int, ef: int, last: dict, final: bool, theme: str) -> list[dict]:
    """Prompts to the viewer: the script's questions (`prompt` ask: a comment card; pause: the frame dims to think),
    a subscribe nudge after the hook, and in the last scene a closing question and the end screen."""
    out = []
    card = lambda kind, text, a, secs: out.append({"text": text, "x": 0, "y": 0, "enter_frame": a, "exit_frame": min(ef, a + int(secs * FPS)),
                                                  "style": "graphic", "graphic": kind, "animation": "none"})
    a = sf + 20 if abs(sf + 20 - last["f"]) >= 5 * FPS else last["f"] + 5 * FPS  # never on top of another graphic
    if not last.get("sub") and sf >= SUBSCRIBE_AT * FPS and a + 5 * FPS <= ef:
        card("subscribe", "SUBSCRIBE", a, 4.5)
        last["sub"] = True
    for ln in beat["lines"]:
        ws = said[ln["w0"]:ln["w1"] + 1]
        if ws and ln.get("prompt"):
            kind, _, text = ln["prompt"].partition(":")
            secs = 6.0 if kind == "ask" else 4.5 + ln.get("pause", 0)
            a = max(sf, min(F(ws[-1]["end"]) - (10 if kind == "ask" else 0), ef - int(secs * FPS)))
            card(kind, text, a, secs)
            last["f"], last["asked"] = a, kind == "ask"
    if final:
        end = max(sf, ef - END_CARD * FPS)
        if not (last.get("asked") and last["f"] >= end - 20 * FPS):
            card("ask", CLOSING[theme], max(sf, end - 8 * FPS), 8)
        card("end", "Thanks for watching", end, END_CARD)
    return [t for t in out if t["exit_frame"] - t["enter_frame"] > FPS]


def build(video: str, timing: dict | None = None, words: list[dict] | None = None) -> tuple[dict, list[dict]]:
    """(manifest, storyboard): the storyboard is one reviewable line of intent per shot. timing/words default to the
    video's beats.json/timestamps.json (tests pass synthetic ones)."""
    vdir = ROOT / "videos" / video
    ACTED.clear()
    script = SS.load(video, ROOT)
    flat = SS.beats(script)
    timing = timing or json.loads((vdir / "beats.json").read_text(encoding="utf-8"))
    words = words if words is not None else json.loads((vdir / "timestamps.json").read_text(encoding="utf-8"))["words"]
    spoken = timing["beats"]
    if [(b["chapter"], b["beat"]) for b in flat] != [(t["chapter"], t["beat"]) for t in spoken]:
        raise SystemExit(f"{video}: beats.json does not match script.json; re-run workflow 1")
    starts, prev_end = [], 0.0  # a scene starts at its chapter start (holding the title card) or at its beat
    for b, t in zip(flat, spoken):
        starts.append(prev_end if b["beat"] == 0 else t["start"])
        prev_end = t["end"]
    starts[0] = 0.0
    theme = SS.CHANNELS[script.channel]
    scenes, notes = [], []
    named, seen = set(), set()  # who has had a name label / has appeared in the video
    last_graphic = {"f": -GRAPHIC_GAP}
    for i, (beat, t) in enumerate(zip(flat, spoken)):
        ci, bi = beat["chapter"], beat["beat"]
        s0 = starts[i]
        s1 = starts[i + 1] if i + 1 < len(flat) else timing["duration"]
        sf, ef = F(s0), F(s1)
        sid = f"c{ci + 1:02d}b{bi + 1:02d}"
        heard = [w for w in words if t["start"] - 0.3 <= w["start"] < t["end"] + 0.3]
        said = align(beat["say"], heard, t["start"], t["end"])
        stay = set()  # same place as the last scene: whoever was still there at its end does not walk on again
        if i and beat["place"] == flat[i - 1]["place"]:
            gone = {e.partition(":")[0] for ln in flat[i - 1]["lines"] for e in ln.get("exit") or []}
            stay = {c["who"] for c in flat[i - 1]["cast"]} - gone
            stay -= {c["who"] for c in beat["cast"] if not 0 <= c.get("x", 960) <= 1920}  # marked offscreen: walks on again
        chars, props, focus, talk, cues = build_cast(beat, script.characters, t["start"], s1, sf, ef, said, sid, stay)
        for c in chars:  # [frame, mouth shape] pairs for whoever speaks (lines "by" them), straight from the word times
            mf = []
            for b in sorted((b for b in c["beats"] if b.get("mouth")), key=lambda b: b["frame"]):
                if not mf or mf[-1][1] != b["mouth"]:
                    mf.append([b["frame"], b["mouth"]])
            if mf:
                c["mouth_frames"] = mf
            # Consolidate beats: merge multiple beat objects with same frame into one
            merged = {}
            for b in c.get("beats", []):
                frame = b["frame"]
                if frame not in merged:
                    merged[frame] = {}
                merged[frame].update(b)
            c["beats"] = [{"frame": f, **data} for f, data in sorted(merged.items())]

            # Inject `gait`, `look`, and ensure all beats have needed fields for stage.html animation
            for b in c.get("beats", []):
                # Add gait cue if moving (stage.html LEGGED check)
                if b.get("transform", {}).get("x") and not b.get("gait"):
                    b["gait"] = "walk"  # default locomotion
                # Add expression/look cues if none exist (defaults from character)
                if not b.get("expression"):
                    b.setdefault("expression", c.get("rig", {}).get("expression", "neutral"))
                # Ensure look cue exists (stage.html gaze tracking)
                if "look" not in b:
                    b["look"] = None  # neutral: no forced gaze
        new_place = i == 0 or bi == 0 or beat["place"] != flat[i - 1]["place"]
        kinds = treatments(beat["lines"])
        for c in chars:  # a person new to the video is revealed with an entrance (pop-in), not hard-cut onto the set
            who = c["id"].split("-", 1)[-1]
            if who not in seen and who in script.characters and not c.get("enter_frame") and not c["asset"].startswith("crowd"):
                c.update(enter_frame=sf, animation="pop")
            seen.add(who)
        shots, shot_notes = plan_coverage(chars, props, focus, said, beat["lines"], talk, cues, new_place,
                                          notes[-1] if notes else None, i, sf, ef, theme, kinds)
        for k, note in enumerate(shot_notes):
            note.update(id=sid if k == 0 else f"{sid}.{k + 1}", place=f"{beat['place']}/{beat['sky']}",
                        cast=[c["asset"] for c in chars if not c["asset"].startswith("crowd")], props=[p["asset"] for p in props],
                        transition=("dip" if bi == 0 and ci > 0 else "cut") if k == 0 else "cut")
        notes += shot_notes
        texts = lettering(beat, script.characters, said, sid, s0, s1, theme, named) + graphics(beat, said, sf, ef, last_graphic)
        texts += engagement(beat, said, sf, ef, last_graphic, i == len(flat) - 1, theme)
        for lb in texts:  # a name label waits until its person has arrived (walked or flown on), then stays 3 s
            c = next((c for c in chars if c["id"] == lb.get("speaker")), None) if lb["style"] == "label" else None
            if c is not None:
                came = [b["frame"] + (b.get("ease") or 0) for b in c["beats"] if b.get("gait") and b["frame"] <= c.get("enter_frame", sf) + 2]
                lb["enter_frame"] = min(max(lb["enter_frame"], max(came, default=0) + 4), ef - 1)
                lb["exit_frame"] = min(lb["enter_frame"] + 3 * FPS, ef)
        if bi == 0:  # a full-frame chapter card, never over a face
            ch = script.chapters[ci]
            title, sub = (script.title, ch.title if ch.title != script.title else ch.ref) if ci == 0 else (ch.title, ch.ref)
            card_end = min(F(t["start"] + 0.8), ef)
            texts.insert(0, {"text": title, "x": FR["W"] / 2, "y": FR["title_y"] + 140, "enter_frame": sf, "exit_frame": card_end, "style": "title",
                             "animation": ("slam" if theme == "lore" else "fade") if sf else "none", "card": True})
            if sub:
                texts.insert(1, {"text": sub, "x": FR["W"] / 2, "y": FR["title_y"] + 240, "enter_frame": sf, "exit_frame": card_end,
                                 "style": "subtitle", "animation": "fade" if sf else "none"})
        lines = must_show(beat["lines"], said, sid, chars, props, beat["props"])
        pop = callouts(beat["lines"], kinds, said, sid, sf, ef, texts)  # text for exposition / questions / unseen narration
        texts += pop.values()
        spoken_ix = [k for k, ln in enumerate(beat["lines"]) if said[ln["w0"]:ln["w1"] + 1]]
        for k, ln_out in zip(spoken_ix, lines):  # must_show skips lines with no heard words
            ln_out["visual_treatment"] = kinds[k]
            if k in pop:
                ln_out["text_overlay_id"] = pop[k]["id"]
        for sh, note in zip(shots, shot_notes):
            if note["line"] in pop:
                sh["text_overlay_id"] = note["text_overlay_id"] = pop[note["line"]]["id"]
        reframe(shots, shot_notes, lines, chars + props, sf, ef)
        scenes.append({"id": sid, "start_frame": sf, "end_frame": ef, "background": beat["place"], "sky": beat["sky"],
                       "fx": beat["fx"], "transition": "dip" if bi == 0 and ci > 0 else "cut", "shot": shots[0]["shot"],
                       "camera": shots[0]["camera"], "camera_end": shots[0]["camera_end"],
                       **({"camera_frames": shots[0]["camera_frames"]} if "camera_frames" in shots[0] else {}),
                       **({"shots": shots} if len(shots) > 1 or shots[0].get("focus") else {}), "characters": chars,
                       "props": props, "text": texts, "lines": lines})
    return {"title": script.title, "theme": theme, "fps": FPS, "width": FR["W"], "height": FR["H"], "scenes": scenes}, notes


def reframe(shots: list[dict], notes: list[dict], lines: list[dict], items: list[dict], sf: int, ef: int) -> int:
    """The planner frames each shot on what it is about; this makes sure that shot also holds what every line heard in it
    needs on screen (qa.unseen: speaker, actors, the props the words name). A shot that misses one is re-framed wide
    enough to hold them all, from where they stand as it starts to where they stand as it ends. Returns shots changed."""
    from qa import camera_at, framed  # noqa: E402 (engine/ is on the path whenever adapt runs)
    byid, scene, changed = {it["id"]: it for it in items}, {"start_frame": sf, "end_frame": ef, "shots": shots}, set()

    def place(it, f):
        tr = dict(it["rig"]["transform"] if "rig" in it else it["transform"])
        for b in sorted(it.get("beats", []), key=lambda b: b["frame"]):
            if b["frame"] > f:
                break
            tr.update(b.get("transform") or {})
        s = tr.get("scale", 1)
        return tr["x"], tr["y"], s if "rig" in it else max(0.4, prop_box(it["asset"])[1] * s / 205)

    for _ in range(2):  # a widened shot can leave a neighbour's line out: check again once
        bad: dict[int, set] = {}
        for ln in lines:
            fs = range(ln["start_frame"], max(ln["start_frame"] + 1, ln["end_frame"]), 8)
            for i in ln["show"]:
                if i not in byid:
                    continue
                r = [(f, framed(byid[i], f, scene, FR["W"], FR["H"])) for f in fs if camera_at(scene, f)[1] != "reaction"]
                seen = [x for x in r if x[1] != "gone"] or r
                if seen and sum(x == "in" for _, x in seen) < 0.5 * len(seen):
                    for f, x in seen:
                        if x != "in":
                            bad.setdefault(max(k for k, sh in enumerate(shots) if sh["start_frame"] <= f or k == 0), set()).add(i)
        if not bad:
            break
        for k, need in bad.items():
            sh = shots[k]
            a, b = sh["start_frame"], shots[k + 1]["start_frame"] if k + 1 < len(shots) else ef
            ids = need | {i for ln in lines if ln["start_frame"] < b and ln["end_frame"] > a for i in ln["show"] if i in byid}
            on = lambda f: [place(byid[i], f) for i in ids if (byid[i].get("enter_frame") or 0) <= f < (byid[i].get("exit_frame") or 10 ** 9)]
            g0, g1 = on(a + 4) or on(b - 4), on(b - 4) or on(a + 4)
            if not g0:
                continue
            (z0, x0, y0), (z1, x1, y1) = fit(g0, 0.62), fit(g1, 0.62)
            z = min(z0, z1, sh["camera"]["zoom"])
            sh.update(camera=cam(z, x0, y0), camera_end=cam(z, x1, y1), focus=False)
            sh.pop("camera_frames", None)
            if sh["shot"] in ("close", "insert", "push", "medium", "reaction"):
                sh["shot"] = notes[k]["shot"] = "full"
            notes[k]["why"] += f" (re-framed to hold {', '.join(sorted(i.split('-', 1)[1] for i in need))})"
            changed.add(k)
    return len(changed)


def must_show(lines: list[dict], said: list[dict], sid: str, chars: list, props: list, script_props: list) -> list[dict]:
    """Per line, who and what the audience must see while it is heard: the speaker and whoever acts (not someone
    who has left), else the first person named; and the props it acts on or brings on. qa.py checks the framing."""
    ids, out, gone = {c["id"] for c in chars} | {p["id"] for p in props}, [], set()
    pid = {sp["id"]: f"{sid}-p{j}-{sp['art']}" for j, sp in enumerate(script_props)}  # script prop id -> manifest id
    for ln in lines:
        gone = (gone - {e.split(":")[0] for e in ln.get("enter") or []}) | {e.split(":")[0] for e in ln.get("exit") or []}
        ws = said[ln["w0"]:ln["w1"] + 1]
        if not ws:
            continue
        who = [a for a in ln["actors"] if a not in gone and f"{sid}-{a}" in ids]
        acted = [a for a in who if a in ln["action"] or a == ln["by"]] or who[:1]
        things = {v.split(":")[1] for v in ln["action"].values() if ":" in v} | {e.split(":")[0] for e in ln.get("enter") or []}
        sky = {sp["id"] for sp in script_props if sp["art"] in SKY_OBJECTS}
        show = [f"{sid}-{a}" for a in acted] + [pid[t] for t in sorted(things - sky) if pid.get(t) in ids and t not in ln["actors"]]
        a, b = F(ws[0]["start"]), max(F(ws[0]["start"]) + 1, F(ws[-1]["end"]))
        words = [norm(w["word"]) for w in ws]
        for p in props:  # a thing the words name, while it is there, is seen (the first of its kind: "the lamps" frames one)
            rx, off = PROP_WORDS.get(p["asset"]), set(ln.get("offscreen") or ())
            if rx and p["asset"] not in SKY_OBJECTS | off and not any(pid.get(o) == p["id"] for o in off) and p["id"] not in show \
                    and (p.get("enter_frame") or 0) < b - 8 and (p.get("exit_frame") is None or p["exit_frame"] > a + 8) \
                    and any(re.fullmatch(rx, w) for w in words) and not any(q.startswith(f"{sid}-p") and q.endswith(f"-{p['asset']}") for q in show):
                show.append(p["id"])
        out.append({"start_frame": a, "end_frame": b, "show": show, "say": ln["say"][:60]})
    return out


def main() -> int:
    if len(sys.argv) != 2 or not re.fullmatch(r"[a-z0-9-]+", sys.argv[1]):
        print("usage: python engine/adapt.py <video_id>", file=sys.stderr)
        return 2
    manifest, storyboard = build(sys.argv[1])
    out = ROOT / "videos" / sys.argv[1] / "manifest.json"
    out.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    (out.parent / "storyboard.json").write_text(json.dumps({"title": manifest["title"], "theme": manifest["theme"], "shots": storyboard},
                                                           indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    sc = manifest["scenes"]
    print(f"{out.relative_to(ROOT)}: {len(sc)} scenes, {sc[-1]['end_frame']} frames ({sc[-1]['end_frame'] / FPS / 60:.1f} min)")
    late = [f - cue for *_, cue, f in ACTED]
    print(f"cue timing: {len(late)} scripted actions, {sum(d > FPS // 2 for d in late)} land over 0.5 s after their cue"
          f" (busy figure), worst {max(late, default=0) / FPS:.1f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
