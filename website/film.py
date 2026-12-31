"""Assemble the website films with FFmpeg, libx264 and cwebp.

Pass the vidtk take parent as --masters and the parent of the named PNG sequences
from explorations/gui-demo/website/capture.mjs as --captures. The walkthrough joins
the standalone clips with three extra scenes, stored beside the output directory.
"""

import argparse
import json
import shutil
import subprocess
from bisect import bisect_right
from collections.abc import Generator
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory

FPS = 30
type Cut = tuple[str, float, float] | tuple[str, float, float, float]

SOURCES: dict[str, str] = {
    "hero": "quick-macos-frame/quick.take",
    "pulse": "pulse-macos-frame/pulse-history.take",
    "review": "pulls-macos-frame/pr-review.take",
}

# Each cut gives the source, in and out times and optional playback speed.
# The poster time is relative to the finished clip.
FILMS: dict[str, tuple[float, list[Cut]]] = {
    "overview": (6.6, [("hero", 2.95, 8.4, 0.75)]),
    # Return to the first layout through the same dissolve at the loop seam.
    "treemap": (4.9, [("treemap", 0, 6.7), ("treemap", 0, 0.3)]),
    "documents": (4.25, [("document", 0, 8)]),
    "pulls": (6.5, [("pulls", 0, 9)]),
    # Start each search in the palette. Cut straight to the settled result,
    # skipping the background view change while the palette is still open.
    "search": (
        2.05,
        [
            ("hero", 19.1, 20.71, 0.7),
            ("hero", 21.65, 22.21, 0.35),
            ("hero", 41.05, 42.17, 0.7),
            ("hero", 43.15, 43.95, 0.5),
        ],
    ),
    "grouping": (5.5, [("grouping", 0, 9)]),
    "network": (4.4, [("network", 0, 7.5)]),
}
EXTRAS: dict[str, list[Cut]] = {
    "pulse": [("pulse", 2.6, 6.9), ("pulse", 7.2, 10.7)],
    # The quick take crosses the treemap and commit rows, flashing both
    # tooltips. The history take opens Git directly and scrolls the split diff.
    "commits": [("pulse", 14.55, 15.75), ("pulse", 16.65, 20.35)],
    "review": [("review", 12.5, 14.1), ("review", 15.1, 17.0), ("review", 17.45, 19.85)],
}
ORDER: tuple[str, ...] = (
    "overview",
    "treemap",
    "pulse",
    "commits",
    "documents",
    "pulls",
    "review",
    "search",
    "grouping",
    "network",
)


@cache
def track(directory: Path) -> tuple[list[float], list[Path]]:
    times: list[float] = []
    files: list[Path] = []
    with (directory / "track.jsonl").open(encoding="utf-8") as records:
        for record in records:
            event: dict[str, str | float] = json.loads(record)
            if event["kind"] == "frame":
                when = float(event["t"])
                name = str(event["file"])
                if (times and when < times[-1]) or Path(name).name != name:
                    raise ValueError(f"Invalid frame record in {directory}: {name}")
                times.append(when)
                files.append(directory / "frames" / name)
    if not files:
        raise ValueError(f"No recorded frames in {directory}")
    return times, files


def frames(masters: Path, captures: Path, cuts: list[Cut]) -> list[Path]:
    result: list[Path] = []
    for cut in cuts:
        source, start, stop = cut[0], cut[1], cut[2]
        rate = cut[3] if len(cut) == 4 else 1.0
        count = round((stop - start) * FPS / rate)
        if source in SOURCES:
            times, files = track(masters / SOURCES[source])
            if start < times[0] or stop > times[-1]:
                raise ValueError(f"Cut outside {source}: {start}–{stop}")
            result.extend(
                files[bisect_right(times, start + i * rate / FPS) - 1] for i in range(count)
            )
        else:
            directory = captures / source
            result.extend(
                directory / f"{round(start * FPS + i * rate):04d}.png" for i in range(count)
            )
    return result


