"""Encode the sampled, actual-browser screenshots without fabricating UI frames."""

import json
import subprocess
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    import imageio_ffmpeg
    parser=argparse.ArgumentParser(description="Encode actual browser captures; the source bundle already contains the finished MP4.")
    parser.add_argument("--recording-dir",type=Path,default=ROOT/"docs/assets/recording-v0.3")
    args=parser.parse_args()
    folder=args.recording_dir.resolve()
    if not (folder/"timeline.json").is_file():
        parser.error("Raw captures are not included in the source ZIP. Use the delivered MP4, or pass --recording-dir with timeline.json and frame JPEGs.")
    timeline = json.loads((folder / "timeline.json").read_text(encoding="utf-8"))
    concat = folder / "frames.txt"
    lines = []
    # Long pauses between automation calls are trimmed. Consecutive capture
    # intervals retain their measured timing; final history is held 3 seconds.
    for i, item in enumerate(timeline):
        duration = min(2.5, max(.025, timeline[i+1]["timestamp"] - item["timestamp"])) if i+1<len(timeline) else 3
        lines.extend([f"file '{item['name']}'", f"duration {duration:.4f}"])
    lines.append(f"file '{timeline[-1]['name']}'")
    concat.write_text("\n".join(lines), encoding="utf-8")
    output = ROOT / "docs" / "FitMirror-demo-v0.3.mp4"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "warning", "-y",
                    "-f", "concat", "-safe", "0", "-i", str(concat),
                    "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-r", "20", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart", str(output)], check=True)
    print(output)


if __name__ == "__main__":
    main()
