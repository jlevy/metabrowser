"""Assemble the website feature excerpts and walkthrough with FFmpeg and cwebp.

Declarative clip definitions live in ``website/clips.yml``. Vidtk master takes under
``--masters`` resolve cuts by step and chapter anchors against each take's
``track.jsonl``; browser captures from ``explorations/gui-demo/website/capture.mjs``
under ``--captures`` resolve cuts and poster frames via semantic marks in
``marks.json``. Use ``--check`` to validate tools, sources, and anchors before encoding.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from bisect import bisect_right
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Literal, cast

import yaml

DEFAULT_MANIFEST = Path(__file__).resolve().with_name("clips.yml")
REQUIRED_TOOLS: tuple[str, ...] = ("ffmpeg", "cwebp")
type AnchorPoint = Literal["begin", "settled", "end"]


@dataclass(frozen=True)
class StepRecord:
    """One recorded step in a vidtk ``track.jsonl`` timeline."""

    index: int
    chapter: str | None
    verb: str
    argument: str
    begin: float
    end: float
    settled: float | None = None


@dataclass(frozen=True)
class TakeTrack:
    """Parsed frame timeline, chapters, and steps for a vidtk ``.take`` directory."""

    directory: Path
    times: tuple[float, ...]
    files: tuple[Path, ...]
    steps: tuple[StepRecord, ...]
    chapters: dict[str, int]


@dataclass(frozen=True)
class CaptureTrack:
    """Parsed metadata and named marks for a ``capture.mjs`` PNG sequence."""

    directory: Path
    fps: int
    frame_count: int
    marks: dict[str, int]


@dataclass(frozen=True)
class TakeAnchor:
    """Step- or chapter-relative anchor into a vidtk take's ``track.jsonl``."""

    chapter: str | None = None
    in_chapter: str | None = None
    verb: str | None = None
    target: str | None = None
    at: AnchorPoint | None = None
    offset: float = 0.0


@dataclass(frozen=True)
class CaptureAnchor:
    """Named mark or seconds anchor into a ``capture.mjs`` PNG sequence."""

    mark: str | None = None
    seconds: float | None = None
    offset: float = 0.0


@dataclass(frozen=True)
class CutSpec:
    """One source segment contributing frames to an assembled film."""

    source: str
    start: TakeAnchor | CaptureAnchor
    stop: TakeAnchor | CaptureAnchor | None = None
    duration: float | None = None
    rate: float = 1.0


@dataclass(frozen=True)
class PosterSpec:
    """How to choose the WebP still frame from a finished clip."""

    mark: str | None = None
    seconds: float | None = None
    cut: int | None = None
    at: Literal["begin", "end"] = "begin"
    offset: float = 0.0


@dataclass(frozen=True)
class FilmSpec:
    """A standalone website film (with poster) or walkthrough-only extra."""

    name: str
    cuts: tuple[CutSpec, ...]
    poster: PosterSpec | None = None
    filters: tuple[str, ...] = ()


@dataclass(frozen=True)
class Manifest:
    """Complete parsed ``website/clips.yml`` specification."""

    fps: int
    width: int
    height: int
    sources: dict[str, str]
    films: dict[str, FilmSpec]
    extras: dict[str, FilmSpec]
    order: tuple[str, ...]


@dataclass(frozen=True)
class ResolvedFilm:
    """Concrete frame paths and optional poster path ready for validation or encoding."""

    spec: FilmSpec
    frames: tuple[Path, ...]
    cut_ranges: tuple[tuple[int, int], ...]
    poster_frame: Path | None


def _as_dict(raw: Any, label: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"{label} must be a mapping")
    return {str(k): v for k, v in cast(dict[object, Any], raw).items()}


def _as_list(raw: Any, label: str) -> list[Any]:
    if not isinstance(raw, list):
        raise ValueError(f"{label} must be a list")
    return list(cast(list[Any], raw))


