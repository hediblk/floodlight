import argparse
import base64
import subprocess
from pathlib import Path

from imageio_ffmpeg import get_ffmpeg_exe
from playwright.sync_api import sync_playwright


def narration(track, pickup=None):
    mix = "volume=6dB,alimiter=limit=0.80:level=0:latency=1,apad"
    audio = ["-i", str(track)]
    if pickup:
        clip, at, length = pickup
        audio += ["-i", str(clip), "-filter_complex",
                  f"[1:a]asplit=2[a][b];[a]atrim=end={at}[first];"
                  f"[b]atrim=start={at},asetpts=PTS-STARTPTS[last];"
                  f"[2:a]volume=1dB,apad,atrim=duration={length}[pickup];"
                  "[first][pickup][last]concat=n=3:v=0:a=1," + mix + "[voice]",
                  "-map", "0:v", "-map", "[voice]"]
    else:
        audio += ["-af", mix]
    return audio + ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest"]


def encode(page, output, audio=(), fps=60):
    output.parent.mkdir(parents=True, exist_ok=True)
    frames = round(page.evaluate("duration") * fps)
    command = [get_ffmpeg_exe(), "-loglevel", "error", "-y", "-f", "image2pipe",
               "-framerate", str(fps), "-c:v", "mjpeg", "-i", "-", *audio, "-c:v", "libx264",
               "-threads", "5", "-preset", "veryfast", "-crf", "15", "-pix_fmt", "yuv420p",
               "-movflags", "+faststart", str(output)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        for frame in range(frames):
            jpg = page.evaluate("t => {draw(t); return canvas.toDataURL('image/jpeg', .99).split(',')[1]}", frame / fps)
            encoder.stdin.write(base64.b64decode(jpg))
            if frame % (fps * 5) == 0:
                print(f"{frame}/{frames}", flush=True)
        encoder.stdin.close()
    if encoder.returncode:
        raise RuntimeError("Video encoding failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Render a timed Floodlight canvas to MP4.")
    parser.add_argument("html", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--audio", type=Path, help="Narration already aligned with the scene timeline")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.goto(args.html.resolve().as_uri())
        page.evaluate("ready")
        encode(page, args.output, narration(args.audio) if args.audio else ())
        browser.close()
