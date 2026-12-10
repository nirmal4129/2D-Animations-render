from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

Easing = Literal["linear", "easeInOutCubic", "easeOutBack", "spring"]
from script_schema import EMOTIONS  # noqa: E402  (the feelings a script can give a character)

Expression = Literal[EMOTIONS]  # type: ignore[valid-type]
Sky = Literal["dawn", "day", "dusk", "night", "storm"]
Fx = Literal["rays", "sparkle", "rain", "lightning", "dove", "mist", "ripples", "fireflies", "petals"]
Joint = Literal["head", "torso", "arm_left", "forearm_left", "arm_right", "forearm_right", "leg_left", "leg_right"]
Animation = Literal["pop", "fade", "slide_up", "wipe", "slam", "none"]


class Transform(BaseModel):
    """Stage pixels. Characters: x,y = feet. Props/text: x,y = centre."""

    x: float = 0
    y: float = 0
    scale: float = Field(default=1, gt=0)
    rotation: float = 0


class Camera(BaseModel):
    x: float = 0
    y: float = 0
    zoom: float = Field(default=1, gt=0)
    easing: Easing = "easeInOutCubic"


class RigState(BaseModel):
    transform: Transform = Field(default_factory=Transform)
    expression: Expression = "neutral"
    mouth: str = "X"
    visible: bool = True


class CharacterBeat(BaseModel):
    """At `frame`, ease into this pose/transform and switch expression."""

    frame: int = Field(ge=0)
    ease: int | None = Field(default=None, ge=1)  # frames to reach this beat (default 8)
    expression: Expression | None = None
    mouth: Literal["A", "B", "C", "D", "E", "F", "G", "H", "S", "X"] | None = None  # lip shape from this frame on
    pose: dict[Joint, float] | None = None
    transform: Transform | None = None
    gait: Literal["walk", "limp", "run", "fly", "ride", "lift"] | None = None  # with a transform x: legs cycle (a prop trots) while it moves
    flip: bool | None = None  # face left (true) / right (false) from this frame on
    look: Literal[-1, 0, 1] | None = None  # eyes toward world left / camera / right from this frame on (who they attend to)


class Character(BaseModel):
    id: str
    asset: str
    rig: RigState = Field(default_factory=RigState)
    flip: bool = False
    z: float | None = None  # draw order in the world (higher = in front)
    enter_frame: int | None = None
    exit_frame: int | None = None
    animation: Animation = "slide_up"
    shadow: bool = True  # contact shadow at the feet (off for flying or perched figures)
    beats: list[CharacterBeat] = Field(default_factory=list)
    mouth_frames: list[tuple[int, Literal["A", "B", "C", "D", "E", "F", "G", "H", "S", "X"]]] = Field(default_factory=list)  # [frame, lip shape] for dialogue (also in beats)


class Prop(BaseModel):
    id: str
    asset: str
    transform: Transform = Field(default_factory=Transform)
    enter_frame: int | None = None
    exit_frame: int | None = None
    visible: bool = True
    animation: Animation = "pop"
    text: dict[str, str] = Field(default_factory=dict)  # <text id> -> replacement string
    flip: bool = False
    z: float | None = None
    beats: list[CharacterBeat] = Field(default_factory=list)  # transform beats (pose/expression ignored)
    idle: Literal["flicker", "sway", "bob", "graze"] | None = None


Treatment = Literal["action", "dialogue", "exposition", "description", "text"]  # how a line of narration is shown


class KineticText(BaseModel):
    id: str | None = None  # referenced by Shot / Line text_overlay_id (a callout for exposition or a question)
    text: str
    x: float
    y: float
    enter_frame: int
    exit_frame: int | None = None
    style: Literal["title", "subtitle", "date", "caption", "quote", "cc", "ref", "box", "balloon", "sfx", "focus", "label", "graphic"] = "title"
    graphic: Literal["year", "map", "count", "tv", "ask", "pause", "subscribe", "end"] | None = None  # style graphic: which explainer graphic (text = its words)
    speaker: str | None = None  # balloon / sfx / label: the character id it belongs to (follows them on screen)
    kind: Literal["speech", "shout", "whisper", "thought"] | None = None  # balloon shape
    fill: str | None = None  # balloon colours
    border: str | None = None
    color: str | None = None
    card: bool = False  # a full-frame chapter card behind this title (long videos)
    animation: Animation = "pop"
    words: list[int] | None = None  # start frame of each space-separated word: highlights the word being spoken


class TextOverlay(BaseModel):
    """Exposition / question / title-card text over the picture (global frames, fades 6 frames in and out)."""
    frame: int = Field(ge=0)
    text: str
    style: Literal["title", "callout", "question"] = "callout"
    duration: int = Field(default=90, gt=0)
    x: float | None = None  # centre; default: middle of the frame (title/question) or lower third (callout)
    y: float | None = None
    size: float | None = None


class Shot(BaseModel):
    """One camera set-up inside a scene (coverage): from start_frame until the next shot starts."""
    start_frame: int = Field(ge=0)
    shot: str  # establishing, tracking, close, reaction, insert, push, medium, full, pan, drift-in, drift-out
    camera: Camera
    camera_end: Camera | None = None
    camera_frames: tuple[int, int] | None = None
    subject: str | None = None
    focus: bool = False  # shallow depth of field: the backdrop softens behind the subject
    visual_treatment: Treatment | None = None  # how the line this shot covers is shown
    text_overlay_id: str | None = None  # the callout (in scene.text) that carries that line, if any


