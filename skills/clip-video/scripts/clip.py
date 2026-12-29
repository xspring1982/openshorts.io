#!/usr/bin/env python3
"""Clip a long video without an LLM API key: the agent that runs this script
reads the transcript and picks the moments; this repository's pipeline does
the rest on your machine.

  clip.py setup                      install the pipeline into .venv (once)
  clip.py doctor                     say what is missing
  clip.py transcribe VIDEO -o DIR    VIDEO is a file or a YouTube link
  clip.py render DIR                 cut, reframe and caption DIR/picks.json

DIR/picks.json, written by the agent:
  [{"start": 73.2, "end": 104.8, "title": "...", "hook": "...",
    "score": 90, "reason": "..."}]
Times are seconds in the source video. See ../SKILL.md.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
VENV_PY = REPO / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
FFBIN = REPO / ".venv" / "ffbin"
MIN_S, MAX_S = 10.0, 90.0


def die(msg):
    sys.exit(f"error: {msg}")


# --- pure helpers (tests/test_fork_clip_skill.py) -------------------------

def words_of(transcript):
    """[{'w','s','e'}] for the whole video, in order."""
    return [{"w": w["word"], "s": float(w["start"]), "e": float(w["end"])}
            for seg in transcript.get("segments", []) for w in seg.get("words") or []]


def readable(transcript, pause=0.7, longest=14.0):
    """The transcript as short lines with start and end seconds, broken at
    pauses, so an agent can pick ranges from it directly."""
    lines, cur = [], []

    def flush():
        if cur:
            text = "".join(w["w"] for w in cur).strip()
            lines.append(f"[{cur[0]['s']:.1f}-{cur[-1]['e']:.1f}] {text}")
            cur.clear()

    for w in words_of(transcript):
        if cur and (w["s"] - cur[-1]["e"] > pause or w["e"] - cur[0]["s"] > longest):
            flush()
        cur.append(w)
    flush()
    return "\n".join(lines)


def check_picks(picks, duration, min_s=MIN_S, max_s=MAX_S):
    """Problems an agent can fix, as sentences. Empty when the picks are fine."""
    if not isinstance(picks, list) or not picks:
        return ["picks.json must be a non-empty JSON list"]
    out, spans = [], []
    for n, p in enumerate(picks, 1):
        try:
            s, e = float(p["start"]), float(p["end"])
        except (KeyError, TypeError, ValueError):
            out.append(f"pick {n}: needs numeric start and end, in seconds")
            continue
        if not 0 <= s < e <= duration + 0.5:
            out.append(f"pick {n}: {s}-{e} is outside the video (0-{duration:.1f})")
        elif not min_s <= e - s <= max_s:
            out.append(f"pick {n}: {e - s:.1f} s long; keep it between {min_s:.0f} and {max_s:.0f}")
        for m, (s2, e2) in spans:
            if min(e, e2) - max(s, s2) > 0.25 * min(e - s, e2 - s2):
                out.append(f"pick {n} overlaps pick {m}; keep the stronger one")
        spans.append((n, (s, e)))
        want = p.get("framing", "auto")
        if want not in ("auto", "follow", "wide") and not (
                isinstance(want, float) and 0 < want < 1):
            out.append(f"pick {n}: framing is auto, follow, wide or a number between 0 and 1")
        if not str(p.get("title") or "").strip():
            out.append(f"pick {n}: needs a title")
    return out


def to_clips(picks, transcript, duration, snap):
    """picks.json in the shape main.py --clips reads, on word boundaries."""
    words, shorts = words_of(transcript), []
    for p in picks:
        s, e = snap(float(p["start"]), float(p["end"]), words, duration,
                    min_duration=MIN_S, max_duration=MAX_S + 2)
        desc = str(p.get("description") or p["title"])
        shorts.append({
            "start": s, "end": e,
            "video_title_for_youtube_short": str(p["title"]),
            "viral_hook_text": str(p.get("hook") or ""),
            "video_description_for_tiktok": desc,
            "video_description_for_instagram": desc,
            "framing": p.get("framing", "auto"),
            "predicted_score": p.get("score"),
            "reason": str(p.get("reason") or ""),
        })
    return {"shorts": shorts}


def ready_file(line):
    """{clip number: file name} from the pipeline's CLIP_READY line, which
    names the version with the hook and captions on it."""
    part = line.split(maxsplit=2)
    return {int(part[1]) + 1: part[2].strip()} if part[:1] == ["CLIP_READY"] else {}


# --- commands -------------------------------------------------------------

def has_libass(ffmpeg):
    return " ass " in subprocess.run([ffmpeg, "-hide_banner", "-filters"],
                                     capture_output=True, text=True).stdout


def own_ffmpeg_first():
    """Homebrew's ffmpeg has no libass, so captions would silently be missing;
    `setup` then puts one that has it in .venv/ffbin."""
    if (FFBIN / "ffmpeg").exists():
        os.environ["PATH"] = f"{FFBIN}{os.pathsep}{os.environ['PATH']}"


def missing():
    own_ffmpeg_first()
    out = []
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            out.append(f"{tool} is not installed")
    if shutil.which("ffmpeg") and not has_libass("ffmpeg"):
        out.append("this ffmpeg has no libass and cannot draw captions: run `clip.py setup`")
    if not VENV_PY.exists():
        out.append("the pipeline is not installed: run `clip.py setup`")
    return out


def setup(_):
    if not shutil.which("uv"):
        die("install uv first: https://docs.astral.sh/uv/")
    os.chdir(REPO)
    if not VENV_PY.exists():
        subprocess.run(["uv", "venv", "-p", "3.11", ".venv"], check=True)
    env = {**os.environ, "VIRTUAL_ENV": str(REPO / ".venv")}
    # The lock is complete, so --no-deps: nothing unpinned gets in. torch is
    # not in it because the Docker image takes it from PyTorch's own index.
    torch = [l.split("#")[0].strip() for l in Path("requirements.txt").read_text().splitlines()
             if l.startswith(("torch==", "torchvision=="))]
    subprocess.run(["uv", "pip", "install", "--no-deps", "-r", "requirements-cpu.lock", *torch],
                   check=True, env=env)
    if shutil.which("ffmpeg") and not has_libass("ffmpeg"):
        subprocess.run(["uv", "pip", "install", "imageio-ffmpeg==0.6.0"], check=True, env=env)
        exe = subprocess.run([str(VENV_PY), "-c", "import imageio_ffmpeg as i; print(i.get_ffmpeg_exe())"],
                             capture_output=True, text=True, check=True).stdout.strip()
        FFBIN.mkdir(exist_ok=True)
        (FFBIN / "ffmpeg").unlink(missing_ok=True)
        (FFBIN / "ffmpeg").symlink_to(exe)
    doctor(_)


def doctor(_):
    problems = missing()
    if problems:
        die("; ".join(problems))
    print("ready")


def in_venv():
    """Re-run this command with the pipeline's Python."""
    problems = missing()
    if problems:
        die("; ".join(problems))
    # Not resolve(): a venv's python is a link to the base interpreter.
    if Path(sys.prefix) != REPO / ".venv":
        sys.exit(subprocess.run([str(VENV_PY), str(Path(__file__).resolve()), *sys.argv[1:]]).returncode)
    sys.path.insert(0, str(REPO))


