"""Écritures atomiques des fichiers JSON utilisés par le site et le bot."""
import json
import os
import tempfile
from pathlib import Path


def write_text_atomic(path, text):
    """Remplace un fichier seulement après avoir écrit et synchronisé sa version temporaire."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporaire = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fichier:
            fichier.write(text)
            fichier.flush()
            os.fsync(fichier.fileno())
        os.chmod(temporaire, 0o644)
        os.replace(temporaire, path)
    finally:
        if os.path.exists(temporaire):
            os.unlink(temporaire)


def write_json_atomic(path, data, **kwargs):
    """Sérialise puis remplace atomiquement un fichier JSON."""
    kwargs.setdefault("ensure_ascii", False)
    write_text_atomic(path, json.dumps(data, **kwargs))