class Line(BaseModel):  # one spoken line: when it is heard and who/what must be on screen meanwhile (for QA)
    start_frame: int
    end_frame: int
    show: list[str] = Field(default_factory=list)  # character / prop ids
    say: str = ""
    visual_treatment: Treatment | None = None
    text_overlay_id: str | None = None


class Scene(BaseModel):
    id: str
    start_frame: int = Field(ge=0)
    end_frame: int = Field(gt=0)
    duration_frames: int | None = None
    background: str
    sky: Sky | None = None
    fx: list[Fx] = Field(default_factory=list)
    transition: Literal["cut", "dip"] = "cut"  # dip: fade through the theme colour into this scene
    camera: Camera = Field(default_factory=Camera)
    camera_end: Camera | None = None
    camera_frames: tuple[int, int] | None = None  # camera eases between these frames (holds before/after); default: whole scene
    shot: str | None = None  # storyboard shot type of the first shot: for QA and review
    shots: list[Shot] | None = None  # coverage: cuts within the scene (camera/camera_end above = the first shot)
    characters: list[Character] = Field(default_factory=list)
    props: list[Prop] = Field(default_factory=list)
    text: list[KineticText] = Field(default_factory=list)
    lines: list[Line] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_frame_range(self) -> "Scene":
        if self.end_frame <= self.start_frame:
            raise ValueError("Scene end_frame must be greater than start_frame")
        if self.duration_frames is not None and self.duration_frames != self.end_frame - self.start_frame:
            raise ValueError("duration_frames must equal end_frame - start_frame")
        if self.shots:
            starts = [s.start_frame for s in self.shots]
            if starts[0] != self.start_frame or starts != sorted(set(starts)) or starts[-1] >= self.end_frame:
                raise ValueError(f"Scene {self.id}: shots must start at the scene start, in order, inside the scene")
        timed = [(f"character {c.id}", c.enter_frame, c.exit_frame) for c in self.characters]
        timed += [(f"character {c.id} beat", b.frame, None) for c in self.characters for b in c.beats]
        timed += [(f"prop {p.id}", p.enter_frame, p.exit_frame) for p in self.props]
        timed += [(f"prop {p.id} beat", b.frame, None) for p in self.props for b in p.beats]
        timed += [(f"text '{t.text}'", t.enter_frame, t.exit_frame) for t in self.text]
        for label, enter, exit_ in timed:
            for frame in (enter, exit_):
                if frame is not None and not self.start_frame <= frame <= self.end_frame:
                    raise ValueError(f"Scene {self.id}: {label} frame {frame} outside [{self.start_frame}, {self.end_frame}]")
        overlays = {t.id for t in self.text if t.id}
        refs = [x.text_overlay_id for x in [*self.lines, *(self.shots or [])] if x.text_overlay_id]
        if set(refs) - overlays:
            raise ValueError(f"Scene {self.id}: text_overlay_id not in scene text: {sorted(set(refs) - overlays)}")
        ids = [c.id for c in self.characters] + [p.id for p in self.props]
        if len(ids) != len(set(ids)):
            raise ValueError(f"Scene {self.id}: duplicate character/prop ids")
        return self


class Manifest(BaseModel):
    fps: int = Field(default=30, ge=1)
    width: int = Field(default=1920, ge=1)
    height: int = Field(default=1080, ge=1)
    title: str
    theme: Literal["gospel", "zen", "lore"]  # animation style, titles, captions, transitions (engine/stage.html THEMES)
    scenes: list[Scene] = Field(min_length=1)
    text_overlays: list[TextOverlay] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_scene_order(self) -> "Manifest":
        previous_end = -1
        for scene in self.scenes:
            if scene.start_frame < previous_end:
                raise ValueError("Scenes must be in ascending, non-overlapping frame order")
            previous_end = scene.end_frame
        return self

    @model_validator(mode="after")
    def validate_assets_exist(self) -> "Manifest":
        missing = []
        for scene in self.scenes:
            missing += [f"backgrounds/{scene.background}/{layer}.svg" for layer in ("bg_far", "bg_mid", "bg_near")]
            missing += [f"characters/{c.asset}.svg" for c in scene.characters]
            missing += [f"props/{p.asset}.svg" for p in scene.props]
        missing = sorted({path for path in missing if not (ASSETS / path).is_file()})
        if missing:
            raise ValueError(f"Missing asset files: {missing}")
        return self


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python schemas/manifest_schema.py <manifest.json>", file=sys.stderr)
        return 2

    path = Path(sys.argv[1])
    try:
        manifest = Manifest.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, OSError, ValueError) as exc:
        print(f"Invalid manifest: {exc}", file=sys.stderr)
        return 1

    print(
        json.dumps(
            {
                "valid": True,
                "fps": manifest.fps,
                "total_frames": manifest.scenes[-1].end_frame,
                "duration_seconds": manifest.scenes[-1].end_frame / manifest.fps,
                "scene_count": len(manifest.scenes),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