def probe_seconds(video):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", str(video)], capture_output=True, text=True)
    try:
        return float(p.stdout.strip())
    except ValueError:
        die(f"cannot read {video}")


def download(url, out):
    """yt-dlp directly, not main.download_youtube_video: that one is built for
    a server (proxy chain, and it refuses hosts that resolve to a private
    address, which is what many desktop VPN clients answer for every name)."""
    code = subprocess.run([sys.executable, "-m", "yt_dlp", "--no-playlist", "-f",
                           "bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/bv*[height<=1080]+ba/b",
                           "--merge-output-format", "mp4", "-o", str(out / "source.%(ext)s"),
                           "--", url]).returncode
    if code or not (out / "source.mp4").exists():
        die("the download failed; its message is above. Ask the user for the video file instead")
    return out / "source.mp4"


def transcribe(a):
    in_venv()
    out = Path(a.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if "://" in a.video:
        video = a.video
    else:
        video = Path(a.video).expanduser().resolve()
        if not video.is_file():
            die(f"no such file: {video}")
    if isinstance(video, str):
        video = download(video, out)
    os.chdir(REPO)
    import main
    transcript = main.transcribe_video(str(video))
    duration = probe_seconds(video)
    (out / "transcript.json").write_text(json.dumps(transcript, ensure_ascii=False))
    (out / "transcript.txt").write_text(readable(transcript) + "\n")
    (out / "source.json").write_text(json.dumps({"video": str(video), "duration": duration}))
    print(f"\nlanguage {transcript.get('language')}, {duration:.0f} s, "
          f"{len(words_of(transcript))} words\nread: {out / 'transcript.txt'}")


def sheet(clip, image):
    """Eight frames of a clip side by side, for the agent to look at."""
    step = max(probe_seconds(clip) / 8, 0.1)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(clip), "-vf",
                    f"fps=1/{step:.3f},scale=270:-2,tile=8x1", "-frames:v", "1", str(image)],
                   check=False)


