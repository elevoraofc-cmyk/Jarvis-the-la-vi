"""memory/habit_engine.py — o Jarvis aprende sua rotina (v22).

O QUE ELE OBSERVA (a cada ~30 s, só se você estiver usando o PC)
    • quando você chegou no PC e quando saiu (primeira e última atividade do dia)
    • qual app/site está em primeiro plano — só o NOME ("youtube", "code.exe"),
      nunca o título da janela, o conteúdo, teclas ou tela.
    • janelas de banco/senha/pagamento são ignoradas por completo.

O QUE ELE FAZ COM ISSO
    Se em ≥4 dias (e ≥60 % dos dias parecidos) você abre o mesmo site/app quase
    no mesmo horário, vira um HÁBITO. No horário, o Jarvis pergunta:
        "Senhor, são 19h — quer que eu abra o YouTube?"
    Respostas: sim | sempre (passa a abrir sozinho) | salvar (cria atalho) |
               não (só hoje) | nunca.

Tudo fica local em memory/habits.json. Desligar: set_enabled(False) apaga os dados.
"""
from __future__ import annotations

import json
import statistics
import subprocess
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
_PATH = BASE_DIR / "memory" / "habits.json"
_LOCK = threading.RLock()

SAMPLE_SECONDS = 30
ACTIVE_IDLE_LIMIT = 300        # sem mexer mouse/teclado por 5 min = ausente
KEEP_DAYS = 60
MIN_DAYS = 4
MIN_COVERAGE = 0.6
MAX_SPREAD_MIN = 25            # desvio mediano máximo do horário (minutos)

SITES = {   # palavra no título da aba -> (nome, url)
    "youtube": ("YouTube", "https://www.youtube.com"),
    "github": ("GitHub", "https://github.com"),
    "chatgpt": ("ChatGPT", "https://chatgpt.com"),
    "claude": ("Claude", "https://claude.ai"),
    "gemini": ("Gemini", "https://gemini.google.com"),
    "whatsapp": ("WhatsApp Web", "https://web.whatsapp.com"),
    "instagram": ("Instagram", "https://www.instagram.com"),
    "netflix": ("Netflix", "https://www.netflix.com"),
    "twitch": ("Twitch", "https://www.twitch.tv"),
    "discord": ("Discord", "https://discord.com/app"),
    "spotify": ("Spotify", "https://open.spotify.com"),
    "gmail": ("Gmail", "https://mail.google.com"),
    "google agenda": ("Google Agenda", "https://calendar.google.com"),
    "google drive": ("Google Drive", "https://drive.google.com"),
    "trello": ("Trello", "https://trello.com"),
    "reddit": ("Reddit", "https://www.reddit.com"),
}
BROWSERS = {"opera.exe", "opera_gx.exe", "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe"}
IGNORE_APPS = {"explorer.exe", "searchhost.exe", "searchapp.exe", "taskmgr.exe", "python.exe",
               "pythonw.exe", "applicationframehost.exe", "lockapp.exe", "shellexperiencehost.exe",
               "startmenuexperiencehost.exe", "textinputhost.exe", "systemsettings.exe", "cmd.exe",
               "conhost.exe", "windowsterminal.exe", "jarvis.exe"}
SENSITIVE = ("banco", "bank", "nubank", "itaú", "itau", "bradesco", "santander", "caixa econ",
             "senha", "password", "bitwarden", "1password", "keepass", "lastpass", "paypal",
             "pix", "cartão", "cartao", "mercado pago", "inter ", "pagamento", "checkout")

GROUPS = {"todos os dias": range(7), "dias úteis": range(5), "fim de semana": (5, 6)}


# ── disco ─────────────────────────────────────────────────────────────────────
def _read() -> dict:
    try:
        d = json.loads(_PATH.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("enabled", True)
            d.setdefault("days", {})
            d.setdefault("state", {})
            return d
    except Exception:
        pass
    return {"enabled": True, "days": {}, "state": {}}


def _write(d: dict) -> None:
    try:
        _PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_PATH)
    except Exception:
        pass


def is_enabled() -> bool:
    with _LOCK:
        return bool(_read().get("enabled", True))


def set_enabled(on: bool) -> None:
    with _LOCK:
        d = _read()
        d["enabled"] = bool(on)
        if not on:
            d["days"], d["state"] = {}, {}
        _write(d)


