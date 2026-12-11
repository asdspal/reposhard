"""Render demo/capture.json into demo/reposhard-demo.mp4.

The captured segments are real command output (scripts/record_demo.py);
this renderer types the commands into a synthetic terminal timeline and
draws frames with Pillow, then encodes with ffmpeg. Target length 60-120 s.
"""
import json
import math
import os
import subprocess
import textwrap

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W, H = 1280, 720
FPS = 10
FONT = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 22)
FONT_B = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 22)
LINE_H = 30
MARGIN = 28
COLS = 92

BG = (24, 26, 32)
FG = (210, 215, 222)
CMD_FG = (120, 220, 140)
DIM = (130, 136, 148)


def wrap(text, width=COLS):
    out = []
    for line in text.splitlines():
        if len(line) <= width:
            out.append(line)
        else:
            out.extend(textwrap.wrap(line, width, break_long_words=True, break_on_hyphens=False) or [""])
    return out


def build_timeline(segments):
    """Return a list of (time, kind, text) events. kinds: type-char, line."""
    events = []
    t = 1.0
    typed = []
    for kind, text in segments:
        if kind == "cmd":
            for ch in text:
                t += 0.055
                typed.append(ch)
                events.append((t, "typing", "".join(typed)))
            t += 0.5
            typed = []
        else:
            events.append((t, "output", text))
            t += 2.2 if len(text) > 400 else 1.4
    return events, t


def frame_at(events, now, all_lines_state):
    lines = list(all_lines_state["lines"])
    typing = ""
    for ts, kind, text in events:
        if ts > now:
            break
        if kind == "typing":
            pass
    return lines


def render():
    segments = json.load(open(os.path.join(ROOT, "demo", "capture.json")))

    # build a timeline of screen states: we model the terminal as a list of
    # lines; typing events update the last line; output events append lines.
    timeline = []  # (time, full_line_list_snapshot) — memory cheap enough
    lines = []
    t = 1.0
    timeline.append((0.0, list(lines)))
    for kind, text in segments:
        if kind == "cmd":
            current = "$ "
            for ch in text:
                current += ch
                t += 0.045
                snapshot = lines + [current]
                timeline.append((t, snapshot))
            lines.append("$ " + text)
            t += 0.45
            timeline.append((t, list(lines)))
        else:
            for ln in wrap(text):
                lines.append(ln)
            t += 0.35
            timeline.append((t, list(lines)))
            t += 1.6 if len(text) > 400 else 0.9
            timeline.append((t, list(lines)))
    total = t + 2.5
    if total < 62:
        # extend the final view so the video sits inside the 60..120 window
        total = 62.0
    print("timeline seconds:", round(total, 1), "events:", len(timeline))

    frames_dir = os.path.join(ROOT, "demo", "frames")
    os.makedirs(frames_dir, exist_ok=True)
    nframes = int(math.ceil(total * FPS))
    max_lines = (H - 2 * MARGIN) // LINE_H - 1

    def state_at(now):
        state = timeline[0][1]
        for ts, snap in timeline:
            if ts <= now:
                state = snap
            else:
                break
        return state

    header = "RepoShard demo — index a repository, then ask its graph through MCP"
    for i in range(nframes):
        now = i / FPS
        img = Image.new("RGB", (W, H), BG)
        draw = ImageDraw.Draw(img)
        draw.text((MARGIN, 8), header, font=FONT_B, fill=DIM)
        visible = state_at(now)[-max_lines:]
        y = MARGIN + 14
        for ln in visible:
            fill = CMD_FG if ln.startswith("$ ") else FG
            draw.text((MARGIN, y), ln, font=FONT, fill=fill)
            y += LINE_H
        img.save(os.path.join(frames_dir, "f%05d.png" % i))
    out = os.path.join(ROOT, "demo", "reposhard-demo.mp4")
    subprocess.run([
        "ffmpeg", "-y", "-framerate", str(FPS), "-i", os.path.join(frames_dir, "f%05d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out,
    ], check=True, capture_output=True)
    print("written", out)
    # cleanup frames
    for f in os.listdir(frames_dir):
        os.unlink(os.path.join(frames_dir, f))
    os.rmdir(frames_dir)


if __name__ == "__main__":
    render()
