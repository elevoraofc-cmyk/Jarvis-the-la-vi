"""Crash-safe local checkpoint for unfinished JARVIS conversations."""
from __future__ import annotations
import json
import threading
from datetime import datetime, timedelta
from pathlib import Path
try:
    from .memory_manager import BASE_DIR
except Exception:
    BASE_DIR = Path(__file__).resolve().parent.parent

_PATH = BASE_DIR / "memory" / "unfinished_session.json"
_LOCK = threading.Lock()
_MAX_LINES = 100
_MAX_AGE_DAYS = 7


def save_checkpoint(lines: list[str]) -> None:
    clean = [str(x).strip()[:1200] for x in (lines or []) if str(x).strip()][-_MAX_LINES:]
    if not clean:
        return
    payload = {"status": "unfinished", "updated_at": datetime.now().astimezone().isoformat(), "lines": clean}
    with _LOCK:
        _PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(_PATH)


def load_checkpoint() -> dict | None:
    with _LOCK:
        try:
            data = json.loads(_PATH.read_text(encoding="utf-8"))
            if data.get("status") != "unfinished":
                return None
            updated = datetime.fromisoformat(data.get("updated_at", ""))
            if updated.tzinfo is None:
                updated = updated.astimezone()
            if datetime.now().astimezone() - updated > timedelta(days=_MAX_AGE_DAYS):
                _PATH.unlink(missing_ok=True)
                return None
            lines = data.get("lines", [])
            return {"updated_at": data.get("updated_at"), "lines": lines[-_MAX_LINES:]} if len(lines) >= 1 else None
        except Exception:
            return None


def finish_conversation() -> None:
    """Explicitly finalize the current conversation; it must not be resumed."""
    with _LOCK:
        try:
            _PATH.unlink(missing_ok=True)
        except Exception:
            pass