# ── leitura do Windows ────────────────────────────────────────────────────────
def _idle_seconds() -> float:
    try:
        import ctypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        li = LASTINPUTINFO()
        li.cbSize = ctypes.sizeof(li)
        ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li))
        return (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000.0
    except Exception:
        return 0.0          # fora do Windows: assume presente


def _foreground():
    """(nome_do_processo, título) da janela em primeiro plano, ou None."""
    try:
        import ctypes
        from ctypes import wintypes
        import psutil
        u = ctypes.windll.user32
        hwnd = u.GetForegroundWindow()
        n = u.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        u.GetWindowTextW(hwnd, buf, n + 1)
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return psutil.Process(pid.value).name().lower(), buf.value
    except Exception:
        return None


def classify(proc: str, title: str):
    """-> (alvo, nome_amigável) ou None. Nunca devolve o título."""
    low = (title or "").lower()
    if any(w in low for w in SENSITIVE):
        return None
    if proc in BROWSERS:
        for key, (nome, _url) in SITES.items():
            if key in low:
                return f"site:{key}", nome
        return None
    if proc in IGNORE_APPS or not proc:
        return None
    return f"app:{proc}", proc.replace(".exe", "").capitalize()


# ── observação ────────────────────────────────────────────────────────────────
def record(target: str | None, when: datetime | None = None) -> None:
    """Registra uma amostra (target pode ser None: só presença)."""
    when = when or datetime.now()
    day = when.strftime("%Y-%m-%d")
    minute = when.hour * 60 + when.minute
    with _LOCK:
        d = _read()
        if not d["enabled"]:
            return
        rec = d["days"].setdefault(day, {"wd": when.weekday(), "pres": [minute, minute], "firsts": {}, "mins": {}})
        rec["pres"][0] = min(rec["pres"][0], minute)
        rec["pres"][1] = max(rec["pres"][1], minute)
        if target:
            rec["firsts"].setdefault(target, minute)
            rec["mins"][target] = rec["mins"].get(target, 0) + SAMPLE_SECONDS / 60.0
        for old in sorted(d["days"])[:-KEEP_DAYS]:
            d["days"].pop(old, None)
        _write(d)


def observe() -> str | None:
    """Uma amostra do que está acontecendo agora. Chamado pelo Mind."""
    if not is_enabled() or _idle_seconds() > ACTIVE_IDLE_LIMIT:
        return None
    fg = _foreground()
    target = None
    if fg:
        c = classify(*fg)
        target = c[0] if c else None
    record(target)
    return target


# ── detecção ──────────────────────────────────────────────────────────────────
def _friendly(target: str) -> str:
    kind, key = target.split(":", 1)
    if kind == "site":
        return SITES.get(key, (key.title(), ""))[0]
    return key.replace(".exe", "").capitalize()


def detect(now: datetime | None = None) -> list[dict]:
    """Hábitos confiáveis encontrados nos últimos 28 dias."""
    now = now or datetime.now()
    with _LOCK:
        days = _read()["days"]
    cutoff = (now - timedelta(days=28)).strftime("%Y-%m-%d")
    days = {k: v for k, v in days.items() if k >= cutoff and k != now.strftime("%Y-%m-%d")}
    if len(days) < MIN_DAYS:
        return []
    targets = {t for v in days.values() for t in v["firsts"]}
    out = []
    for t in targets:
        best = None
        for gname, wds in GROUPS.items():
            gdays = [v for v in days.values() if v["wd"] in wds]
            hits = [v["firsts"][t] for v in gdays if t in v["firsts"]]
            if len(hits) < MIN_DAYS or not gdays:
                continue
            cov = len(hits) / len(gdays)
            if cov < MIN_COVERAGE:
                continue
            med = statistics.median(hits)
            spread = statistics.median([abs(h - med) for h in hits])
            if spread > MAX_SPREAD_MIN:
                continue
            score = cov * len(hits)
            if not best or score > best["score"]:
                best = {"id": f"{t}|{gname}", "target": t, "name": _friendly(t), "group": gname,
                        "minute": int(med), "days": len(hits), "coverage": round(cov, 2),
                        "spread": round(spread, 1), "score": score}
        if best:
            out.append(best)
    out.sort(key=lambda h: -h["score"])
    return out


def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def arrival_departure() -> str:
    with _LOCK:
        days = _read()["days"]
    rows = [v for k, v in sorted(days.items())[-14:] if v["pres"][1] - v["pres"][0] >= 5]
    if len(rows) < 3:
        return "Ainda estou aprendendo seus horários de chegada e saída."
    ent = int(statistics.median(r["pres"][0] for r in rows))
    sai = int(statistics.median(r["pres"][1] for r in rows))
    return f"Você costuma ligar o PC por volta de {_hhmm(ent)} e parar por volta de {_hhmm(sai)}."


def summary() -> str:
    hs = detect()
    if not hs:
        with _LOCK:
            n = len(_read()["days"])
        return f"Ainda sem hábitos confiáveis ({n} dia(s) observados; preciso de pelo menos {MIN_DAYS}). " + arrival_departure()
    lines = [f"{h['name']} às {_hhmm(h['minute'])} ({h['group']}, {h['days']} dias)" for h in hs[:8]]
    return "Hábitos que aprendi: " + "; ".join(lines) + ". " + arrival_departure()


# ── quando perguntar / agir ───────────────────────────────────────────────────
def due(now: datetime | None = None) -> list[dict]:
    """Hábitos cujo horário é AGORA e que ainda não foram tratados hoje."""
    now = now or datetime.now()
    today = now.strftime("%Y-%m-%d")
    minute = now.hour * 60 + now.minute
    with _LOCK:
        d = _read()
    todays = d["days"].get(today, {}).get("firsts", {})
    res = []
    for h in detect(now):
        st = d["state"].get(h["id"], {})
        if st.get("status") == "never" or st.get("snooze") == today:
            continue
        if now.weekday() not in GROUPS[h["group"]]:
            continue
        if st.get("handled") == today or h["target"] in todays:
            continue
        if not (h["minute"] - 3 <= minute <= h["minute"] + 12):
            continue
        res.append({**h, "status": st.get("status", "ask")})
    return res


def mark_handled(hid: str, now: datetime | None = None) -> None:
    today = (now or datetime.now()).strftime("%Y-%m-%d")
    with _LOCK:
        d = _read()
        d["state"].setdefault(hid, {})["handled"] = today
        _write(d)


def set_status(hid: str, status: str, now: datetime | None = None) -> None:
    today = (now or datetime.now()).strftime("%Y-%m-%d")
    with _LOCK:
        d = _read()
        st = d["state"].setdefault(hid, {})
        if status == "snooze":
            st["snooze"] = today
        else:
            st["status"] = status
        _write(d)


def find(query: str) -> dict | None:
    q = (query or "").lower().strip()
    for h in detect():
        if q and (q == h["id"].lower() or q in h["name"].lower() or q in h["target"].lower()):
            return h
    return None


# ── executar ──────────────────────────────────────────────────────────────────
def open_target(h: dict) -> str:
    """Abre o site/app do hábito. Sites passam pelo navegador escolhido pelo usuário."""
    kind, key = h["target"].split(":", 1)
    try:
        if kind == "site":
            url = SITES.get(key, ("", ""))[1]
            if not url:
                return f"Não sei o endereço de {h['name']}."
            from core import navegador
            navegador.abrir_url(url)
            return f"{h['name']} aberto."
        subprocess.Popen(["cmd", "/c", "start", "", key], shell=False)
        return f"{h['name']} aberto."
    except Exception as e:                      # noqa: BLE001
        return f"Não consegui abrir {h['name']}: {e}"


def save_shortcut(h: dict) -> str:
    """Cria um atalho .url na pasta 'Jarvis Favoritos' da Área de Trabalho (reversível)."""
    kind, key = h["target"].split(":", 1)
    if kind != "site":
        return "Só sites podem virar atalho salvo."
    url = SITES.get(key, ("", ""))[1]
    folder = Path.home() / "Desktop" / "Jarvis Favoritos"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        f = folder / f"{h['name']}.url"
        f.write_text(f"[InternetShortcut]\nURL={url}\n", encoding="utf-8")
        try:
            from core import undo
            undo.push_undo(f"atalho {h['name']}", lambda: (f.unlink(), "Atalho removido.")[1])
        except Exception:
            pass
        return f"Atalho de {h['name']} salvo em 'Jarvis Favoritos' na Área de Trabalho."
    except Exception as e:                      # noqa: BLE001
        return f"Não consegui salvar o atalho: {e}"


def answer(query: str, resposta: str) -> str:
    """Resposta do usuário a uma sugestão: sim | sempre | salvar | nao | nunca."""
    h = find(query)
    if not h:
        return "Não encontrei esse hábito."
    r = (resposta or "").lower().strip()
    mark_handled(h["id"])
    if r in ("sim", "yes", "abrir"):
        return open_target(h)
    if r in ("sempre", "auto", "automatico", "automático"):
        set_status(h["id"], "auto")
        return open_target(h) + f" Daqui para frente abro {h['name']} sozinho nesse horário."
    if r in ("salvar", "atalho"):
        return save_shortcut(h)
    if r in ("nunca", "never"):
        set_status(h["id"], "never")
        return f"Combinado, nunca mais sugiro {h['name']}."
    set_status(h["id"], "snooze")
    return f"Certo, não insisto com {h['name']} hoje."


if __name__ == "__main__":
    print(summary())
