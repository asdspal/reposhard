"""M5.8/R-014: the demo video is 60 to 120 seconds, read from the mvhd atom."""
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
VIDEO = ROOT / "demo" / "reposhard-demo.mp4"


def read_mvhd_duration(path):
    data = path.read_bytes()
    idx = data.find(b"mvhd")
    assert idx != -1, "no mvhd atom"
    version = data[idx + 4]
    if version == 1:
        timescale = struct.unpack(">I", data[idx + 24:idx + 28])[0]
        duration = struct.unpack(">Q", data[idx + 28:idx + 36])[0]
    else:
        timescale = struct.unpack(">I", data[idx + 16:idx + 20])[0]
        duration = struct.unpack(">I", data[idx + 20:idx + 24])[0]
    assert timescale, "zero timescale"
    return duration / timescale


def test_demo_video_exists_and_length():
    assert VIDEO.exists(), "demo/reposhard-demo.mp4 does not exist"
    seconds = read_mvhd_duration(VIDEO)
    assert 60 <= seconds <= 120, f"duration {seconds:.1f}s outside 60..120"
