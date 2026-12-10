"""The script format: videos/<id>/script.json, one per video, the only file a writer authors.

Each genre has its own format (gospel/1, zen/1, lore/1): a character bible (who everyone is, how they look, move and
sound) and the story as chapters -> scenes -> lines. A line is one sentence (or one spoken utterance) and says who
speaks it (`by`), who acts it out (`actors`), how each of them feels (`emotion`, with `intensity` 1-3) and what they
do (`action`). narrate.py voices the lines, adapt.py stages them; nothing is guessed from the wording.

python schemas/script_schema.py <video_id>...   validate and print each script's size and running time
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
WPM = 170  # narration pace incl. gaps (Kokoro x0.95 measured 161-174 words a minute on 3 videos, 2026-12-04)

# Feelings a face and body can show. stage.html FACE and adapt.EMOTION_BODY draw each one (a test keeps them in step).
EMOTIONS = ("neutral", "calm", "serene", "happy", "joy", "love", "hope", "awe", "curious", "amused", "surprise",
            "shocked", "fear", "worried", "sad", "grief", "shame", "weary", "despair", "angry", "rage", "contempt",
            "pride", "cunning", "determined", "menace")
Emotion = Literal[EMOTIONS]  # type: ignore[valid-type]
# What a character does on a line, at its first word ("walk:900" / "run:300" = to that x)
ACTIONS = ("pray", "kneel", "bow", "sit", "stand", "raise", "reach", "point", "bless", "embrace", "gather", "nod", "shake", "look",
           "listen", "jump", "strike", "work", "read", "fall", "cower", "scream", "sleep", "eat", "carry", "wave", "walk",
           "limp", "run", "appear", "vanish", "lie", "laugh", "weep", "meditate",
           "hold", "shoulder", "give", "drop", "ride", "sweep", "dance", "hug", "fly", "land", "dash", "blast", "punch", "power")
PROP_ACTIONS = {"hold", "shoulder", "give", "drop", "ride"}  # need a prop: "hold:coin" (give hands it to the line's `to`)
# How someone or something comes on and goes off on a line's cue ("id" or "id:how"; first listed how is the default)
ENTERS = {"person": ("walk", "run", "appear", "fly"), "prop": ("pop", "fade", "walk", "run", "fly")}
EXITS = {"person": ("walk", "run", "vanish", "fly"), "prop": ("vanish", "walk", "run", "fly")}
# Things the words name that must be on screen (a prop of one of these arts), or listed in the line's `offscreen`
DEMANDS = {r"sheep|lambs?|flocks?|ewes?": {"sheep", "flock"}, r"coins?|silver|purse|denarii|drachmas?": {"coin", "coins", "purse"},
           r"lamps?|lanterns?": {"lamp"}, r"candles?": {"candle"}, r"fires?|flames?|bonfire": {"fire", "blue_fire"},
           r"bread|loaf|loaves": {"bread"}, r"cups?|chalice|wine": {"cup", "jar"}, r"boats?|ships?": {"boat", "hull"},
           r"nets?": {"net"}, r"crowns?": {"crown"}, r"scrolls?|letters?|deeds?": {"scroll"}, r"pigs?|swine|pods": {"pig", "pods"},
           r"donkeys?": {"donkey"}, r"ox|oxen|calf": {"oxen", "calf"}, r"tables?|feast": {"table"}, r"bells?": {"bell"},
           r"drums?": {"drum"}, r"mirrors?": {"mirror"}, r"ropes?|thread": {"rope"}, r"tombs?": {"tomb"}, r"fish": {"fish"},
           r"brooms?|sweeps?": {"broom"}, r"robes?": {"robe"}, r"rings?": {"ring"}, r"teapot|tea": {"teapot", "cup"},
           r"lotus": {"lotus"}, r"cage": {"cage"}, r"masks?": {"mask"}, r"shields?": {"shield", "mirror"}, r"hammer": {"hammer"},
           r"gauntlet|infinity stones?": {"gauntlet"}, r"swords?": {"sword"}, r"bowls?": {"bowl"}, r"knife|knives": {"knife", "sword"},
           r"beds?": {"bed", "mat"}, r"thrones?": {"throne"}, r"crates?": {"crate", "chest"}, r"cars?": {"car"}, r"trucks?": {"truck"},
           r"jets?|fighter planes?": {"jet"}, r"helicopters?": {"helicopter"}, r"tanks?": {"tank"}, r"television|tv": {"tv"},
           r"computers?": {"computer"}, r"cameras?": {"camera"}, r"phones?": {"phone"}, r"torch(es)?": {"torch", "lamp"},
           r"(glass|display) case": {"case"}}
# Words that handle a thing: a line that says one and names a scene prop must stage it (hold/give/drop/shoulder,
# enter/exit/move), or the prop must already be in the hands of someone in the line
HANDLE = re.compile(r"\b(took|takes?|taking|picked|picks?|grab\w*|seiz\w*|snatch\w*|pull(?:ed|s)? out|lift\w*|carr(?:y|ied|ies|ying)|"
                    r"held|holds?|holding|handed|gave|gives?|pass(?:ed|es)|offer(?:ed|s)|threw|throws?|toss\w*|drop(?:ped|s)?|"
                    r"clicked|counted out|swap\w*|wrap\w*|unroll\w*|lowered|smash\w*|pour\w*|filled)\b", re.I)
# Body verbs: when the words give one to someone in the scene (by name, or he/she/they with one actor), they act it out
ACTED = {r"kneel\w*|knelt": {"kneel", "pray", "bow"}, r"embrac\w*|hugg?(?:ed|s|ing)?": {"embrace", "hug"},
         r"bow(?:s|ed|ing)?": {"bow", "kneel", "pray"}, r"wept|weep\w*|sobb?(?:ed|s|ing)?": {"weep"},
         r"fell|falls?|falling|collaps\w*": {"fall", "kneel", "lie", "sleep"}, r"jump\w*|leap\w*|leapt|sprang": {"jump", "fly", "stand", "appear"},
         r"ran|runs?|running|rush(?:ed|es)|raced|fled": {"run", "dash", "fly", "ride"}, r"pray(?:s|ed|ing)?": {"pray", "kneel", "bow", "meditate"},
         r"slept|sleeps?|sleeping|asleep": {"sleep", "lie"}, r"ate|eats?|eating": {"eat"}, r"danc(?:e|ed|es|ing)": {"dance"},
         r"laugh(?:s|ed|ing)?": {"laugh"}, r"sat|sits down": {"sit", "meditate"}, r"wav(?:ed|es|ing)": {"wave"},
         r"point(?:ed|s|ing)": {"point"}, r"struck|strikes?|hit|punch(?:ed|es)?|smash(?:ed|es)?": {"strike", "punch", "blast", "drop"}}
NOT_DONE = re.compile(r"\b(not|no|never|nor|without|if|would|could|should|might|unless|to|cannot|can't|didn't|don't|won't|"
                      r"a|an|the|his|her|their|its|was|were|been|be|is|are)\s+(?:\w+\s+)?$", re.I)  # negated, wished, or a noun/passive


def acted_by(say: str, cast: dict[str, list[str]], actors: list[str], by: str) -> list[tuple[str, str, set]]:
    """(who, verb, actions that show it) for each body verb the words give to someone in the scene."""
    out = []
    for rx, ok in ACTED.items():
        for m in re.finditer(rf"\b({rx})\b", say, re.I):
            pre = say[:m.start()].split(",")[-1].split(";")[-1]  # the verb's own clause
            if NOT_DONE.search(pre):
                continue
            hits = [(n.start(), cid) for cid, words in cast.items() for w in words for n in re.finditer(rf"\b{re.escape(w)}\b", pre)]
            pro = [n.start() for n in re.finditer(r"\b(he|she|they)\b", pre, re.I)]
            who = max(hits)[1] if hits else None
            if pro and len(actors) == 1 and (not hits or pro[-1] > max(hits)[0]):
                who = actors[0]
            if who is None and by in cast and re.search(r"\b(I|we)\b", pre):
                who = by
            if who:
                out.append((who, m.group(1), ok))
                break
    return out


# Timed staging moves on a cast member, `at` seconds into the scene
MOVES = ("walk", "limp", "run", "climb", "fly", "drift", "glide", "roll", "raise", "reach", "bless", "lower", "stand", "kneel",
         "bow", "sit", "lie", "collapse", "rock", "dance", "whirl", "sink", "grow", "appear", "vanish", "breathe", "flicker")
SKIES = ("dawn", "day", "dusk", "night", "storm")
FX = ("rays", "sparkle", "rain", "lightning", "dove", "mist", "ripples", "fireflies", "petals")
CHANNELS = {"jesus": "gospel", "osho": "zen", "lore": "lore"}  # channel -> genre (= stage.html theme)
STYLES = {"gospel": "gilded illumination animation", "zen": "philosophical ink and paper animation", "lore": "motion comic animation"}
QUOTES = re.compile(r"[\"“”]")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- characters
class Character(Strict):
    name: str  # as the story names them
    art: str  # assets/characters/<art>.svg
    role: str  # one line: who they are in this story
    description: str  # who they are, what the story needs of them
    look: str  # costume, colours, silhouette, what sets them apart
    personality: str
    acting: str  # how they move and gesture: size, tempo, habits
    aliases: list[str] = Field(default_factory=list)  # other names the narration uses for them
    voice: str | None = None  # Kokoro voice for their lines (default: by art, narrate.VOICES)
    speed: float | None = Field(default=None, gt=0.5, lt=1.5)
    default_emotion: Emotion = "neutral"  # how they look when no line says otherwise
    fx: Literal["red", "blue", "gold", "green", "purple", "white", "bolt"] | None = None  # colour of blast/power/dash
    beam_from: Literal["eyes", "hands"] = "hands"  # where a blast comes from (heat vision: eyes)

    @field_validator("art")
    @classmethod
    def art_exists(cls, v: str) -> str:
        if not (ASSETS / "characters" / f"{v}.svg").exists():
            raise ValueError(f"no art assets/characters/{v}.svg (draw it in assets/build_cutout.py)")
        return v


class GospelCharacter(Character):
    scripture: str  # where they appear, e.g. "Luke 15:11-32"
    era: str  # time and place, e.g. "Galilee, c. AD 30"


class ZenCharacter(Character):
    archetype: Literal["master", "seeker", "fool", "monk", "skeptic", "everyman", "child", "lover", "king", "other"]
    teaching: str  # what this figure embodies or learns


class Balloon(Strict):  # how this character's speech is lettered in the motion comic
    shape: Literal["speech", "shout", "whisper", "thought"] = "speech"
    fill: str = "#FFFFFF"
    border: str = "#111111"
    color: str = "#141414"


class LoreCharacter(Character):
    universe: str  # e.g. "Earth-616", "folklore, Prague 1580"
    first_appearance: str  # first published appearance or earliest account
    powers: list[str] = Field(default_factory=list)
    balloon: Balloon = Field(default_factory=Balloon)


# ---------------------------------------------------------------- scenes and lines
class Move(Strict):
    do: Literal[MOVES]  # type: ignore[valid-type]
    at: float = Field(default=0, ge=0)  # seconds into the scene
    to: float | None = None  # walk/run/fly...: target x; climb: target height
    toy: float | None = None
    dur: float | None = Field(default=None, gt=0)


class CastMember(Strict):
    who: str  # a character id, or "crowd"
    art: str | None = None  # wear other art in this scene (the son in rags), default the character's own
    x: float = Field(ge=-200, le=2120)
    y: float | None = None  # feet (ground is 850)
    s: float | None = Field(default=None, gt=0)
    flip: bool = False  # face left
    n: int | None = Field(default=None, ge=1, le=40)  # crowd size
    acts: list[Move] = Field(default_factory=list)

    @field_validator("art")
    @classmethod
    def costume_exists(cls, v: str | None) -> str | None:
        if v and not (ASSETS / "characters" / f"{v}.svg").exists():
            raise ValueError(f"no art assets/characters/{v}.svg")
        return v


class Prop(Strict):
    id: str | None = None  # how lines refer to it (enter/exit/move/hold); default the art (art2, art3... for repeats)
    art: str  # assets/props/<art>.svg
    x: float
    y: float | None = None
    s: float | None = Field(default=None, gt=0)
    flip: bool = False
    acts: list[Move] = Field(default_factory=list)

    @field_validator("art")
    @classmethod
    def art_exists(cls, v: str) -> str:
        if not (ASSETS / "props" / f"{v}.svg").exists():
            raise ValueError(f"no prop art assets/props/{v}.svg")
        return v


ACTION_RX = re.compile(rf"^({'|'.join(ACTIONS)})(:-?\d+|:[a-z][a-z0-9_]*)?$")  # walk:900, hold:coin


class Line(Strict):
    say: str  # one sentence or utterance, without quote marks
    by: str = "narrator"  # who speaks it: "narrator" or a character in the scene
    to: str | None = None  # who it is said to (they listen; the speaker faces them)
    actors: list[str] = Field(default_factory=list)  # who acts it out on screen
    emotion: dict[str, Emotion] = Field(default_factory=dict)  # character -> feeling from this line on
    intensity: int = Field(default=2, ge=1, le=3)  # 1 face only, 2 face and body, 3 a full reaction
    action: dict[str, str] = Field(default_factory=dict)  # character -> ACTIONS entry, at the line's first word
    delivery: Literal["normal", "soft", "whisper", "shout", "slow", "fast"] = "normal"
    offscreen: list[str] = Field(default_factory=list)  # characters (or prop arts) named here but rightly not drawn
    enter: list[str] = Field(default_factory=list)  # who/what comes on at this line's first word: "id" or "id:how"
    exit: list[str] = Field(default_factory=list)  # who/what goes off at this line: "id" or "id:how"
    move: dict[str, str] = Field(default_factory=dict)  # prop/person -> "walk:x" | "run:x" | "fly:x" | "lift:x" (carried) | "hop"
    # an explainer graphic over the shot: "year:30 AD", "map:Jericho", "count:5000 fed", "tv:Breaking news".
    # Years, big numbers and "on the news" are found in the narration without one (engine/adapt.py graphics)
    graphic: str | None = Field(default=None, pattern=r"^(year|map|count|tv):.{1,40}$")
    # a prompt to the viewer after this line: "ask:Which son are you more like?" (a comment question card) or
    # "pause:Where is your boat still full?" (the frame dims: pause and think). Every video also ends on a question.
    prompt: str | None = Field(default=None, pattern=r"^(ask|pause):.{3,110}$")

    @field_validator("say")
    @classmethod
    def plain(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v or QUOTES.search(v):
            raise ValueError(f"line must be plain text without quote marks (speech is its own line): {v[:60]!r}")
        return v

    @field_validator("action")
    @classmethod
    def actions(cls, v: dict[str, str]) -> dict[str, str]:
        bad = [a for a in v.values() if not ACTION_RX.match(a)]
        if bad:
            raise ValueError(f"unknown action {bad}; use one of {', '.join(ACTIONS)} (walk/run may add :x)")
        return v

    def people(self) -> set[str]:
        return ({self.by} - {"narrator"}) | ({self.to} - {None}) | set(self.actors) | set(self.emotion) | set(self.action)

    def staged(self) -> set[str]:  # ids this line brings on, takes off, moves or hands around
        targets = {a.split(":")[1] for a in self.action.values() if a.split(":")[0] in PROP_ACTIONS and ":" in a}
        return {e.split(":")[0] for e in self.enter + self.exit} | set(self.move) | targets


class GospelLine(Line):
    verse: str | None = None  # the scripture this line tells or quotes, e.g. "Luke 15:20"


class ZenLine(Line):
    pause: float = Field(default=0, ge=0, le=4)  # silence after the line, to let it land (seconds)
    teaching: bool = False  # a saying to hold on screen as a quote card


class LoreLine(Line):
    balloon: Literal["speech", "shout", "whisper", "thought"] | None = None  # default: the speaker's own, or by delivery
    sfx: str | None = Field(default=None, max_length=14)  # a sound effect lettered into the panel ("KRAKOOM!")
    focus: bool = False  # comic focus lines behind a moment of shock


class Scene(Strict):
    place: str  # assets/backgrounds/<place>
    sky: Literal[SKIES] = "day"  # type: ignore[valid-type]
    fx: list[Literal[FX]] = Field(default_factory=list)  # type: ignore[valid-type]
    era: Literal["victorian", "prague"] | None = None  # period dress for the crowd
    cast: list[CastMember] = Field(default_factory=list)
    props: list[Prop] = Field(default_factory=list)
    lines: list[Line] = Field(min_length=1)

    def prop_ids(self) -> list[str]:
        seen: dict[str, int] = {}
        out = []
        for p in self.props:
            seen[p.art] = seen.get(p.art, 0) + 1
            out.append(p.id or (p.art if seen[p.art] == 1 else f"{p.art}{seen[p.art]}"))
        return out

    @field_validator("place")
    @classmethod
    def place_exists(cls, v: str) -> str:
        if not (ASSETS / "backgrounds" / v / "bg_far.svg").exists():
            raise ValueError(f"no backdrop assets/backgrounds/{v}")
        return v


class Chapter(Strict):
    title: str
    ref: str = ""  # subtitle under the chapter title (a scripture reference, a source)
    scenes: list[Scene] = Field(min_length=1)


class Script(Strict):
    format: str
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    title: str
    channel: Literal["jesus", "osho", "lore"]
    order: int = 0  # place in the channel's queue (generate.py)
    logline: str  # the video in one or two sentences
    style: str  # the genre's animation style (fixed per format)
    characters: dict[str, Character]
    chapters: list[Chapter] = Field(min_length=1)

    @model_validator(mode="after")
    def consistent(self) -> "Script":
        genre = CHANNELS[self.channel]
        if self.format != f"{genre}/1":
            raise ValueError(f"channel {self.channel} uses format {genre}/1, not {self.format}")
        if self.style != STYLES[genre]:
            raise ValueError(f"style must be {STYLES[genre]!r}")
        errs = []
        names = {cid: [c.name.split()[0]] + c.aliases for cid, c in self.characters.items()}
        for ci, ch in enumerate(self.chapters, 1):
            for si, sc in enumerate(ch.scenes, 1):
                here = {m.who for m in sc.cast}
                where = f"chapter {ci} scene {si}"
                errs += [f"{where}: cast '{w}' is not in characters" for w in here - set(self.characters) - {"crowd"}]
                pids = sc.prop_ids()
                arts = {p.art for p in sc.props}
                errs += [f"{where}: two props are called {d!r}" for d in {i for i in pids if pids.count(i) > 1}]
                used = set().union(*(ln.people() | ln.staged() for ln in sc.lines))
                errs += [f"{where}: {w} is in the cast but no line uses them (they would stand idle)"
                         for w in here - used - {"crowd"}]
                art_of = dict(zip(pids, (p.art for p in sc.props)))
                cast = {cid: names[cid] for cid in here - {"crowd"}}
                holder: dict[str, str | None] = {}  # prop id -> who has it in hand, line by line
                for li, ln in enumerate(sc.lines, 1):
                    handled = {e.split(":")[0] for e in ln.enter + ln.exit} | set(ln.move)
                    for who, a in ln.action.items():
                        verb, _, tgt = a.partition(":")
                        if verb in PROP_ACTIONS:
                            handled.add(tgt)
                            holder[tgt] = None if verb == "drop" else ln.to if verb == "give" else who
                    if HANDLE.search(ln.say):  # the words handle a thing in the scene: the staging must too
                        for rx, need in DEMANDS.items():
                            ids = [p for p in pids if art_of[p] in need]
                            if not ids or need & set(ln.offscreen) or not re.search(rf"\b({rx})\b", ln.say, re.I) or handled & set(ids):
                                continue
                            hands = {holder[p] for p in ids if holder.get(p)}
                            if not hands & ln.people():
                                errs.append(f"{where} line {li}: the words handle the {rx.split('|')[0]} but no action does "
                                            f"(hold/give/drop/shoulder it{', it is in ' + '/'.join(sorted(hands)) + ' hands' if hands else ''}; "
                                            f"or list it in offscreen) ({ln.say[:50]!r})")
                    verbs: dict[str, list] = {}
                    for who, verb, ok in acted_by(ln.say, cast, ln.actors, ln.by):
                        verbs.setdefault(who, []).append((verb.lower(), ok))
                    for who, vs in verbs.items():  # one action a line: any one of the verbs they are given will do
                        did = {ln.action.get(who, "").split(":")[0], ln.move.get(who, "").split(":")[0]}  # an action or a move
                        if who not in ln.offscreen and not any(did & ok for _, ok in vs):
                            errs.append(f"{where} line {li}: the words say {who} {'/'.join(v for v, _ in vs)} but their action is "
                                        f"{ln.action.get(who) or 'none'} (use one of {'/'.join(sorted(set().union(*(ok for _, ok in vs))))}) "
                                        f"({ln.say[:50]!r})")
                    for e, kind in [(e, "enter") for e in ln.enter] + [(e, "exit") for e in ln.exit]:
                        who, _, how = e.partition(":")
                        sort = "person" if who in here else "prop" if who in pids else None
                        table = ENTERS if kind == "enter" else EXITS
                        if sort is None or (how and how not in table[sort]):
                            errs.append(f"{where} line {li}: {kind} {e!r} (not in the scene, or not one of {table.get(sort, ())})")
                    for who, m in ln.move.items():
                        if who not in here | set(pids) or not re.fullmatch(r"(walk|run|fly|lift):-?\d+|hop", m):
                            errs.append(f"{where} line {li}: move {who}={m!r} (scene id + walk:x / run:x / fly:x / lift:x / hop)")
                    for who, a in ln.action.items():
                        verb, _, tgt = a.partition(":")
                        if verb in PROP_ACTIONS and tgt not in pids:
                            errs.append(f"{where} line {li}: {who} {verb} needs a prop of this scene ({a!r})")
                        if verb == "give" and not ln.to:
                            errs.append(f"{where} line {li}: give needs the line's `to`")
                    for rx, need in DEMANDS.items():  # the words name a thing: it must be in the scene
                        if re.search(rf"\b({rx})\b", ln.say, re.I) and not (need & arts) and not (need & set(ln.offscreen)):
                            errs.append(f"{where} line {li}: names {rx.split('|')[0]} but no {'/'.join(sorted(need))} prop "
                                        f"(add it, or list it in offscreen) ({ln.say[:50]!r})")
                    missing = ln.people() - here
                    if missing:
                        errs.append(f"{where} line {li}: {sorted(missing)} not in the scene's cast ({ln.say[:50]!r})")
                    if ln.by == "narrator":  # someone the narration names must be on screen (or marked offscreen)
                        for cid, words in names.items():
                            if cid not in here and cid not in ln.offscreen and any(re.search(rf"\b{re.escape(w)}\b", ln.say) for w in words):
                                errs.append(f"{where} line {li}: names {cid} who is not drawn (add to cast or offscreen)")
        if errs:
            raise ValueError("\n" + "\n".join(errs))
        return self


def _genre(base: str, line: type, char: type) -> type:
    """A genre's Script: its own character and line fields throughout."""
    scene = type(f"{base}Scene", (Scene,), {"__annotations__": {"lines": list[line]}, "lines": Field(min_length=1)})
    chapter = type(f"{base}Chapter", (Chapter,), {"__annotations__": {"scenes": list[scene]}, "scenes": Field(min_length=1)})
    return type(f"{base}Script", (Script,), {"__annotations__": {"characters": dict[str, char], "chapters": list[chapter]},
                                             "chapters": Field(min_length=1)})


