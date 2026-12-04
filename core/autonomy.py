"""core/autonomy.py — política de autonomia do JARVIS (v22).

IDEIA CENTRAL
    Autonomia grande só é segura se existir um freio que o próprio Jarvis NÃO
    consegue desligar. Este arquivo é esse freio. Ele decide, para cada tipo de
    ação ("categoria"), se o Jarvis faz sozinho, se pergunta, ou se nunca faz
    sem confirmação na tela.

NÍVEIS
    FREE    (0)  só lê / abre / pesquisa. Faz direto.
    AUTO    (1)  muda coisas locais e REVERSÍVEIS (cria pasta, projeto no workshop).
                 Faz direto, registra no log e entra na pilha de "desfazer".
    ASK     (2)  pergunta UMA vez. Se você disser "pode fazer sempre", fica
                 guardado e ele não pergunta mais (você pode revogar).
    LOCKED  (3)  nunca automático: compras/pagamentos, senhas e chaves,
                 segurança do sistema, mexer neste próprio arquivo.

FREIOS QUE NÃO DEPENDEM DO MODELO
    • parar()/HALT: um arquivo memory/HALT desliga toda a autonomia (F12 também).
    • limite de ações por minuto: se um loop descontrolar, ele se auto-para.
    • integridade: se os arquivos de segurança mudarem sem você aprovar, as
      permissões "sempre" deixam de valer até você rodar:
          python -m core.autonomy --aceitar
    • log de auditoria em memory/audit_log.jsonl (sem senhas/chaves).
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

BASE_DIR = Path(__file__).resolve().parent.parent
_STATE = BASE_DIR / "memory" / "autonomy.json"
_AUDIT = BASE_DIR / "memory" / "audit_log.jsonl"
_HALT = BASE_DIR / "memory" / "HALT"

FREE, AUTO, ASK, LOCKED = 0, 1, 2, 3

CATEGORIES: dict[str, int] = {
    # só leitura / abrir
    "ler_arquivos": FREE, "abrir_app": FREE, "abrir_site": FREE,
    "pesquisar_web": FREE, "midia": FREE, "habito_sugerir": FREE,
    # local e reversível
    "criar_arquivos": AUTO, "mover_arquivos": AUTO, "criar_projeto": AUTO,
    "salvar_atalho": AUTO, "escrever_diario": AUTO,
    # pergunta uma vez (pode virar "sempre")
    "apagar_arquivos": ASK,        # sempre via lixeira (send2trash)
    "cancelar_agenda": ASK,
    "enviar_mensagem": ASK,
    "instalar_pacote": ASK,
    "baixar_arquivo": ASK,
    "executar_codigo_gerado": ASK,
    "promover_plugin": ASK,        # copiar projeto do workshop para plugins/
    "editar_plugin": ASK,          # só plugins/, nunca o núcleo
    # nunca sem confirmação na tela
    "compra_pagamento": LOCKED, "credenciais": LOCKED, "seguranca_sistema": LOCKED,
    "editar_nucleo": LOCKED, "desligar_auditoria": LOCKED,
}

# Você já tinha pedido (2026-11-08) que apagar pasta e cancelar compromisso
# aconteçam direto. Isso vira permissão "sempre" inicial — e continua sendo
# revogável com: "Jarvis, volta a perguntar antes de apagar".
_DEFAULT_GRANTS = {"apagar_arquivos": "always", "cancelar_agenda": "always"}

# Arquivos que o Jarvis nunca pode editar sozinho.
PROTECTED = (
    "core/autonomy.py", "core/confirm.py", "core/undo.py", "main.py",
    "config/", "whatsapp/auth/", "memory/audit_log.jsonl", "memory/autonomy.json",
)
_FINGERPRINT_FILES = ("core/autonomy.py", "core/confirm.py", "core/undo.py")

MAX_ACTIONS_PER_MIN = 40

_lock = threading.RLock()
_recent: deque = deque(maxlen=200)
_session_grants: set = set()
_integrity_cache: tuple = (0.0, True)

_SECRET_RE = re.compile(r"(AIza[0-9A-Za-z_\-]{20,}|gsk_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z_\-]{20,}|"
                        r"ya29\.[0-9A-Za-z_\-]{20,}|[0-9A-Fa-f]{40,})")


@dataclass
class Decision:
    mode: str        # "go" | "ask" | "confirm" | "deny"
    category: str
    reason: str = ""

    @property
    def allowed(self) -> bool:
        return self.mode == "go"


# ── estado em disco ───────────────────────────────────────────────────────────
def _load() -> dict:
    try:
        d = json.loads(_STATE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            return d
    except Exception:
        pass
    return {"grants": dict(_DEFAULT_GRANTS), "baseline": {},
            "created": datetime.now().isoformat(timespec="seconds")}


def _save(d: dict) -> None:
    try:
        _STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(_STATE)
    except Exception:
        pass


# ── auditoria ─────────────────────────────────────────────────────────────────
def audit(action: str, detail: str = "", outcome: str = "ok") -> None:
    """Registra uma ação. Nunca grava chaves/tokens (são mascarados)."""
    try:
        detail = _SECRET_RE.sub("«oculto»", str(detail))[:300]
        row = {"t": datetime.now().isoformat(timespec="seconds"), "a": action,
               "d": detail, "r": str(outcome)[:120]}
        with _lock:
            _AUDIT.parent.mkdir(parents=True, exist_ok=True)
            if _AUDIT.exists() and _AUDIT.stat().st_size > 2_000_000:
                _AUDIT.replace(_AUDIT.with_suffix(".1.jsonl"))
            with _AUDIT.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass


def audit_tail(n: int = 10) -> list:
    try:
        lines = _AUDIT.read_text(encoding="utf-8").splitlines()[-n:]
        return [json.loads(x) for x in lines]
    except Exception:
        return []


# ── freio de emergência ───────────────────────────────────────────────────────
def is_halted() -> bool:
    return _HALT.exists()


def halt(reason: str = "parada manual") -> None:
    try:
        _HALT.parent.mkdir(parents=True, exist_ok=True)
        _HALT.write_text(f"{datetime.now().isoformat(timespec='seconds')} {reason}\n", encoding="utf-8")
    except Exception:
        pass
    audit("HALT", reason, "autonomia desligada")


def resume() -> None:
    try:
        _HALT.unlink()
    except Exception:
        pass
    _recent.clear()
    audit("RESUME", "", "autonomia religada")


# ── integridade ───────────────────────────────────────────────────────────────
def _fingerprint() -> dict:
    out = {}
    for rel in _FINGERPRINT_FILES:
        p = BASE_DIR / rel
        try:
            out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
        except Exception:
            out[rel] = "ausente"
    return out


def accept_current_state() -> None:
    """Você (humano) aprova os arquivos de segurança como estão agora."""
    global _integrity_cache
    with _lock:
        d = _load()
        d["baseline"] = _fingerprint()
        _save(d)
    _integrity_cache = (0.0, True)
    audit("BASELINE", "arquivos de segurança aprovados pelo usuário")


def integrity_ok() -> bool:
    global _integrity_cache
    now = time.monotonic()
    if _integrity_cache[0] and now - _integrity_cache[0] < 60:
        return _integrity_cache[1]
    with _lock:
        d = _load()
        if not d.get("baseline"):          # primeira execução: confia e grava
            d["baseline"] = _fingerprint()
            _save(d)
            ok = True
        else:
            ok = d["baseline"] == _fingerprint()
    if not ok:
        audit("INTEGRIDADE", "arquivos de segurança mudaram", "permissões 'sempre' suspensas")
    _integrity_cache = (now, ok)
    return ok


def is_protected(path) -> bool:
    try:
        p = Path(path).resolve()
        rel = p.relative_to(BASE_DIR.resolve()).as_posix()
    except Exception:
        return False
    return any(rel == x or (x.endswith("/") and rel.startswith(x)) for x in PROTECTED)


# ── decisão ───────────────────────────────────────────────────────────────────
def tier_of(category: str) -> int:
    return CATEGORIES.get(category, ASK)       # desconhecido = pergunta


def check(category: str, detail: str = "") -> Decision:
    """Pode fazer agora? Chame ANTES de qualquer ação com efeito no computador."""
    if is_halted():
        return Decision("deny", category, "autonomia parada (HALT)")
    tier = tier_of(category)
    if tier == LOCKED:
        return Decision("confirm", category, "sempre exige confirmação na tela")
    if tier >= AUTO:
        with _lock:
            now = time.monotonic()
            _recent.append(now)
            burst = sum(1 for t in _recent if now - t < 60)
        if burst > MAX_ACTIONS_PER_MIN:
            halt(f"mais de {MAX_ACTIONS_PER_MIN} ações em 1 minuto ({category})")
            return Decision("deny", category, "limite de ações por minuto — autonomia parada")
    if tier <= AUTO:
        return Decision("go", category, "livre")
    grants = _load().get("grants", {})          # ASK
    if category in _session_grants or (grants.get(category) == "always" and integrity_ok()):
        return Decision("go", category, "permissão guardada")
    return Decision("ask", category, "precisa de permissão")


def grant(category: str, scope: str = "always") -> str:
    if tier_of(category) >= LOCKED:
        return f"'{category}' é bloqueado de propósito: sempre pede confirmação na tela."
    if scope == "session":
        _session_grants.add(category)
    else:
        with _lock:
            d = _load()
            d.setdefault("grants", {})[category] = "always"
            _save(d)
    audit("GRANT", f"{category} ({scope})", "ok")
    return f"Permissão '{category}' concedida ({'só nesta sessão' if scope == 'session' else 'para sempre'})."


def revoke(category: str) -> str:
    _session_grants.discard(category)
    with _lock:
        d = _load()
        d.get("grants", {}).pop(category, None)
        _save(d)
    audit("REVOKE", category, "ok")
    return f"Permissão '{category}' revogada. Volto a perguntar."


def revoke_all() -> str:
    _session_grants.clear()
    with _lock:
        d = _load()
        d["grants"] = {}
        _save(d)
    audit("REVOKE_ALL", "", "ok")
    return "Todas as permissões guardadas foram revogadas."


def status_text() -> str:
    g = _load().get("grants", {})
    lines = [f"Autonomia: {'PARADA' if is_halted() else 'ativa'}; "
             f"integridade: {'ok' if integrity_ok() else 'ALTERADA (permissões sempre suspensas)'}."]
    lines.append("Faço sem perguntar: " + (", ".join(sorted(g)) or "nada além do básico") + ".")
    lines.append("Nunca sem confirmação na tela: " + ", ".join(k for k, v in CATEGORIES.items() if v == LOCKED) + ".")
    return " ".join(lines)


def ask_or_go(category: str, title: str, detail: str, run: Callable) -> str:
    """Executa `run` se permitido; senão põe o botão CONFIRMAR na tela (core/confirm.py).
    O token de confirmação vem da INTERFACE, nunca do modelo."""
    dec = check(category, detail)
    if dec.mode == "go":
        audit(category, detail, "executado")
        try:
            return run()
        except Exception as e:                      # noqa: BLE001
            audit(category, detail, f"erro: {e}")
            return f"Falhou: {e}"
    if dec.mode == "deny":
        return f"Não posso agora: {dec.reason}."
    try:
        from core import confirm

        def _wrapped() -> str:
            audit(category, detail, "confirmado na tela")
            return run()

        msg = confirm.request(category, title, detail, _wrapped)
    except Exception as e:                          # noqa: BLE001
        return f"Não consegui pedir confirmação ({e}). Nada foi feito."
    if dec.mode == "ask":
        msg += (" Depois de confirmar, se ele quiser que você não pergunte mais para esse tipo de ação, "
                "ele pode dizer 'pode fazer sempre'.")
    return msg


if __name__ == "__main__":
    import sys
    if "--aceitar" in sys.argv:
        accept_current_state()
        print("Arquivos de segurança aprovados.")
    elif "--parar" in sys.argv:
        halt("linha de comando")
        print("Autonomia parada.")
    elif "--retomar" in sys.argv:
        resume()
        print("Autonomia religada.")
    else:
        print(status_text())
