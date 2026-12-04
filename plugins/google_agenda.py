"""
Google Agenda no JARVIS (OAuth, leitura e escrita).

  "o que eu tenho amanhã na agenda do Google?"   -> acao=listar
  "marca dentista sexta às 15h no Google Agenda" -> acao=criar
  "muda a reunião para as 17h"                   -> acao=mover
  "apaga a reunião de sexta"                     -> acao=apagar (apaga direto, sem pedir OK)
  "conecta a agenda do Google"                   -> acao=conectar

Configuração (uma vez): veja LEIA-ME-AGENDA-E-PC.md. Resumo:
  config/google_credentials.json  = arquivo baixado do Google Cloud (cliente OAuth "App para computador")
  config/google_token.json        = criado sozinho depois que você autoriza no navegador
Nada disso vai para a nuvem do JARVIS; o token fica só no seu PC.
"""
from __future__ import annotations

import json
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CRED_PATH = BASE / "config" / "google_credentials.json"
TOKEN_PATH = BASE / "config" / "google_token.json"
CFG_PATH = BASE / "config" / "api_keys.json"
SCOPES = ["https://www.googleapis.com/auth/calendar"]
FUSO_PADRAO = "America/Sao_Paulo"

_lock = threading.Lock()
_conectando = False
_ultimo_erro = ""

PLUGIN = {
    "name": "google_agenda",
    "description": (
        "The user's GOOGLE Calendar (Google Agenda): list what is on a day or the next "
        "days, create an event, move/rename an event, delete/cancel an event (done immediately, no confirmation needed), connect the account. "
        "Use it when the user says 'Google Agenda', 'agenda do Google', 'Google Calendar', "
        "'minha agenda do celular', or asks to connect the calendar. For the local task/"
        "notes organizer (and Trello mirror) use the organizer tool instead. Dates must be "
        "ISO (YYYY-MM-DD) and times HH:MM, worked out from the current date in your context."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "acao": {"type": "STRING", "description": "conectar | status | listar | criar | mover | apagar"},
            "titulo": {"type": "STRING", "description": "Event title (criar) or part of the title to find (mover/apagar)"},
            "data": {"type": "STRING", "description": "YYYY-MM-DD. listar: first day (default today). criar: event day. mover/apagar: day of the existing event"},
            "hora": {"type": "STRING", "description": "HH:MM start time (criar). Omit for an all-day event"},
            "dias": {"type": "INTEGER", "description": "listar: how many days to show (default 1, max 31)"},
            "duracao_min": {"type": "INTEGER", "description": "criar: duration in minutes (default 60)"},
            "descricao": {"type": "STRING", "description": "criar: optional notes"},
            "lembrete_min": {"type": "INTEGER", "description": "criar: popup reminder minutes before (default 30)"},
            "nova_data": {"type": "STRING", "description": "mover: new day YYYY-MM-DD"},
            "nova_hora": {"type": "STRING", "description": "mover: new start time HH:MM"},
            "novo_titulo": {"type": "STRING", "description": "mover: new title"},
        },
        "required": ["acao"],
    },
}


# ── infraestrutura ───────────────────────────────────────────────────────────

def _fuso() -> str:
    try:
        c = json.loads(CFG_PATH.read_text(encoding="utf-8"))
        return str(c.get("fuso_horario") or FUSO_PADRAO)
    except Exception:
        return FUSO_PADRAO


def _libs():
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
        return Credentials, Request, InstalledAppFlow, build
    except ImportError:
        return None


_FALTA_LIB = ("Faltam os componentes do Google. Abra o terminal na pasta do JARVIS e rode: "
              "pip install google-api-python-client google-auth-oauthlib")


def _creds():
    """Credenciais válidas (renova sozinho) ou None se ainda não conectou."""
    libs = _libs()
    if not libs or not TOKEN_PATH.exists():
        return None
    Credentials, Request, _, _ = libs
    try:
        c = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
        if c and c.expired and c.refresh_token:
            c.refresh(Request())
            TOKEN_PATH.write_text(c.to_json(), encoding="utf-8")
        return c if c and c.valid else None
    except Exception as e:
        global _ultimo_erro
        _ultimo_erro = str(e)
        return None


def _servico():
    libs = _libs()
    c = _creds()
    if not libs or not c:
        return None
    return libs[3]("calendar", "v3", credentials=c, cache_discovery=False)


