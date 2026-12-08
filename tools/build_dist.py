"""构建 wheel 与 sdist（不依赖 build/setuptools）。

wheel 按 PEP 427 手工生成；元数据从 pyproject.toml 读，避免两处写死。

用法：
    python tools/build_dist.py
"""
import base64
import hashlib
import os
import tarfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
SRC = ROOT / "src"

meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
NAME = meta["name"]
VERSION = meta["version"]
PYREQ = meta.get("requires-python", ">=3.9")
DESC = meta.get("description", "")
LICENSE = (meta.get("license") or {}).get("text", "MIT")
AUTHORS = ", ".join(a["name"] for a in meta.get("authors", []))

PKG = SRC / "agentbus"
DIST.mkdir(exist_ok=True)

WHEELNAME = f"{NAME}-{VERSION}-py3-none-any.whl"
wpath = DIST / WHEELNAME
records: list[tuple[str, str, str]] = []


def add(zf: zipfile.ZipFile, arcname: str, data: bytes) -> None:
    zf.writestr(arcname, data)
    h = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    records.append((arcname, "sha256=" + h, str(len(data))))


def build_wheel() -> Path:
    long_desc = (ROOT / "README.md").read_text(encoding="utf-8")
    metadata = (
        "Metadata-Version: 2.1\n"
        f"Name: {NAME}\n"
        f"Version: {VERSION}\n"
        f"Summary: {DESC}\n"
        f"License: {LICENSE}\n"
        f"Author: {AUTHORS}\n"
        f"Requires-Python: {PYREQ}\n"
        "Description-Content-Type: text/markdown\n"
        "Classifier: License :: OSI Approved :: MIT License\n"
        "Classifier: Programming Language :: Python :: 3\n"
        "Classifier: Topic :: Software Development :: Libraries\n\n" + long_desc
    )
    wheel = ("Wheel-Version: 1.0\n"
             "Generator: tools/build_dist.py\n"
             "Root-Is-Purelib: true\n"
             "Tag: py3-none-any\n")

    with zipfile.ZipFile(wpath, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(PKG.glob("*.py")):
            add(zf, f"agentbus/{f.name}", f.read_bytes())
        info = f"{NAME}-{VERSION}.dist-info"
        add(zf, f"{info}/METADATA", metadata.encode("utf-8"))
        add(zf, f"{info}/WHEEL", wheel.encode())
        add(zf, f"{info}/entry_points.txt", b"[console_scripts]\nagentbus = agentbus.cli:main\n")
        add(zf, f"{info}/top_level.txt", b"agentbus\n")
        rec = "".join(f"{n},{h},{s}\n" for n, h, s in records)
        rec += f"{info}/RECORD,,\n"
        zf.writestr(f"{info}/RECORD", rec.encode())
    return wpath


def build_sdist() -> Path:
    spath = DIST / f"{NAME}-{VERSION}.tar.gz"
    prefix = f"{NAME}-{VERSION}"
    with tarfile.open(spath, "w:gz") as tf:
        for sub in ("src", "tests", "docs", "persona"):
            base = ROOT / sub
            if not base.exists():
                continue
            for f in sorted(base.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts:
                    tf.add(f, f"{prefix}/{f.relative_to(ROOT).as_posix()}")
        for single in ("README.md", "README.en.md", "LICENSE", "pyproject.toml",
                       "proto.md", "AUTHORS.md", "AI-USAGE.md", "AI-DISCLOSURE.md",
                       "agentbus.cmd", "agentbus.sh"):
            p = ROOT / single
            if p.exists():
                tf.add(p, f"{prefix}/{single}")
    return spath


if __name__ == "__main__":
    w = build_wheel()
    s = build_sdist()
    print(f"wheel: {w.name}  {w.stat().st_size/1024:.1f} KB")
    print(f"sdist: {s.name}  {s.stat().st_size/1024:.1f} KB")
