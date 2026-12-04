"""Privacy-conscious local routine learning for JARVIS.

Only interaction timestamps are stored; no audio, webcam frames, or message text.
"""
from __future__ import annotations
import json
import threading
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

try:
    from .memory_manager import BASE_DIR
except Exception:
    BASE_DIR = Path(__file__).resolve().parent.parent

_PATH = BASE_DIR / "memory" / "routine_patterns.json"
_LOCK = threading.Lock()
_MAX_EVENTS = 2500


def _read() -> dict:
    try:
        data = json.loads(_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"enabled": True, "events": []}
    except Exception:
        return {"enabled": True, "events": []}


def is_enabled() -> bool:
    with _LOCK:
        return bool(_read().get("enabled", True))


def record_interaction(when: datetime | None = None) -> None:
    """Record one user interaction timestamp, never its content."""
    when = when or datetime.now().astimezone()
    with _LOCK:
        data = _read()
        if not data.get("enabled", True):
            return
        events = data.get("events", [])
        if not isinstance(events, list):
            events = []
        # Avoid counting duplicate transcript chunks in the same minute.
        stamp = when.isoformat(timespec="minutes")
        if not events or events[-1].get("at") != stamp:
            events.append({"at": stamp, "weekday": when.weekday(), "hour": when.hour})
        data["events"] = events[-_MAX_EVENTS:]
        _PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(_PATH)


def routine_summary() -> str:
    """Return cautious patterns only after repeated observations."""
    with _LOCK:
        data = _read()
    if not data.get("enabled", True):
        return "Rotina: aprendizado de horários desativado pelo usuário."
    cutoff = datetime.now().astimezone() - timedelta(days=60)
    counts: Counter = Counter()
    days: Counter = Counter()
    for item in data.get("events", []):
        try:
            dt = datetime.fromisoformat(item["at"])
            if dt.tzinfo is None:
                dt = dt.astimezone()
            if dt >= cutoff:
                counts[int(item.get("hour", dt.hour))] += 1
                days[int(item.get("weekday", dt.weekday()))] += 1
        except Exception:
            continue
    if sum(counts.values()) < 5:
        return "Rotina: ainda coletando observações de horários; não faça suposições sobre a rotina."
    top = [(h, n) for h, n in counts.most_common(3) if n >= 3]
    if not top:
        return "Rotina: ainda não há um horário recorrente confiável."
    labels = ", ".join(f"{h:02d}:00–{(h+1)%24:02d}:00 ({n} interações)" for h, n in top)
    return ("Padrões aproximados de conversa nos últimos 60 dias: " + labels + ". "
            "São tendências, não regras; confirme antes de assumir disponibilidade.")


def set_enabled(enabled: bool) -> None:
    with _LOCK:
        data = _read()
        data["enabled"] = bool(enabled)
        if not enabled:
            data["events"] = []
        _PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(_PATH)


def clear_routine_data() -> None:
    set_enabled(True)