def prepare(
    masters: Path, captures: Path, names: list[str], *, posters_only: bool
) -> dict[str, list[Path]]:
    """Resolve the edit before replacing any deliveries. Report every missing scene."""
    problems: list[str] = []
    for tool in ("cwebp", "ffmpeg"):
        needed = any(name in FILMS for name in names) if tool == "cwebp" else not posters_only
        if needed and not shutil.which(tool):
            problems.append(f"Missing tool on PATH: {tool}")
    planned: dict[str, list[Path]] = {}
    for name in names:
        if name == "walkthrough":
            continue
        try:
            if name in EXTRAS:
                paths = frames(masters, captures, EXTRAS[name])
            else:
                when, cuts = FILMS[name]
                paths = frames(masters, captures, cuts)
                if posters_only:
                    paths = [paths[round(when * FPS)]]
            for path in dict.fromkeys(paths):
                if path.suffix not in {".jpg", ".png"} or path.suffix != paths[0].suffix:
                    raise ValueError(f"Unsupported or mixed frame formats: {path}")
                if not path.is_file() or not path.stat().st_size:
                    raise ValueError(f"Missing or empty frame: {path}")
            planned[name] = paths
        except (OSError, ValueError, KeyError) as error:
            problems.append(f"{name}: {error}")
    if problems:
        raise ValueError("Check the recording inputs:\n" + "\n".join(problems))
    return planned


def encode(paths: list[Path], video: Path) -> None:
    # The direct app captures are all 2400×1640.
    # The app redraws the map and regroups the tree in one paint. Mix a few
    # successive stills to dissolve only the changed pixels. Stop before the
    # grouping scroll so each moving row stays sharp.
    filters = ["scale=1600:1094:flags=lanczos:out_range=tv", "setsar=1"]
    if video.stem == "treemap":
        filters.append("tmix=frames=9")
    elif video.stem == "grouping":
        filters.append("tmix=frames=6:enable='lt(t,6)'")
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
        str(FPS),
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
        data: bytes = b""
        for path in paths:
            if path != previous and (previous is None or not path.samefile(previous)):
                data = path.read_bytes()
                previous = path
            process.stdin.write(data)
        process.stdin.close()
        if process.wait():
            raise RuntimeError(f"Encoding failed: {video}")


def poster(frame: Path, output: Path) -> None:
    subprocess.run(
        ["cwebp", "-quiet", "-q", "90", "-resize", "1600", "1094", str(frame), "-o", str(output)],
        check=True,
    )


def concatenate(videos: list[Path], output: Path) -> None:
    # FFmpeg reads literal filenames, not percent-encoded file URLs.
    lines: list[str] = []
    for video in videos:
        if "\n" in str(video) or "\r" in str(video):
            raise ValueError("Newline in video path")
        path = str(video.resolve()).replace("'", r"'\''")
        lines.append(f"file 'file:{path}'\n")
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
        input="".join(lines).encode(),
        check=True,
    )


@contextmanager
def delivery(path: Path) -> Generator[Path, None, None]:
    """A concurrent preview build may read the last complete edit during a retake."""
    with TemporaryDirectory(dir=path.parent) as directory:
        pending = Path(directory) / path.name
        yield pending
        pending.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--masters", type=Path, required=True)
    parser.add_argument("--captures", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", action="store_true", help="Check inputs without writing media.")
    parser.add_argument("--posters-only", action="store_true", help="Only export WebP posters.")
    parser.add_argument(
        "films", nargs="*", metavar="FILM", help="Names to render. Defaults to all."
    )
    args = parser.parse_args()
    if not args.check and not args.output:
        parser.error("--output is required when rendering")
    default_names = list(FILMS) if args.posters_only else [*ORDER, "walkthrough"]
    names: list[str] = args.films or default_names
    for name in names:
        if name not in ORDER and name != "walkthrough":
            parser.error(f"Unknown film: {name}")
        if args.posters_only and name not in FILMS:
            parser.error(f"No poster for {name}")
    try:
        planned = prepare(args.masters, args.captures, names, posters_only=args.posters_only)
    except ValueError as error:
        parser.error(str(error))
    if args.check:
        for name, paths in planned.items():
            print(f"{name}: {len(paths)} frames ready")
        return
    output: Path = args.output.resolve()
    extras = output.parent / "extras"
    output.mkdir(parents=True, exist_ok=True)
    if not args.posters_only:
        extras.mkdir(exist_ok=True)
    for name, paths in planned.items():
        if name in EXTRAS:
            video = extras / f"{name}.mp4"
        else:
            video = output / f"{name}.mp4"
            with delivery(video.with_suffix(".webp")) as pending:
                poster(paths[0 if args.posters_only else round(FILMS[name][0] * FPS)], pending)
        if args.posters_only:
            continue
        with delivery(video) as pending:
            encode(paths, pending)
        print(f"{video.name}: {len(paths) / FPS:.2f}s, {video.stat().st_size:,} bytes", flush=True)
    if "walkthrough" in names:
        videos = [(extras if scene in EXTRAS else output) / f"{scene}.mp4" for scene in ORDER]
        with delivery(output / "walkthrough.mp4") as pending:
            concatenate(videos, pending)


if __name__ == "__main__":
    main()
