"""Fork: the clip-video skill's helper (skills/clip-video/scripts/clip.py)."""
import importlib.util
from pathlib import Path

import pytest

from clip_selection import snap_clip_to_words

_spec = importlib.util.spec_from_file_location(
    "clip_skill", Path(__file__).parent.parent / "skills/clip-video/scripts/clip.py")
clip = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(clip)


def _transcript(n=120, gap_after=()):
    """One word every half second; an extra second of silence after some."""
    words, t = [], 0.0
    for i in range(n):
        words.append({"word": f" w{i}", "start": t, "end": t + 0.4})
        t += 0.5 + (1.0 if i in gap_after else 0)
    return {"language": "en", "segments": [{"start": 0, "end": t, "text": "", "words": words}]}


def test_readable_breaks_at_pauses_and_keeps_every_word():
    text = clip.readable(_transcript(10, gap_after=(3,)))
    first, second = text.splitlines()
    assert first == "[0.0-1.9] w0 w1 w2 w3"
    assert second.startswith("[3.0-")
    assert sum(line.count(" w") for line in text.splitlines()) == 10


def test_readable_limits_line_length():
    for line in clip.readable(_transcript(100)).splitlines():
        start, end = line[1:line.index("]")].split("-")
        assert float(end) - float(start) <= 14.0


def test_good_picks_pass():
    assert clip.check_picks([{"start": 0, "end": 20, "title": "a"},
                             {"start": 25, "end": 50, "title": "b"}], 60) == []


def test_bad_picks_are_named():
    def one(**p):
        return " ".join(clip.check_picks([{"start": 0, "end": 20, "title": "a", **p}], 60))
    assert "outside the video" in one(end=70)
    assert "outside the video" in one(start=20, end=5)
    assert "s long" in one(end=4)
    assert "needs a title" in one(title=" ")
    assert "framing is" in one(framing="left") and "framing is" in one(framing=1.4)
    assert one(framing=0.62) == "" and one(framing="follow") == ""
    assert "numeric" in one(start=None)
    assert clip.check_picks([], 60) and clip.check_picks({"shorts": []}, 60)
    assert "overlaps pick 1" in " ".join(clip.check_picks(
        [{"start": 0, "end": 30, "title": "a"}, {"start": 10, "end": 40, "title": "b"}], 60))


def test_clips_start_and_end_on_words():
    t = _transcript()
    out = clip.to_clips([{"start": 5.2, "end": 25.1, "title": "T", "hook": "H", "score": 80}],
                        t, 60.0, snap_clip_to_words)["shorts"][0]
    inside = [w for w in clip.words_of(t) if w["s"] < out["end"] and w["e"] > out["start"]]
    assert out["start"] <= inside[0]["s"] and out["end"] >= inside[-1]["e"]
    assert out["video_title_for_youtube_short"] == "T"
    assert out["viral_hook_text"] == "H"
    assert out["predicted_score"] == 80
    assert out["framing"] == "auto"


def test_ready_line_names_the_captioned_file():
    assert clip.ready_file("CLIP_READY 1 subtitled_9_my clip_2.mp4\n") == {2: "subtitled_9_my clip_2.mp4"}
    assert clip.ready_file("   ✅ Clip 2 ready: /x.mp4\n") == {}
    assert clip.ready_file("\n") == {}


def test_repo_has_what_setup_installs():
    reqs = (clip.REPO / "requirements.txt").read_text()
    assert "\ntorch==" in reqs and "\ntorchvision==" in reqs
    assert (clip.REPO / "requirements-cpu.lock").exists()


def test_framing_reaches_the_renderer():
    main = pytest.importorskip("main")
    assert main.pinned_framing({}) == {} == main.pinned_framing({"framing": "auto"})
    assert main.pinned_framing({"framing": "follow"}) == {"force_strategy": "TRACK"}
    assert main.pinned_framing({"framing": 0.62})["crop_overrides"][0] == 0.62
    assert main.pinned_framing({"framing": 7}) == {} == main.pinned_framing({"framing": True})