def _as_float(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number, got {value!r}")
    return float(value)


def _parse_anchor(raw: Any, *, is_take: bool, label: str) -> TakeAnchor | CaptureAnchor:
    data = _as_dict(raw, label)
    offset = _as_float(data.get("offset", 0.0), f"{label}.offset")
    if is_take:
        allowed = {"chapter", "in_chapter", "verb", "target", "at", "offset"}
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise ValueError(f"Unknown keys in {label}: {', '.join(unknown)}")
        at_raw = data.get("at")
        if at_raw is not None and at_raw not in ("begin", "settled", "end"):
            raise ValueError(f"{label}.at must be 'begin', 'settled', or 'end', got {at_raw!r}")
        at: AnchorPoint | None = at_raw
        chapter = str(data["chapter"]) if "chapter" in data else None
        in_chapter = str(data["in_chapter"]) if "in_chapter" in data else None
        verb = str(data["verb"]) if "verb" in data else None
        target = str(data["target"]) if "target" in data else None
        if not any((chapter, in_chapter, verb, target)):
            raise ValueError(
                f"{label} must specify at least one of chapter, in_chapter, verb, or target"
            )
        return TakeAnchor(
            chapter=chapter,
            in_chapter=in_chapter,
            verb=verb,
            target=target,
            at=at,
            offset=offset,
        )
    allowed = {"mark", "seconds", "offset"}
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValueError(f"Unknown keys in {label}: {', '.join(unknown)}")
    mark = str(data["mark"]) if "mark" in data else None
    seconds = _as_float(data["seconds"], f"{label}.seconds") if "seconds" in data else None
    if (mark is None) == (seconds is None):
        raise ValueError(f"{label} must specify exactly one of 'mark' or 'seconds'")
    return CaptureAnchor(mark=mark, seconds=seconds, offset=offset)


def _parse_poster(raw: Any, label: str) -> PosterSpec:
    data = _as_dict(raw, label)
    allowed = {"mark", "seconds", "cut", "at", "offset"}
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValueError(f"Unknown keys in {label}: {', '.join(unknown)}")
    mark = str(data["mark"]) if "mark" in data else None
    seconds = _as_float(data["seconds"], f"{label}.seconds") if "seconds" in data else None
    cut_raw = data.get("cut")
    cut: int | None = None
    if cut_raw is not None:
        if isinstance(cut_raw, bool) or not isinstance(cut_raw, int) or cut_raw < 0:
            raise ValueError(f"{label}.cut must be a non-negative integer, got {cut_raw!r}")
        cut = cut_raw
    selectors = sum(x is not None for x in (mark, seconds, cut))
    if selectors != 1:
        raise ValueError(f"{label} must specify exactly one of 'mark', 'seconds', or 'cut'")
    at_raw = data.get("at", "begin")
    if at_raw not in ("begin", "end"):
        raise ValueError(f"{label}.at must be 'begin' or 'end', got {at_raw!r}")
    at: Literal["begin", "end"] = at_raw
    offset = _as_float(data.get("offset", 0.0), f"{label}.offset")
    return PosterSpec(mark=mark, seconds=seconds, cut=cut, at=at, offset=offset)


def _parse_film(name: str, raw: Any, *, sources: dict[str, str], require_poster: bool) -> FilmSpec:
    data = _as_dict(raw, f"film '{name}'")
    raw_cuts = _as_list(data.get("cuts"), f"film '{name}'.cuts")
    if not raw_cuts:
        raise ValueError(f"film '{name}' must define a non-empty 'cuts' list")
    cuts: list[CutSpec] = []
    for idx, raw_cut in enumerate(raw_cuts):
        cut_label = f"{name}.cuts[{idx}]"
        cut_data = _as_dict(raw_cut, cut_label)
        source = str(cut_data.get("source", ""))
        if not source:
            raise ValueError(f"{cut_label} must name a 'source'")
        is_take = source in sources
        start = _parse_anchor(cut_data.get("start"), is_take=is_take, label=f"{cut_label}.start")
        stop = (
            _parse_anchor(cut_data["stop"], is_take=is_take, label=f"{cut_label}.stop")
            if "stop" in cut_data
            else None
        )
        duration = (
            _as_float(cut_data["duration"], f"{cut_label}.duration")
            if "duration" in cut_data
            else None
        )
        if (stop is None) == (duration is None):
            raise ValueError(f"{cut_label} must specify exactly one of 'stop' or 'duration'")
        if duration is not None and duration <= 0:
            raise ValueError(f"{cut_label}.duration must be positive, got {duration}")
        rate = _as_float(cut_data.get("rate", 1.0), f"{cut_label}.rate")
        if rate <= 0:
            raise ValueError(f"{cut_label}.rate must be positive, got {rate}")
        cuts.append(CutSpec(source=source, start=start, stop=stop, duration=duration, rate=rate))
    poster = (
        _parse_poster(data["poster"], f"{name}.poster")
        if "poster" in data and data["poster"] is not None
        else None
    )
    if require_poster and poster is None:
        raise ValueError(f"film '{name}' must define a 'poster'")
    raw_filters = _as_list(data.get("filters", []), f"{name}.filters")
    filters: list[str] = []
    for item in raw_filters:
        if not isinstance(item, str):
            raise ValueError(f"{name}.filters must contain only FFmpeg filter strings")
        filters.append(item)
    return FilmSpec(name=name, cuts=tuple(cuts), poster=poster, filters=tuple(filters))


def load_manifest(path: Path = DEFAULT_MANIFEST) -> Manifest:
    """Load and structurally validate ``website/clips.yml``."""
    raw = _as_dict(yaml.safe_load(path.read_text(encoding="utf-8")), str(path))
    fps = raw.get("fps")
    if isinstance(fps, bool) or not isinstance(fps, int) or fps <= 0:
        raise ValueError(f"Invalid fps in {path}: {fps!r}")
    dims = _as_dict(raw.get("dimensions"), f"{path}.dimensions")
    width, height = dims.get("width"), dims.get("height")
    if (
        isinstance(width, bool)
        or isinstance(height, bool)
        or not isinstance(width, int)
        or not isinstance(height, int)
        or width <= 0
        or height <= 0
    ):
        raise ValueError(f"Invalid dimensions in {path}: {dims!r}")
    raw_sources = _as_dict(raw.get("sources", {}), f"{path}.sources")
    sources = {str(k): str(v) for k, v in raw_sources.items()}
    raw_films = _as_dict(raw.get("films"), f"{path}.films")
    films = {
        str(name): _parse_film(str(name), spec, sources=sources, require_poster=True)
        for name, spec in raw_films.items()
    }
    raw_extras = _as_dict(raw.get("extras", {}), f"{path}.extras")
    extras = {
        str(name): _parse_film(str(name), spec, sources=sources, require_poster=False)
        for name, spec in raw_extras.items()
    }
    overlap = set(films) & set(extras)
    if overlap:
        raise ValueError(f"Names appear in both films and extras: {', '.join(sorted(overlap))}")
    raw_order = _as_list(raw.get("order"), f"{path}.order")
    if not raw_order:
        raise ValueError(f"{path}.order must be a non-empty list")
    order = tuple(str(name) for name in raw_order)
    for name in order:
        if name not in films and name not in extras:
            raise ValueError(f"Walkthrough order references unknown scene '{name}'")
    return Manifest(
        fps=fps,
        width=width,
        height=height,
        sources=sources,
        films=films,
        extras=extras,
        order=order,
    )


@cache
def parse_take(directory: Path) -> TakeTrack:
    """Parse frames, chapters, steps, and settled waits from a vidtk ``track.jsonl``."""
    track_file = directory / "track.jsonl"
    if not track_file.is_file():
        raise FileNotFoundError(f"Missing vidtk track.jsonl: {track_file}")
    times: list[float] = []
    files: list[Path] = []
    step_begins: dict[int, tuple[float, str, str]] = {}
    step_ends: dict[int, float] = {}
    step_waits: dict[int, float] = {}
    step_chapters: dict[int, str] = {}
    chapters: dict[str, int] = {}
    with track_file.open(encoding="utf-8") as records:
        for line_no, record in enumerate(records, start=1):
            try:
                event: dict[str, Any] = json.loads(record)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Malformed JSON in {track_file}:{line_no}") from exc
            kind = event.get("kind")
            if kind == "frame":
                when = float(event["t"])
                name = str(event["file"])
                if (times and when < times[-1]) or Path(name).name != name:
                    raise ValueError(f"Invalid frame record in {directory}: {name}")
                times.append(when)
                files.append(directory / "frames" / name)
            elif kind == "chapter":
                step_idx = int(event["step"])
                title = str(event["title"])
                step_chapters[step_idx] = title
                chapters[title] = step_idx
            elif kind == "step":
                step_idx = int(event["step"])
                phase = event.get("phase")
                if phase == "begin":
                    step_begins[step_idx] = (
                        float(event["t"]),
                        str(event.get("verb", "")),
                        str(event.get("argument", "")),
                    )
                elif phase == "end":
                    step_ends[step_idx] = float(event["t"])
            elif kind == "wait":
                step_idx = int(event["step"])
                step_waits[step_idx] = float(event["t"])
    if not times:
        raise ValueError(f"No frames recorded in {track_file}")
    current_chapter: str | None = None
    steps: list[StepRecord] = []
    for step_idx in sorted(step_begins):
        if step_idx in step_chapters:
            current_chapter = step_chapters[step_idx]
        begin, verb, argument = step_begins[step_idx]
        end = step_ends.get(step_idx, times[-1])
        steps.append(
            StepRecord(
                index=step_idx,
                chapter=current_chapter,
                verb=verb,
                argument=argument,
                begin=begin,
                end=end,
                settled=step_waits.get(step_idx),
            )
        )
    return TakeTrack(
        directory=directory,
        times=tuple(times),
        files=tuple(files),
        steps=tuple(steps),
        chapters=chapters,
    )


@cache
def parse_capture(directory: Path, default_fps: int) -> CaptureTrack:
    """Parse ``marks.json`` (when present) and frame count for a ``capture.mjs`` folder."""
    if not directory.is_dir():
        raise FileNotFoundError(f"Missing capture directory: {directory}")
    marks_file = directory / "marks.json"
    if marks_file.is_file():
        data = _as_dict(json.loads(marks_file.read_text(encoding="utf-8")), str(marks_file))
        fps = int(data.get("fps", default_fps))
        frame_count = int(data["frames"])
        raw_marks = _as_dict(data.get("marks", {}), f"{marks_file}.marks")
        marks = {str(k): int(v) for k, v in raw_marks.items()}
        return CaptureTrack(directory=directory, fps=fps, frame_count=frame_count, marks=marks)
    pngs = sorted(directory.glob("*.png"))
    if not pngs:
        raise FileNotFoundError(f"No PNG frames found in capture directory: {directory}")
    return CaptureTrack(
        directory=directory,
        fps=default_fps,
        frame_count=len(pngs),
        marks={"start": 0, "end": len(pngs)},
    )


def resolve_take_anchor(
    track: TakeTrack, anchor: TakeAnchor, *, default_at: AnchorPoint, label: str
) -> float:
    """Resolve a declarative step/chapter anchor to a timestamp in ``track``."""
    candidates = list(track.steps)
    if anchor.chapter is not None:
        if anchor.chapter not in track.chapters:
            available = ", ".join(sorted(track.chapters)) or "(none)"
            raise ValueError(
                f"{label}: chapter {anchor.chapter!r} not found in {track.directory.name}; "
                f"available chapters: {available}"
            )
        target_step = track.chapters[anchor.chapter]
        candidates = [step for step in candidates if step.index == target_step]
    if anchor.in_chapter is not None:
        if anchor.in_chapter not in track.chapters:
            available = ", ".join(sorted(track.chapters)) or "(none)"
            raise ValueError(
                f"{label}: in_chapter {anchor.in_chapter!r} not found in {track.directory.name}; "
                f"available chapters: {available}"
            )
        candidates = [step for step in candidates if step.chapter == anchor.in_chapter]
    if anchor.verb is not None:
        candidates = [step for step in candidates if step.verb == anchor.verb]
    if anchor.target is not None:
        candidates = [step for step in candidates if anchor.target in step.argument]

    if not candidates:
        available_steps = "; ".join(
            f"[{s.chapter or '-'}] {s.verb}({s.argument})" for s in track.steps
        )
        raise ValueError(
            f"{label}: anchor {anchor!r} matched 0 steps in {track.directory.name}. "
            f"Steps: {available_steps}"
        )
    if len(candidates) > 1:
        matched = "; ".join(
            f"step {s.index} [{s.chapter or '-'}] {s.verb}({s.argument})" for s in candidates
        )
        raise ValueError(
            f"{label}: anchor {anchor!r} is ambiguous in {track.directory.name} "
            f"({len(candidates)} matches: {matched})"
        )
    step = candidates[0]
    point = anchor.at or default_at
    if point == "begin":
        base_t = step.begin
    elif point == "end":
        base_t = step.end
    else:
        if step.settled is None:
            raise ValueError(
                f"{label}: step {step.index} ({step.verb} {step.argument!r}) in "
                f"{track.directory.name} has no 'wait' event for at='settled'"
            )
        base_t = step.settled
    resolved = base_t + anchor.offset
    if resolved < track.times[0] or resolved > track.times[-1]:
        raise ValueError(
            f"{label}: resolved time {resolved:.3f}s is outside {track.directory.name} "
            f"frame span [{track.times[0]:.3f}s, {track.times[-1]:.3f}s]"
        )
    return resolved


def resolve_capture_anchor(track: CaptureTrack, anchor: CaptureAnchor, *, label: str) -> float:
    """Resolve a mark or seconds anchor to a frame index (float) in a capture folder."""
    if anchor.mark is not None:
        if anchor.mark not in track.marks:
            available = ", ".join(sorted(track.marks)) or "(none)"
            raise ValueError(
                f"{label}: mark {anchor.mark!r} not found in {track.directory}; "
                f"available marks: {available}"
            )
        base = float(track.marks[anchor.mark])
    else:
        assert anchor.seconds is not None
        base = anchor.seconds * track.fps
    resolved = base + anchor.offset * track.fps
    if resolved < 0 or resolved > track.frame_count:
        raise ValueError(
            f"{label}: resolved frame {resolved:.1f} outside {track.directory} "
            f"range [0, {track.frame_count}]"
        )
    return resolved


def resolve_film(
    manifest: Manifest,
    spec: FilmSpec,
    *,
    masters: Path,
    captures: Path,
    posters_only: bool = False,
) -> ResolvedFilm:
    """Resolve all cuts and the optional poster frame for one film specification."""
    if (
        posters_only
        and spec.poster is not None
        and spec.poster.mark is not None
        and spec.cuts[0].source not in manifest.sources
    ):
        cap = parse_capture(captures / spec.cuts[0].source, manifest.fps)
        poster_frame = _resolve_poster_frame(manifest, spec, [], [], {spec.cuts[0].source: cap})
        if not poster_frame.is_file():
            raise FileNotFoundError(f"{spec.name}: missing poster frame {poster_frame}")
        return ResolvedFilm(
            spec=spec,
            frames=(poster_frame,),
            cut_ranges=((0, 1),),
            poster_frame=poster_frame,
        )
    all_frames: list[Path] = []
    cut_ranges: list[tuple[int, int]] = []
    capture_tracks: dict[str, CaptureTrack] = {}
    for idx, cut in enumerate(spec.cuts):
        label = f"{spec.name}.cuts[{idx}]"
        range_start = len(all_frames)
        if cut.source in manifest.sources:
            assert isinstance(cut.start, TakeAnchor)
            take = parse_take(masters / manifest.sources[cut.source])
            start_t = resolve_take_anchor(
                take, cut.start, default_at="begin", label=f"{label}.start"
            )
            if cut.stop is not None:
                assert isinstance(cut.stop, TakeAnchor)
                stop_t = resolve_take_anchor(
                    take, cut.stop, default_at="end", label=f"{label}.stop"
                )
            else:
                assert cut.duration is not None
                stop_t = start_t + cut.duration
                if stop_t > take.times[-1]:
                    raise ValueError(
                        f"{label}: start {start_t:.3f}s + duration {cut.duration:.3f}s "
                        f"exceeds {take.directory.name} end {take.times[-1]:.3f}s"
                    )
            if stop_t <= start_t:
                raise ValueError(
                    f"{label}: resolved stop {stop_t:.3f}s must be after start {start_t:.3f}s"
                )
            count = max(1, round((stop_t - start_t) * manifest.fps / cut.rate))
            for i in range(count):
                sample_t = start_t + i * cut.rate / manifest.fps
                frame_idx = max(0, bisect_right(take.times, sample_t) - 1)
                all_frames.append(take.files[frame_idx])
        else:
            assert isinstance(cut.start, CaptureAnchor)
            cap = parse_capture(captures / cut.source, manifest.fps)
            capture_tracks[cut.source] = cap
            start_f = resolve_capture_anchor(cap, cut.start, label=f"{label}.start")
            if cut.stop is not None:
                assert isinstance(cut.stop, CaptureAnchor)
                stop_f = resolve_capture_anchor(cap, cut.stop, label=f"{label}.stop")
            else:
                assert cut.duration is not None
                stop_f = start_f + cut.duration * cap.fps
                if stop_f > cap.frame_count:
                    raise ValueError(
                        f"{label}: start frame {start_f:.1f} + duration {cut.duration:.2f}s "
                        f"exceeds {cap.directory} frame count {cap.frame_count}"
                    )
            if stop_f <= start_f:
                raise ValueError(
                    f"{label}: resolved stop frame {stop_f:.1f} must exceed start {start_f:.1f}"
                )
            count = max(1, round((stop_f - start_f) / cut.rate))
            for i in range(count):
                frame_no = min(cap.frame_count - 1, round(start_f + i * cut.rate))
                all_frames.append(cap.directory / f"{frame_no:04d}.png")
        cut_ranges.append((range_start, len(all_frames)))

    missing = [
        path for path in dict.fromkeys(all_frames) if not path.is_file() or path.stat().st_size == 0
    ]
    if missing:
        sample = ", ".join(str(p) for p in missing[:3])
        raise FileNotFoundError(
            f"{spec.name}: {len(missing)} missing or empty frame file(s), first: {sample}"
        )
    suffixes = {path.suffix for path in all_frames}
    if len(suffixes) != 1 or next(iter(suffixes)) not in (".jpg", ".png"):
        raise ValueError(f"{spec.name}: unsupported or mixed frame formats {sorted(suffixes)}")

    poster_frame: Path | None = None
    if spec.poster is not None:
        poster_frame = _resolve_poster_frame(manifest, spec, all_frames, cut_ranges, capture_tracks)
        if not poster_frame.is_file() or poster_frame.stat().st_size == 0:
            raise FileNotFoundError(f"{spec.name}: missing or empty poster frame {poster_frame}")

    return ResolvedFilm(
        spec=spec,
        frames=tuple(all_frames),
        cut_ranges=tuple(cut_ranges),
        poster_frame=poster_frame,
    )


def _resolve_poster_frame(
    manifest: Manifest,
    spec: FilmSpec,
    all_frames: list[Path],
    cut_ranges: list[tuple[int, int]],
    capture_tracks: dict[str, CaptureTrack],
) -> Path:
    assert spec.poster is not None
    p = spec.poster
    if p.mark is not None:
        first_source = spec.cuts[0].source
        if first_source not in capture_tracks:
            raise ValueError(
                f"{spec.name}.poster: mark {p.mark!r} requires a capture source, "
                f"but cut[0] uses vidtk take {first_source!r}"
            )
        cap = capture_tracks[first_source]
        if p.mark not in cap.marks:
            available = ", ".join(sorted(cap.marks)) or "(none)"
            raise ValueError(
                f"{spec.name}.poster: mark {p.mark!r} not in {cap.directory}/marks.json; "
                f"available: {available}"
            )
        frame_no = round(cap.marks[p.mark] + p.offset * cap.fps)
        if frame_no < 0 or frame_no >= cap.frame_count:
            raise ValueError(
                f"{spec.name}.poster: mark {p.mark!r} frame {frame_no} outside "
                f"[0, {cap.frame_count - 1}]"
            )
        return cap.directory / f"{frame_no:04d}.png"
    if p.cut is not None:
        if p.cut >= len(cut_ranges):
            raise ValueError(
                f"{spec.name}.poster: cut index {p.cut} out of range (0..{len(cut_ranges) - 1})"
            )
        start_idx, end_idx = cut_ranges[p.cut]
        base_idx = start_idx if p.at == "begin" else end_idx - 1
        idx = base_idx + round(p.offset * manifest.fps)
    else:
        assert p.seconds is not None
        idx = round((p.seconds + p.offset) * manifest.fps)
    if idx < 0 or idx >= len(all_frames):
        raise ValueError(
            f"{spec.name}.poster: resolved frame index {idx} outside [0, {len(all_frames) - 1}]"
        )
    return all_frames[idx]


def check_tools(tools: tuple[str, ...] = REQUIRED_TOOLS) -> list[str]:
    """Return missing CLI executables required for encoding and poster export."""
    return [tool for tool in tools if shutil.which(tool) is None]


def encode(resolved: ResolvedFilm, manifest: Manifest, video: Path) -> None:
    """Encode a resolved frame sequence to an H.264 MP4 sized to manifest dimensions."""
    paths = resolved.frames
    filters = [
        f"scale={manifest.width}:{manifest.height}:flags=lanczos:out_range=tv",
        "setsar=1",
        *resolved.spec.filters,
    ]
    codec = {".jpg": "mjpeg", ".png": "png"}[paths[0].suffix]
    command = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-y",
        "-threads",
        "2",
        "-f",
        "image2pipe",
        "-framerate",
        str(manifest.fps),
        "-vcodec",
        codec,
        "-i",
        "-",
        "-vf",
        ",".join(filters),
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "fast",
        "-crf",
        "18",
        "-color_range",
        "tv",
        "-pix_fmt",
        "yuv420p",
        "-g",
        "60",
        "-movflags",
        "+faststart",
        str(video),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
        assert process.stdin is not None
        previous: Path | None = None
        data = b""
        for path in paths:
            if path != previous and (previous is None or not path.samefile(previous)):
                data = path.read_bytes()
                previous = path
            process.stdin.write(data)
        process.stdin.close()
        if process.wait():
            raise RuntimeError(f"Encoding failed: {video}")


def poster(frame: Path, output: Path, *, width: int = 1600, height: int = 1094) -> None:
    """Export one WebP still resized to exact website showcase dimensions."""
    subprocess.run(
        [
            "cwebp",
            "-quiet",
            "-q",
            "90",
            "-resize",
            str(width),
            str(height),
            str(frame),
            "-o",
            str(output),
        ],
        check=True,
    )


def concat_manifest(videos: list[Path]) -> str:
    """Build an FFmpeg concat demuxer manifest using escaped literal paths."""
    lines: list[str] = []
    for video in videos:
        text = str(video)
        if "\n" in text or "\r" in text:
            raise ValueError("Newline in video path")
        escaped = str(video.resolve()).replace("'", r"'\''")
        lines.append(f"file 'file:{escaped}'\n")
    return "".join(lines)


def concatenate(videos: list[Path], output: Path) -> None:
    """Stream-copy individual showcase and extra MP4s into ``walkthrough.mp4``."""
    manifest_text = concat_manifest(videos)
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            "pipe:0",
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(output),
        ],
        input=manifest_text.encode(),
        check=True,
    )


