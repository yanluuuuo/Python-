"""Build a clean source ZIP and optionally embed local videos in the report.

No files are uploaded. The source archive contains an explicit set of project
files; personal recordings and local working materials are never included.
"""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent.parent
REPORT_NAME = "FitMirror深蹲姿态训练助手_不报错队.pdf"


def source_paths():
    names = (
        ".gitignore", "README.md", "THIRD_PARTY_NOTICES.md", "app.py",
        "requirements.txt", "requirements-lock.txt", "setup.ps1", "start.cmd",
        "启动项目.cmd", "安装环境.cmd", "docs/README.md", "docs/提交文档.md",
        "docs/运行与复现.md", "docs/测试与验证.md", "docs/要求与评分对照.md",
    )
    paths = [ROOT / name for name in names]
    for directory in ("fitmirror", "templates", "static", "models", "tests", "tools", "docs/evidence"):
        paths.extend(path for path in (ROOT / directory).rglob("*")
                     if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
                     and path.name != "build_demo_video.py")
    paths.extend((ROOT / "docs/assets").glob("*.jpg"))
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(path)
    return sorted(set(paths))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    parser.add_argument("--video", type=Path, action="append", default=[],
                        help="Optional local MP4 attachment; repeat for multiple videos.")
    args = parser.parse_args()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    videos = [path.resolve(strict=True) for path in args.video]
    archive = output / "FitMirror-source-v0.3.zip"
    if any(path.suffix.lower() != ".mp4" for path in videos):
        parser.error("Video attachments must be MP4 files.")
    if len({path.name for path in videos}) != len(videos):
        parser.error("Video attachment filenames must be distinct.")

    paths = source_paths()
    manifest = {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in paths}
    manifest_data = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    (output / "source-file-manifest.json").write_bytes(manifest_data)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zipped:
        for path in paths:
            zipped.write(path, "FitMirror/" + path.relative_to(ROOT).as_posix())
        zipped.writestr("FitMirror/source-file-manifest.json", manifest_data)

    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject
    pdf = output / REPORT_NAME
    reader = PdfReader(pdf)
    page_count = len(reader.pages)
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)
    names = writer.root_object.get("/Names")
    if names:
        names.get_object().pop(NameObject("/EmbeddedFiles"), None)
    attachments = [archive, *videos]
    for path in attachments:
        writer.add_attachment(path.name, path.read_bytes())
    temporary = pdf.with_suffix(".packaged.pdf")
    with temporary.open("wb") as stream:
        writer.write(stream)
    reader.close()
    temporary.replace(pdf)
    final = PdfReader(pdf)
    assert len(final.pages) == page_count
    assert set(final.attachments) == {path.name for path in attachments}
    for path in attachments:
        assert final.attachments[path.name][0] == path.read_bytes()
    final.close()
    release = {path.name: {"bytes": path.stat().st_size,
                           "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
               for path in (archive, pdf, *videos)}
    (output / "release-manifest.json").write_text(json.dumps(release, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"source_files": len(paths), "pages": page_count,
                      "attachments": [path.name for path in attachments], "files": release}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
