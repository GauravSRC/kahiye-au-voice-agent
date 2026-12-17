"""Export reviewed git blobs, never the working directory."""

import re
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

paths = [
    ".github/workflows/check.yml",
    ".dockerignore",
    ".vercelignore",
    ".gitignore",
    ".env.example",
    "alembic.ini",
    "compose.yaml",
    "render.yaml",
    "pyproject.toml",
    "uv.lock",
    "README.md",
    "Dockerfile",
    "Dockerfile.worker",
    "web/index.html",
    "web/package.json",
    "web/package-lock.json",
    "web/tsconfig.json",
    "web/vercel.json",
    "tools/team.json",
    "docs/architecture.md",
    "docs/setup.md",
    "docs/evaluation.md",
    "docs/images/knowledge.png",
    "docs/images/proposal.png",
]
extensions = {
    "web/src": {".tsx", ".ts", ".css"},
    "kahiye": {".py"},
    "tests": {".py"},
    "migrations": {".py"},
    "tools": {".py"},
}


def git(*args):
    return subprocess.check_output(["git", *args])


def export():
    allowed = set(paths)
    for folder, ext in extensions.items():
        for item in git("ls-tree", "-r", "--name-only", "HEAD", folder).decode().splitlines():
            if Path(item).suffix in ext:
                allowed.add(item)
    target = Path("artifacts/Kahiye-source.zip")
    tracked = set(git("ls-tree", "-r", "--name-only", "HEAD").decode().splitlines())
    if allowed != tracked:
        raise ValueError("Review the archive allowlist against the committed tree")
    target.parent.mkdir(exist_ok=True)
    with ZipFile(target, "w", ZIP_DEFLATED) as archive:
        for name in sorted(allowed):
            data = git("show", "HEAD:" + name)
            if re.search(
                rb"(?im)^(?:[A-Z_]+_(?:SECRET|KEY)|DATABASE_URL)=[^\s]+|sk-[A-Za-z0-9_-]{32,}|BEGIN [A-Z ]*PRIVATE KEY",
                data,
            ):
                raise ValueError(f"Inspect {name} before export")
            archive.writestr(name, data)
    with ZipFile(target) as archive:
        assert not archive.testzip() and sorted(archive.namelist()) == sorted(allowed)
        for name in allowed:
            assert archive.read(name) == git("show", "HEAD:" + name), name
        assert {
            "kahiye/gemini.py",
            "kahiye/preflight.py",
            "tools/deploy_db.py",
            "tools/recordings.py",
            "tests/test_gemini.py",
            "web/vercel.json",
        } <= set(archive.namelist())
        assert target.stat().st_size < 50_000_000
        print(len(allowed), "reviewed entries", target.stat().st_size, "bytes")


if __name__ == "__main__":
    export()
