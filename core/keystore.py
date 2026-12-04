"""
Guarda a chave do Gemini em um banco de dados SQLite (config/jarvis.db), para
que o Jarvis nunca mais peça a chave a cada abertura.

Como funciona:
  - O banco é a fonte principal da chave.
  - O arquivo config/api_keys.json continua sendo mantido em sincronia, porque
    o resto do app (core/gemini.py, plugins) lê a chave de lá.
  - sync() roda na abertura: se o banco tem a chave e o JSON não (ou o JSON foi
    apagado/sobrescrito), restaura; se só o JSON tem, copia para o banco.
  - save_key() grava no banco e faz MERGE no JSON (nunca sobrescreve o arquivo
    inteiro, o que apagava as outras configurações).
"""
from __future__ import annotations

import json
import platform
import sqlite3
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    _BASE = Path(sys.executable).parent
else:
    _BASE = Path(__file__).resolve().parent.parent

_CONFIG_DIR = _BASE / "config"
_DB = _CONFIG_DIR / "jarvis.db"
_JSON = _CONFIG_DIR / "api_keys.json"


def _os_name() -> str:
    return {"Windows": "windows", "Darwin": "mac"}.get(platform.system(), "linux")


def _conn() -> sqlite3.Connection:
    _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(_DB)
    c.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT)")
    return c


def get(name: str, default: str = "") -> str:
    try:
        with _conn() as c:
            row = c.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
        return row[0] if row and row[0] else default
    except Exception:
        return default


def set(name: str, value: str) -> None:  # noqa: A001
    try:
        with _conn() as c:
            c.execute("INSERT INTO settings(name, value) VALUES(?, ?) "
                      "ON CONFLICT(name) DO UPDATE SET value=excluded.value", (name, value))
    except Exception as e:
        print(f"[Keystore] could not write DB: {e}")


def _read_json() -> dict:
    try:
        return json.loads(_JSON.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _merge_json(**fields) -> None:
    data = _read_json()
    data.update({k: v for k, v in fields.items() if v})
    _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    _JSON.write_text(json.dumps(data, indent=4), encoding="utf-8")


def sync() -> bool:
    """Deixa banco e JSON de acordo. Devolve True se existe uma chave salva."""
    data = _read_json()
    json_key = str(data.get("gemini_api_key") or "").strip()
    db_key = get("gemini_api_key")
    if db_key and db_key != json_key and not json_key:
        _merge_json(gemini_api_key=db_key)
        json_key = db_key
    elif json_key and json_key != db_key and not db_key:
        set("gemini_api_key", json_key)
        db_key = json_key
    key = json_key or db_key
    if key and not data.get("os_system"):
        _merge_json(os_system=get("os_system") or _os_name())
    return bool(key)


def save_key(key: str, os_name: str | None = None) -> None:
    key = (key or "").strip()
    os_name = (os_name or get("os_system") or _os_name()).strip()
    set("gemini_api_key", key)
    set("os_system", os_name)
    _merge_json(gemini_api_key=key, os_system=os_name)


def has_key() -> bool:
    return sync()


def reload_from_json() -> None:
    """Se você editou a chave direto no api_keys.json, ela vale e atualiza o banco."""
    k = str(_read_json().get("gemini_api_key") or "").strip()
    if k and k != get("gemini_api_key"):
        set("gemini_api_key", k)
