"""Create local, process-specific environments. Never overwrite existing credentials."""

import argparse
import re
from pathlib import Path
from secrets import token_urlsafe


def initialize():
    api, worker = Path(".env"), Path(".env.worker")
    if api.exists() or worker.exists():
        raise SystemExit("Local configuration exists. Edit it directly.")
    template = Path(".env.example").read_text().split("# Both processes")
    shared, speech = template[1].split("# Worker only")

    def fill(section, name, value):
        return section.replace(name + "=\n", name + "=" + value + "\n")

    shared = fill(shared, "INTERNAL_AGENT_SECRET", token_urlsafe(36))
    password = token_urlsafe(24)
    config = fill(template[0], "POSTGRES_PASSWORD", password)
    config = fill(
        config, "DATABASE_URL", f"postgresql+psycopg://kahiye:{password}@localhost:55432/kahiye"
    )
    for key in ["SESSION_SIGNING_SECRET", "ADMIN_BOOTSTRAP_SECRET"]:
        config = fill(config, key, token_urlsafe(36))
    for path, content in [(api, config + shared), (worker, shared + speech)]:
        with path.open("x", encoding="utf-8") as stream:
            stream.write(content)
        path.chmod(0o600)


def migrate():
    """Only change obsolete settings. Preserve every secret including unused nonempty keys."""
    path = Path(".env")
    data = path.read_text(encoding="utf-8-sig")
    data = re.sub(
        r"(?m)^OPENAI_(?:MODEL|REASONING_EFFORT)=.*\n?|^OPENAI_API_KEY=[ \t]*$\n?", "", data
    )
    data = re.sub(
        r"(?m)^EMBEDDING_MODEL=text-embedding-3-.*$", "EMBEDDING_MODEL=gemini-embedding-2", data
    )
    for line in Path(".env.example").read_text().splitlines():
        if line.startswith(("GEMINI_", "EMBEDDING_")):
            name = line.split("=")[0]
            if not re.search(rf"(?m)^\s*(?:export\s+)?{name}\s*=", data):
                data = data.rstrip("\n") + "\n" + line + "\n"
    if data != path.read_text(encoding="utf-8-sig"):
        path.write_text(data, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--migrate", action="store_true")
    migrate() if parser.parse_args().migrate else initialize()
