"""Only committed frontend blobs may enter a Vercel upload."""

import argparse
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .package import git

FILES = {
    "web/vercel.json",
    "web/index.html",
    "web/package.json",
    "web/package-lock.json",
    "web/tsconfig.json",
    "web/src/main.tsx",
    "web/src/operator.tsx",
    "web/src/transport.ts",
    "web/src/style.css",
}


def stage(directory, revision):
    if any(directory.iterdir()) or directory.is_relative_to(Path.cwd().resolve()):
        raise ValueError("Use an empty temporary directory outside the checkout")
    for path in FILES:
        target = directory / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(git("show", revision + ":" + path))
    verify(directory, revision)


def verify(directory, revision):
    actual = {f.relative_to(directory).as_posix() for f in directory.rglob("*") if f.is_file()}
    if actual != FILES or any(
        (directory / f).read_bytes() != git("show", revision + ":" + f) for f in FILES
    ):
        raise ValueError("Unexpected release contents")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--production", action="store_true")
    args = p.parse_args()
    revision = git("rev-parse", "HEAD").decode().strip()
    # Windows can briefly retain the directory handle after npx exits.
    with TemporaryDirectory(prefix="kahiye-web-", ignore_cleanup_errors=True) as folder:
        root = Path(folder).resolve()
        stage(root, revision)
        print("Checked", len(FILES), "public files at", revision, flush=True)
        if not args.production:
            return
        if not os.getenv("VERCEL_ORG_ID") or not os.getenv("VERCEL_PROJECT_ID"):
            raise SystemExit("Set the two Kahiye project IDs in the release process")
        remote = git("ls-remote", "origin", "refs/heads/main").decode().split()[0]
        if remote != revision:
            raise SystemExit("Publish main to GitHub first")
        cli = shutil.which("vercel")
        cmd = [cli] if cli else ["npx.cmd" if os.name == "nt" else "npx", "--offline", "vercel"]
        verify(root, revision)
        subprocess.run(
            [
                *cmd,
                "deploy",
                str(root),
                "--cwd",
                str(root),
                "--prod",
                "--yes",
                "--meta",
                "sourceRevision=" + revision,
                "--meta",
                "githubCommitSha=" + revision,
                "--meta",
                "githubCommitRef=main",
                "--meta",
                "githubCommitOrg=GauravSRC",
                "--meta",
                "githubCommitRepo=kahiye-au-voice-agent",
            ],
            cwd=root,
            check=True,
            env={
                k: v
                for k, v in os.environ.items()
                if not k.upper().startswith(
                    (
                        "LIVEKIT_",
                        "SARVAM_",
                        "GEMINI_",
                        "GOOGLE_",
                        "DATABASE_",
                        "INTERNAL_",
                        "SESSION_",
                        "ADMIN_",
                        "SUPABASE_",
                        "RENDER_",
                        "VITE_",
                    )
                )
            },
        )


if __name__ == "__main__":
    main()