@contextmanager
def delivery(path: Path) -> Generator[Path, None, None]:
    """Atomic file delivery so a concurrent preview build never reads a partial write."""
    with TemporaryDirectory(dir=path.parent) as directory:
        pending = Path(directory) / path.name
        yield pending
        pending.replace(path)


def preflight(
    manifest: Manifest,
    names: list[str],
    *,
    masters: Path,
    captures: Path,
    posters_only: bool,
) -> tuple[dict[str, ResolvedFilm], list[str]]:
    """Validate tools, sources, anchors, and frame files without encoding anything."""
    errors: list[str] = []
    tools = ("cwebp",) if posters_only else REQUIRED_TOOLS
    missing_tools = check_tools(tools)
    if missing_tools:
        errors.append(f"Missing required tool(s) on PATH: {', '.join(missing_tools)}")

    resolved: dict[str, ResolvedFilm] = {}
    targets = [name for name in names if name != "walkthrough"]
    if "walkthrough" in names and not posters_only:
        for scene in manifest.order:
            if scene not in targets:
                targets.append(scene)
    for name in targets:
        if posters_only and name not in manifest.films:
            continue
        spec = manifest.films.get(name) or manifest.extras[name]
        try:
            resolved[name] = resolve_film(
                manifest,
                spec,
                masters=masters,
                captures=captures,
                posters_only=posters_only,
            )
        except (FileNotFoundError, ValueError) as exc:
            errors.append(str(exc))
    return resolved, errors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help="Path to declarative clips manifest (defaults to website/clips.yml).",
    )
    parser.add_argument("--masters", type=Path, required=True)
    parser.add_argument("--captures", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--posters-only", action="store_true", help="Only export WebP posters.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Preflight tools, sources, and step anchors without encoding.",
    )
    parser.add_argument(
        "films", nargs="*", metavar="FILM", help="Names to render. Defaults to all."
    )
    args = parser.parse_args()
    if not args.check and args.output is None:
        parser.error("--output is required unless --check is passed")

    manifest = load_manifest(args.manifest)
    default_names = list(manifest.films) if args.posters_only else [*manifest.order, "walkthrough"]
    names: list[str] = args.films or default_names
    valid_names = set(manifest.films) | set(manifest.extras) | {"walkthrough"}
    for name in names:
        if name not in valid_names:
            parser.error(f"Unknown film: {name} (valid: {', '.join(sorted(valid_names))})")
        if args.posters_only and name not in manifest.films:
            parser.error(f"No poster for {name}")

    resolved, errors = preflight(
        manifest,
        names,
        masters=args.masters,
        captures=args.captures,
        posters_only=args.posters_only,
    )
    if errors:
        for err in errors:
            print(f"error: {err}", file=sys.stderr)
        sys.exit(1)

    if args.check:
        for name, item in resolved.items():
            duration = len(item.frames) / manifest.fps
            still = f", poster={item.poster_frame.name}" if item.poster_frame else ""
            print(f"ok {name}: {len(item.frames)} frames ({duration:.2f}s{still})")
        if "walkthrough" in names and not args.posters_only:
            total = sum(len(resolved[s].frames) for s in manifest.order) / manifest.fps
            print(f"ok walkthrough: {len(manifest.order)} scenes ({total:.2f}s)")
        return

    assert args.output is not None
    output: Path = args.output.resolve()
    extras = output.parent / "extras"
    output.mkdir(parents=True, exist_ok=True)
    if not args.posters_only:
        extras.mkdir(exist_ok=True)

    # Encode requested scenes first, plus any missing walkthrough components,
    # before concatenating walkthrough.mp4 so CLI ordering never races.
    scene_queue = [name for name in names if name != "walkthrough"]
    if "walkthrough" in names and not args.posters_only:
        for scene in manifest.order:
            target = (extras if scene in manifest.extras else output) / f"{scene}.mp4"
            if scene not in scene_queue and not target.is_file():
                scene_queue.append(scene)

    for name in scene_queue:
        item = resolved[name]
        is_extra = name in manifest.extras
        video = (extras if is_extra else output) / f"{name}.mp4"
        if item.poster_frame is not None:
            with delivery(video.with_suffix(".webp")) as pending:
                poster(
                    item.poster_frame,
                    pending,
                    width=manifest.width,
                    height=manifest.height,
                )
        if args.posters_only:
            continue
        with delivery(video) as pending:
            encode(item, manifest, pending)
        print(
            f"{video.name}: {len(item.frames) / manifest.fps:.2f}s, {video.stat().st_size:,} bytes",
            flush=True,
        )

    if "walkthrough" in names and not args.posters_only:
        videos = [
            (extras if scene in manifest.extras else output) / f"{scene}.mp4"
            for scene in manifest.order
        ]
        with delivery(output / "walkthrough.mp4") as pending:
            concatenate(videos, pending)
        size = (output / "walkthrough.mp4").stat().st_size
        print(f"walkthrough.mp4: {len(videos)} scenes, {size:,} bytes", flush=True)


if __name__ == "__main__":
    main()