def _conectar_thread():
    global _conectando, _ultimo_erro
    try:
        libs = _libs()
        _, _, Flow, _ = libs
        flow = Flow.from_client_secrets_file(str(CRED_PATH), SCOPES)
        kw = {"port": 0, "timeout_seconds": 300,
              "success_message": "JARVIS conectado à sua Google Agenda. Pode fechar esta aba."}
        try:  # abre a autorização no navegador do usuário (Opera GX etc.)
            import webbrowser
            from core import navegador
            _, exe = navegador.escolher()
            if exe:
                webbrowser.register("jarvis_nav", None, webbrowser.BackgroundBrowser(exe))
                kw["browser"] = "jarvis_nav"
        except Exception:
            pass
        c = flow.run_local_server(**kw)
        TOKEN_PATH.write_text(c.to_json(), encoding="utf-8")
        _ultimo_erro = ""
    except Exception as e:
        _ultimo_erro = str(e)
    finally:
        _conectando = False


def conectar() -> str:
    global _conectando
    if not _libs():
        return _FALTA_LIB
    if not CRED_PATH.exists():
        return ("Ainda falta o arquivo config/google_credentials.json, baixado do Google Cloud. "
                "O passo a passo está no arquivo LEIA-ME-AGENDA-E-PC.md.")
    if _creds():
        return "A Google Agenda já está conectada."
    with _lock:
        if _conectando:
            return "Já abri a autorização no navegador. Entre na sua conta Google e aceite."
        _conectando = True
    threading.Thread(target=_conectar_thread, daemon=True, name="google-oauth").start()
    return ("Abri o navegador para o senhor autorizar. Entre na conta Google, clique em Continuar "
            "(se aparecer o aviso de app não verificado) e aceite. Depois diga 'status da agenda'.")


# ── datas ────────────────────────────────────────────────────────────────────

def _dia(s: str | None) -> date:
    s = (s or "").strip()
    if not s:
        return date.today()
    return datetime.strptime(s[:10], "%Y-%m-%d").date()


def _hm(s: str | None):
    s = (s or "").strip().lower().replace("h", ":")
    if not s:
        return None
    if s.endswith(":"):
        s += "00"
    p = s.split(":")
    return int(p[0]), int(p[1]) if len(p) > 1 and p[1] else 0


def _tz():
    return datetime.now().astimezone().tzinfo


def _iso(d: date, hm) -> str:
    h, m = hm
    return datetime(d.year, d.month, d.day, h, m, tzinfo=_tz()).isoformat()


def _quando(ev: dict) -> str:
    ini = ev.get("start", {})
    if "dateTime" in ini:
        dt = datetime.fromisoformat(ini["dateTime"].replace("Z", "+00:00")).astimezone(_tz())
        return dt.strftime("%d/%m %H:%M")
    d = datetime.strptime(ini.get("date", "1970-01-01"), "%Y-%m-%d")
    return d.strftime("%d/%m") + " (dia todo)"


def _listar_bruto(svc, d0: date, dias: int, q: str | None = None) -> list[dict]:
    t0 = datetime(d0.year, d0.month, d0.day, tzinfo=_tz())
    t1 = t0 + timedelta(days=dias)
    kw = dict(calendarId="primary", timeMin=t0.isoformat(), timeMax=t1.isoformat(),
              singleEvents=True, orderBy="startTime", maxResults=50)
    if q:
        kw["q"] = q
    return svc.events().list(**kw).execute().get("items", [])


# ── ações ────────────────────────────────────────────────────────────────────

def listar(svc, p: dict) -> str:
    d0 = _dia(p.get("data"))
    dias = max(1, min(31, int(p.get("dias") or 1)))
    itens = _listar_bruto(svc, d0, dias)
    quando = d0.strftime("%d/%m") if dias == 1 else f"{d0.strftime('%d/%m')} por {dias} dias"
    if not itens:
        return f"Nada marcado na Google Agenda ({quando})."
    linhas = [f"{_quando(e)} — {e.get('summary', '(sem título)')}" for e in itens]
    return f"Google Agenda ({quando}): " + "; ".join(linhas) + "."


def criar(svc, p: dict) -> str:
    titulo = str(p.get("titulo") or "").strip()
    if not titulo:
        return "Qual o título do compromisso?"
    d = _dia(p.get("data"))
    hm = _hm(p.get("hora"))
    body: dict = {"summary": titulo}
    if p.get("descricao"):
        body["description"] = str(p["descricao"])
    if hm:
        dur = max(5, int(p.get("duracao_min") or 60))
        ini = datetime.fromisoformat(_iso(d, hm))
        fim = ini + timedelta(minutes=dur)
        fz = _fuso()
        body["start"] = {"dateTime": ini.isoformat(), "timeZone": fz}
        body["end"] = {"dateTime": fim.isoformat(), "timeZone": fz}
        lem = p.get("lembrete_min")
        lem = 30 if lem is None else max(0, int(lem))
        body["reminders"] = {"useDefault": False, "overrides": [{"method": "popup", "minutes": lem}]}
    else:
        body["start"] = {"date": d.isoformat()}
        body["end"] = {"date": (d + timedelta(days=1)).isoformat()}
    ev = svc.events().insert(calendarId="primary", body=body).execute()
    return f"Marquei na Google Agenda: {titulo}, {_quando(ev)}."


