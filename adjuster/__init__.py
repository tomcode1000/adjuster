"""Adjuster: a personal agent on a Fly.io Sprite that gets your money back when a price drops."""

import os
from pathlib import Path


def load_config(path: str | os.PathLike | None = None) -> None:
    """Settings that live only on the Sprite (the agent's inbox, the owner's own
    addresses) in ~/adjuster/config.env as KEY=value lines. Never keys: those stay
    in Sprites connectors. A variable already set in the environment wins."""
    p = Path(path or os.environ.get("ADJUSTER_CONFIG", Path.home() / "adjuster" / "config.env"))
    if not p.is_file():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        k, sep, v = line.strip().partition("=")
        if sep and k.startswith("ADJUSTER_") and not k.startswith("#"):
            os.environ.setdefault(k.strip(), v.strip())


load_config()