FORMATS = {"gospel/1": _genre("Gospel", GospelLine, GospelCharacter), "zen/1": _genre("Zen", ZenLine, ZenCharacter),
           "lore/1": _genre("Lore", LoreLine, LoreCharacter)}


def load(video: str, root: Path = ROOT) -> Script:
    """videos/<video>/script.json, validated against its genre's format."""
    data = json.loads((root / "videos" / video / "script.json").read_text(encoding="utf-8"))
    model = FORMATS.get(data.get("format"))
    if model is None:
        raise ValueError(f"{video}: format must be one of {', '.join(FORMATS)}")
    s = model.model_validate(data)
    if s.id != video:
        raise ValueError(f"{video}: script id is {s.id!r}")
    return s


def beats(s: Script) -> list[dict]:
    """The script flattened: one beat per scene, with each line's word range in the joined narration ("say", where
    spoken lines are quoted for the captions)."""
    out = []
    for ci, ch in enumerate(s.chapters):
        for si, sc in enumerate(ch.scenes):
            lines, words = [], 0
            for ln in sc.lines:
                n = len(ln.say.split())
                lines.append({**ln.model_dump(), "w0": words, "w1": words + n - 1,
                              "art": s.characters[ln.by].art if ln.by != "narrator" else None})
                words += n
            say = " ".join(ln.say if ln.by == "narrator" else f'"{ln.say}"' for ln in sc.lines)
            out.append({"chapter": ci, "beat": si, "say": say, "lines": lines, "place": sc.place, "sky": sc.sky,
                        "fx": list(sc.fx), "era": sc.era, "cast": [m.model_dump() for m in sc.cast],
                        "props": [{**p.model_dump(), "id": pid} for p, pid in zip(sc.props, sc.prop_ids())]})
    return out


def minutes(s: Script) -> float:
    lines = [ln for ch in s.chapters for sc in ch.scenes for ln in sc.lines]
    words = sum(len(ln.say.split()) for ln in lines)
    pauses = sum(getattr(ln, "pause", 0) for ln in lines) + 0.12 * len(lines) + 0.45 * sum(len(ch.scenes) for ch in s.chapters) + 1.6 * len(s.chapters)
    return words / WPM + pauses / 60


def main(argv: list[str]) -> int:
    bad = 0
    for video in argv:
        try:
            s = load(video)
        except (ValueError, OSError) as e:
            print(f"{video}: INVALID {e}")
            bad += 1
            continue
        n = sum(len(sc.lines) for ch in s.chapters for sc in ch.scenes)
        words = sum(len(ln.say.split()) for ch in s.chapters for sc in ch.scenes for ln in sc.lines)
        print(f"{video}: {s.format}, {len(s.characters)} characters, {len(s.chapters)} chapters, "
              f"{sum(len(ch.scenes) for ch in s.chapters)} scenes, {n} lines, {words} words, ~{minutes(s):.1f} min")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
