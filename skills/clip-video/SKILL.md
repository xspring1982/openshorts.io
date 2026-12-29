---
name: clip-video
description: Turn a long video (a local file or a YouTube link) into finished vertical clips on the user's own machine, with no LLM API key. You read the transcript and choose the moments; this repository cuts, follows the speaker and burns the captions. Use when the user wants Shorts, Reels or TikToks from a podcast, talk, interview, lecture or stream, or asks for the best moments of a video as clips.
---

# Clip a long video

You are the editor. `scripts/clip.py` does the mechanical work: transcription
with word timings, cutting, keeping the speaker in a 9:16 frame, captions. The
one thing it cannot do is decide what is worth watching. That is your job, so
spend your effort on steps 2 and 4.

Nothing is uploaded, and no Gemini or OpenAI key is needed. The script path
below is relative to this file; run it with any Python 3.

## 0. Once per machine

```bash
python3 scripts/clip.py setup     # needs uv and ffmpeg; downloads about 2 GB
```

`clip.py doctor` says what is missing. If the user does not want to install
anything, see "Without installing" at the end.

## 1. Transcribe

```bash
python3 scripts/clip.py transcribe VIDEO -o work/<short-name>
```

`VIDEO` is a file or a YouTube link. Transcription runs on the CPU
(an 18-minute talk took about 2 minutes on a recent Mac, longer on older
machines), so run it in the background and tell the user. Then read the whole `transcript.txt`; every line starts with
`[start-end]` in seconds.

## 2. Choose the moments

Read to the end before you choose. The best moment is often late, and the first
decent one is rarely it. A clip works when a stranger, with no idea who is
speaking, would stay until its last word:

- **It opens on something.** A claim, a question, a number, a conflict. Start
  at that sentence and drop the "so, yeah, I think" before it.
- **It stands alone.** If "he", "that" or "this project" points at something
  said earlier, move the start back to include it, or choose another moment.
- **It lands.** End on the answer, the punchline or the consequence, not in the
  middle of the next thought.
- **It is one idea.** 15 to 60 seconds. Two ideas are two clips.

Offer as many as the video earns. Three strong ones beat eight with filler, and
"there is only one good clip here" is a fine answer.

Show the user a shortlist: time range, title, the opening line in quotes, and
one sentence on why it works. Let them choose, unless they asked you to just do
it.

Write their choice to `work/<short-name>/picks.json`:

```json
[
  {
    "start": 73.2,
    "end": 104.8,
    "title": "Title for the post",
    "hook": "Up to 8 words shown over the first seconds",
    "description": "Caption for TikTok or Instagram",
    "score": 90,
    "reason": "Why this works"
  }
]
```

Title, hook and description are in the video's language and only promise what
the clip delivers. Take the times from the transcript lines; the script moves
them to the nearest word boundary.

## 3. Render

```bash
python3 scripts/clip.py render work/<short-name>
```

Options: `--captions default|hormozi|pill|lime|oneword|cine|clean`,
`--aspect 9:16|1:1|4:5|16:9`, `--no-hook`, `--only 1,3`
to render just some of the picks. If a pick is out of range, too long
or overlaps another, the script says which one: fix `picks.json` and run again.
Rendering again does not transcribe again.

## 4. Look before you hand over

The script prints each finished file and a `check_N.jpg` with eight frames.
Open every one of them and check that:

- the person speaking fills the frame in every one of the eight pictures. If
  not, set `framing` on that pick:
  - blurred bars above and below a small picture mean the pipeline saw a group.
    With one speaker in front of an audience, use `"framing": "follow"`;
  - if the frame drifts to somebody else, fix it in place with a number, the
    speaker's horizontal position in the source from 0 (left) to 1 (right).
    Look at a frame of the source to read it, for example `"framing": 0.62`;
- the captions are there, readable and not over a face;
- the hook fits on screen and says something true.

If a clip fails, fix it (other range, `--aspect 1:1` for wide group shots, a
shorter hook) and render that one again with `--only`. If you cannot fix it, say so and leave it out.
Then give the user the file paths with title and description.

## Limits, so you do not promise too much

- It needs speech. Music videos and silent gameplay have no transcript to
  choose from; the dashboard's Gemini mode handles those.
- YouTube may refuse downloads from servers and VPNs. Ask for the file instead
  of trying to get around it.
- Only clip videos the user owns or may reuse. Ask when it is not clear.
- It does not post anything.

## Without installing

[OpenShorts.io](https://openshorts.io/api) runs a hosted version of this
pipeline as an MCP server: YouTube link in, finished clips out. It needs a free
account and an API key, chooses the moments itself, and uses the account's
minutes. Offer it only when a local install is not possible, and say that it is
a hosted service with a monthly limit.
