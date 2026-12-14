"""Create local, process-specific environments. Never overwrite existing credentials."""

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


if __name__ == "__main__":
    initialize()