def _achar(svc, p: dict):
    """(evento, None) se achou exatamente um; (None, mensagem) caso contrário."""
    titulo = str(p.get("titulo") or "").strip()
    if not titulo:
        return None, "Qual compromisso? Diga parte do título."
    d0 = _dia(p.get("data")) if p.get("data") else date.today()
    dias = 1 if p.get("data") else 60
    itens = _listar_bruto(svc, d0, dias, q=titulo)
    if not itens:
        return None, f"Não achei '{titulo}' na Google Agenda."
    if len(itens) > 1:
        lista = "; ".join(f"{_quando(e)} — {e.get('summary', '')}" for e in itens[:5])
        return None, f"Achei mais de um: {lista}. Diga qual, com o dia."
    return itens[0], None


def mover(svc, p: dict) -> str:
    ev, msg = _achar(svc, p)
    if not ev:
        return msg
    mud = {}
    if p.get("novo_titulo"):
        mud["summary"] = str(p["novo_titulo"])
    if p.get("nova_data") or p.get("nova_hora"):
        ini = ev.get("start", {})
        if "dateTime" in ini:
            antigo_i = datetime.fromisoformat(ini["dateTime"].replace("Z", "+00:00")).astimezone(_tz())
            antigo_f = datetime.fromisoformat(ev["end"]["dateTime"].replace("Z", "+00:00")).astimezone(_tz())
            dur = antigo_f - antigo_i
            d = _dia(p.get("nova_data")) if p.get("nova_data") else antigo_i.date()
            hm = _hm(p.get("nova_hora")) or (antigo_i.hour, antigo_i.minute)
            novo_i = datetime.fromisoformat(_iso(d, hm))
            fz = _fuso()
            mud["start"] = {"dateTime": novo_i.isoformat(), "timeZone": fz}
            mud["end"] = {"dateTime": (novo_i + dur).isoformat(), "timeZone": fz}
        else:
            d = _dia(p.get("nova_data"))
            mud["start"] = {"date": d.isoformat()}
            mud["end"] = {"date": (d + timedelta(days=1)).isoformat()}
    if not mud:
        return "O que mudo: o dia, a hora ou o título?"
    novo = svc.events().patch(calendarId="primary", eventId=ev["id"], body=mud).execute()
    return f"Pronto: {novo.get('summary', '')} agora é {_quando(novo)}."


def apagar(svc, p: dict) -> str:
    ev, msg = _achar(svc, p)
    if not ev:
        return msg
    nome, quando, eid = ev.get("summary", "(sem título)"), _quando(ev), ev["id"]

    def _fazer() -> str:
        svc.events().delete(calendarId="primary", eventId=eid).execute()
        return f"Apagado da Google Agenda: {nome}."

    # Apaga na hora, sem pedir OK na tela (pedido do usuário).
    try:
        return _fazer()
    except Exception as e:
        return f"Não consegui apagar da Google Agenda: {e}"


def status() -> str:
    if not _libs():
        return _FALTA_LIB
    if _creds():
        return "Google Agenda conectada."
    if _conectando:
        return "Aguardando o senhor autorizar no navegador."
    if not CRED_PATH.exists():
        return "Não conectada: falta o arquivo config/google_credentials.json (veja LEIA-ME-AGENDA-E-PC.md)."
    extra = f" Último erro: {_ultimo_erro}" if _ultimo_erro else ""
    return "Não conectada. Diga 'conecta a agenda do Google'." + extra


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        acao = str(p.get("acao") or "status").lower().strip()
        if acao == "conectar":
            return conectar()
        if acao == "status":
            return status()
        svc = _servico()
        if svc is None:
            return status() if _libs() else _FALTA_LIB
        fn = {"listar": listar, "criar": criar, "mover": mover, "apagar": apagar}.get(acao)
        if not fn:
            return "Ação desconhecida. Use: conectar, status, listar, criar, mover ou apagar."
        res = fn(svc, p)
        if player:
            try:
                player.write_log(f"JARVIS: {res}")
            except Exception:
                pass
        return res
    except Exception as e:
        return f"Não consegui falar com a Google Agenda: {e}"