def render(a):
    in_venv()
    out = Path(a.dir).resolve()
    try:
        source = json.loads((out / "source.json").read_text())
        transcript = json.loads((out / "transcript.json").read_text())
        picks = json.loads((out / "picks.json").read_text())
    except (OSError, ValueError) as e:
        die(f"{e} (run `transcribe` first, then write picks.json)")
    problems = check_picks(picks, source["duration"])
    if problems:
        die("fix picks.json:\n  " + "\n  ".join(problems))
    try:
        chosen = sorted({int(n) for n in a.only.split(",")}) if a.only else range(1, len(picks) + 1)
    except ValueError:
        die("--only takes pick numbers, for example --only 1,3")
    if not all(1 <= n <= len(picks) for n in chosen):
        die(f"--only: there are picks 1 to {len(picks)}")
    from clip_selection import snap_clip_to_words
    (out / "clips.json").write_text(json.dumps(
        to_clips([picks[n - 1] for n in chosen], transcript, source["duration"], snap_clip_to_words),
        ensure_ascii=False, indent=2))
    dest = out / "clips"
    env = {**os.environ, "AUTO_HOOK": "0" if a.no_hook else "1", "CAPTION_PRESET": a.captions,
           # The pipeline's default of 6 at once is for a GPU server.
           "CLIP_WORKERS": os.environ.get("CLIP_WORKERS", "2")}
    p = subprocess.Popen([sys.executable, "main.py", "-i", source["video"], "-o", str(dest),
                          "--clips", str(out / "clips.json"),
                          "--transcript", str(out / "transcript.json"),
                          "--aspect", a.aspect], cwd=REPO, env=env,
                         stdout=subprocess.PIPE, text=True, errors="replace")
    ready = {}
    for line in p.stdout:
        print(line, end="", flush=True)
        ready.update(ready_file(line))
    if p.wait():
        die(f"the pipeline stopped with code {p.returncode}; its last lines above say why")
    print()
    for place, n in enumerate(chosen, 1):
        if place not in ready:
            print(f"clip {n}: NOT rendered")
            continue
        final = dest / f"clip_{n}.mp4"
        shutil.copyfile(dest / ready[place], final)
        sheet(final, dest / f"check_{n}.jpg")
        print(f"clip {n}: {final}\n  look at: {dest / f'check_{n}.jpg'}")
    if len(ready) < len(chosen):
        sys.exit(1)


def cli():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup").set_defaults(run=setup)
    sub.add_parser("doctor").set_defaults(run=doctor)
    t = sub.add_parser("transcribe")
    t.add_argument("video")
    t.add_argument("-o", "--output", required=True)
    t.set_defaults(run=transcribe)
    r = sub.add_parser("render")
    r.add_argument("dir")
    r.add_argument("--captions", default="default",
                   choices=["default", "hormozi", "pill", "lime", "oneword", "cine", "clean"])
    r.add_argument("--aspect", default="9:16")
    r.add_argument("--only", help="render just these picks, for example 1,3")
    r.add_argument("--no-hook", action="store_true", help="no hook line at the start of the clip")
    r.set_defaults(run=render)
    a = p.parse_args()
    a.run(a)


if __name__ == "__main__":
    cli()
