"""Regression checks for the KODA opening and closing titles. Run from any directory."""
import json
import re
import subprocess
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LENGTH = Fraction("40.3")
FIRST, END, FPS, FRAMES = 156, 2160, 60, 2418
LEGACY = re.compile(r"(?:H\s*6|R\s*5)", re.IGNORECASE)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def inspect(path, revised):
    result = subprocess.run([
        "ffprobe", "-v", "error", "-show_packets", "-show_streams", "-show_format",
        "-show_chapters", "-show_data_hash", "sha256", "-show_entries",
        "packet=stream_index,pts,dts,duration,size,flags,data_hash:packet_side_data"
        ":stream:stream_tags:format:format_tags:chapter:chapter_tags", "-of", "json", str(path),
    ], capture_output=True)
    require(result.returncode == 0 and not result.stderr,
            f"{path} probe error {result.stderr.decode('utf8', 'replace')}")
    data = json.loads(result.stdout)
    fmt = data["format"]
    chapters = data["chapters"]
    require(Fraction(fmt["duration"]) == LENGTH, f"{path} file duration")
    require(len(chapters) == 11, f"{path} chapter count")
    if revised:
        for entry in [fmt, *data["streams"], *chapters]:
            title = entry.get("tags", {}).get("title", "")
            require(not LEGACY.search(title), f"{path} old revision in {title!r}")
        require(all(c.get("tags", {}).get("title", "").strip() for c in chapters),
                f"{path} missing chapter name")
    intervals = [(Fraction(c["time_base"]) * c["start"],
                  Fraction(c["time_base"]) * c["end"]) for c in chapters]
    tracks = {}
    for kind in ("audio", "video"):
        stream, = [s for s in data["streams"] if s["codec_type"] == kind]
        tb = Fraction(stream["time_base"])
        require(stream["start_pts"] == 0 and stream["duration_ts"] * tb == LENGTH,
                f"{path} {kind} start/duration")
        packets = [p for p in data["packets"] if p["stream_index"] == stream["index"]]
        require(packets and len(packets) == int(stream["nb_frames"]),
                f"{path} {kind} incomplete packet read")
        require(all(p.get("data_hash", "").startswith("SHA256:") for p in packets),
                f"{path} missing {kind} hashes")
        if kind == "audio":
            require(stream["codec_name"] == "aac" and stream["channels"] == 2
                    and int(stream["sample_rate"]) == 48000, f"{path} audio format")
        else:
            require(stream["codec_name"] == "h264" and len(packets) == FRAMES
                    and Fraction(stream["r_frame_rate"]) == Fraction(stream["avg_frame_rate"]) == FPS,
                    f"{path} video format or frame count")
            require(sorted(p["pts"] * tb * FPS for p in packets) == list(range(FRAMES)),
                    f"{path} video presentation time grid")
            # Use presentation timestamps for inclusion, preserving coded packet order.
            packets = [p for p in packets if FIRST <= p["pts"] * tb * FPS < END]
            require(len(packets) == END - FIRST, f"{path} middle frame count")
        tracks[kind] = stream, packets
    return intervals, tracks


def check(height):
    name = f"KODA_Head_Mechanisms_{height}p60.mp4"
    before, src = inspect(ROOT / "v5" / name, False)
    after, dst = inspect(ROOT / "brand" / name, True)
    require(before == after, f"{name} chapter times changed")
    for kind in src:
        a, old = src[kind]
        b, new = dst[kind]
        if kind == "video":
            require((b["width"], b["height"]) == (height * 16 // 9, height),
                    f"{name} resolution changed")
        require(a["time_base"] == b["time_base"], f"{name} {kind} time base changed")
        require(len(old) == len(new), f"{name} {kind} packet count changed")
        for i, (p, q) in enumerate(zip(old, new)):
            if p != q:
                raise AssertionError(f"{name} {kind} packet {i} differs\n{p}\n{q}")
    print(f"{name} OK | {len(dst['audio'][1])} AAC packets and {END-FIRST} middle video "
          f"packets identical | 2418 frames at 60 fps | 40.3 s | 11 chapters | clean titles")


if __name__ == "__main__":
    for height in (2160, 1080):
        check(height)

