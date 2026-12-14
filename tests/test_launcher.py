"""The one-command launcher must hand the AI service the settings that keep data readable across restarts."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import native_workspace as launcher


def test_launcher_passes_the_workspace_secret_database_and_embedding_settings():
    """Regression 2026-12-09: every AI_* variable was stripped, so the service made a random secret on each start
    (API keys saved in AI Admin became unreadable) and the embedding search never turned on."""
    environ = {
        "AI_WORKSPACE_SECRET": "s" * 48,
        "AI_WORKSPACE_DB_PATH": "C:/HIS/state/his-workspace.sqlite3",
        "AI_EMBEDDING_URL": "http://127.0.0.1:18081",
        "AI_EMBEDDING_MODEL": "bge-m3",
        "AI_EMBEDDING_CACHE_PATH": "C:/HIS/cache/embeddings.sqlite3",
        "AI_SEMANTIC_WEIGHT": "1.0",
        "AI_SPEECH_URL": "http://127.0.0.1:18082",  # voice chat (2026-12-10: was stripped the same way)
        "AI_SPEECH_URL_HI": "http://127.0.0.1:18083",  # Hindi voice
        "AI_TRANSLATION_URL": "http://127.0.0.1:18084",  # Hindi chat
        "PATH": "C:/Windows",
    }
    settings = launcher.language_settings(environ)
    assert settings == {k: v for k, v in environ.items() if k != "PATH"}


def test_launcher_still_keeps_unrelated_and_empty_settings_out():
    settings = launcher.language_settings({"AI_WORKSPACE_SECRET": "", "AI_UNRELATED": "x", "ASPNETCORE_URLS": "y"})
    assert settings == {}
