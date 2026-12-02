"""Create a source archive and attach it, with the demo, to the report PDF.

Run with Python containing pypdf. Local data, environments and raw screenshot
captures are excluded. No upload or remote publication is performed.
"""

import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"


def main():
    paths = [ROOT / name for name in (
        "app.py", "README.md", "THIRD_PARTY_NOTICES.md", "requirements.txt", "requirements-lock.txt",
        ".gitignore", "setup.ps1", "start.cmd", "启动项目.cmd", "安装环境.cmd")]
    for directory in ("fitmirror", "templates", "static", "models", "tests", "tools"):
        paths.extend(p for p in (ROOT / directory).rglob("*")
                     if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")
    paths.extend(p for p in DOCS.glob("*") if p.suffix in (".md", ".txt", ".json", ".csv"))
    paths.extend(p for p in (DOCS / "assets").glob("*.jpg"))
    paths.append(DOCS / "FitMirror-demo-v0.3.mp4")
    paths = sorted(set(p for p in paths if p.name not in ("source-file-manifest.json", "release-manifest.json")))
    manifest = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    (DOCS / "source-file-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    archive = DOCS / "FitMirror-source-v0.3.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zipped:
        for path in paths:
            zipped.write(path, "FitMirror/" + path.relative_to(ROOT).as_posix())
        zipped.write(DOCS / "source-file-manifest.json", "FitMirror/docs/source-file-manifest.json")
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject
    pdf = DOCS / "FitMirror深蹲姿态训练助手_不报错队.pdf"
    reader = PdfReader(pdf)
    page_count = len(reader.pages)
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)
    names = writer.root_object.get("/Names")
    if names:
        names.get_object().pop(NameObject("/EmbeddedFiles"), None)
    for attachment in (archive, DOCS / "FitMirror-demo-v0.3.mp4"):
        writer.add_attachment(attachment.name, attachment.read_bytes())
    temporary = pdf.with_suffix(".packaged.pdf")
    with temporary.open("wb") as output:
        writer.write(output)
    reader.close()
    temporary.replace(pdf)
    final = PdfReader(pdf)
    expected = {archive.name, "FitMirror-demo-v0.3.mp4"}
    assert set(final.attachments) == expected
    for attachment in expected:
        assert final.attachments[attachment][0] == (DOCS / attachment).read_bytes()
    assert len(final.pages) == page_count
    release = {p.name: dict(bytes=p.stat().st_size, sha256=hashlib.sha256(p.read_bytes()).hexdigest())
               for p in (archive, pdf, DOCS / "FitMirror-demo-v0.3.mp4")}
    (DOCS / "release-manifest.json").write_text(json.dumps(release, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(dict(source_files=len(paths), pages=len(final.pages), attachments=list(final.attachments),
                          files=release), ensure_ascii=False, indent=2))
    final.close()


if __name__ == "__main__":
    main()
