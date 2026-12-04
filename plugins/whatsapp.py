"""
WhatsApp no JARVIS (dispositivo vinculado — não precisa do celular ligado
nem do WhatsApp aberto no PC).

  • "manda mensagem pro João dizendo que já saí"      -> acao=enviar
  • "tem mensagem nova?" / "lê a mensagem da Maria"    -> acao=ler (toca áudios)
  • "toca o áudio do Pedro"                            -> acao=audio
  • "conecta o WhatsApp"                               -> acao=conectar (mostra o QR)
  • "quais minhas últimas conversas?"                  -> acao=conversas
  • "me mostra a conversa com o João"                  -> acao=historico
  • "procura a mensagem sobre o aluguel"               -> acao=buscar
  • "quem é esse contato?" / "meus contatos"           -> acao=contato / contatos
  • "liga pro João" / "chamada de vídeo pra Maria"     -> acao=ligar (app WhatsApp para Windows)

A parte que fala com o WhatsApp roda em Node (whatsapp/bridge.js). Este arquivo
inicia essa ponte, escuta as mensagens que chegam e mostra a notificação.
"""
from __future__ import annotations

import atexit
import difflib
import json
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path

try:
    import requests
except ImportError:
    requests = None

BASE = Path(__file__).resolve().parent.parent
WA_DIR = BASE / "whatsapp"
DB_PATH = WA_DIR / "wa.db"
CFG_PATH = BASE / "config" / "api_keys.json"

PLUGIN = {
    "name": "whatsapp",
    "description": (
        "Control the user's WhatsApp by voice. Works even if the phone is away or WhatsApp is "
        "closed. READING: acao='ler' reads the NEW/unread messages out loud (optionally only from "
        "one contato), marks them as read and PLAYS any voice message. acao='conversas' lists the "
        "most recent conversations (people and groups) with the last message, when it arrived and "
        "how many are unread (quantidade = how many, default 8). acao='historico' reads the last "
        "messages of ONE conversation, both sides, WITHOUT marking as read (needs contato = name "
        "of person or group; quantidade default 10). acao='buscar' searches saved messages for a "
        "word or phrase (needs termo; contato optional). acao='contato' gives details about one "
        "person (number, saved in phonebook or not, how many messages, last interaction). "
        "acao='contatos' lists the user's WhatsApp contacts (contato optional = filter by name). "
        "acao='audio' plays the latest voice message from a contato again. "
        "SENDING: acao='enviar' sends a text message (needs contato = person's name or phone "
        "number, and texto). CALLING: acao='ligar' places a WhatsApp call through the WhatsApp "
        "app for Windows, dialing straight away with no confirmation (needs contato; tipo = 'voz' "
        "(default) or 'video'); the WhatsApp window is minimized and a 'in a call with X' badge "
        "stays in the corner of the screen. acao='desligar' hangs up the current call. LINK: acao='conectar' starts the link with WhatsApp and shows "
        "the QR code (first time only). acao='status' tells if it is connected. "
        "Use for: 'manda mensagem pra...', 'responde...', 'tem mensagem nova?', 'o que a fulana "
        "mandou?', 'lê a mensagem', 'quais minhas últimas conversas?', 'me mostra a conversa com "
        "o João', 'o que o João falou ontem?', 'procura a mensagem em que falei de X', 'quem é "
        "esse contato?', 'toca o áudio', 'liga pro...', 'faz uma chamada de vídeo pra...'. "
        "Never invent message contents: report ONLY what the tool returns, and for 'enviar' send "
        "exactly what the user dictated."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "acao": {"type": "STRING",
                     "description": "enviar | ler | conversas | historico | buscar | contato | "
                                    "contatos | audio | ligar | desligar | conectar | status | desconectar"},
            "contato": {"type": "STRING", "description": "Nome do contato/grupo ou número com DDD"},
            "texto": {"type": "STRING", "description": "Texto a enviar (somente para enviar)"},
            "termo": {"type": "STRING", "description": "Palavra/frase a procurar (somente para buscar)"},
            "quantidade": {"type": "INTEGER",
                           "description": "conversas/historico/buscar: quantos itens (padrão 8/10/8)"},
            "tipo": {"type": "STRING", "description": "ligar: 'voz' (padrão) ou 'video'"},
        },
        "required": ["acao"],
    },
}

_lock = threading.RLock()
_proc: subprocess.Popen | None = None
_port = 0
_token = ""
_state = "parado"
_player = None
_contatos: dict[str, dict] = {}          # jid -> {nome, numero}
_contatos_em = 0.0
_after = 0
_boot = ""
_threads_ok = False
_instalando = False
_grupos: dict[str, str] = {}          # jid do grupo -> nome
_grupos_em = 0.0


# ── utilidades ───────────────────────────────────────────────────────────────

def _cfg() -> dict:
    try:
        return json.loads(CFG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return " ".join(s.lower().split())


def _db() -> sqlite3.Connection:
    WA_DIR.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=20)
    c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS msgs (
        msg_id TEXT PRIMARY KEY, jid TEXT, ts INTEGER, from_me INTEGER, kind TEXT,
        texto TEXT, audio TEXT, seg INTEGER, lida INTEGER DEFAULT 0,
        chave TEXT, push TEXT, grupo INTEGER DEFAULT 0)""")
    c.execute("CREATE INDEX IF NOT EXISTS ix_m_jid ON msgs(jid, ts)")
    if "participante" not in [r[1] for r in c.execute("PRAGMA table_info(msgs)")]:
        c.execute("ALTER TABLE msgs ADD COLUMN participante TEXT DEFAULT ''")   # quem falou, nos grupos
    return c


def _node() -> str | None:
    p = shutil.which("node")
    if p:
        return p
    for cand in (r"C:\Program Files\nodejs\node.exe", r"C:\Program Files (x86)\nodejs\node.exe"):
        if os.path.exists(cand):
            return cand
    return None


def _npm() -> str | None:
    p = shutil.which("npm.cmd") or shutil.which("npm")
    if p:
        return p
    for cand in (r"C:\Program Files\nodejs\npm.cmd",):
        if os.path.exists(cand):
            return cand
    return None


def _flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def _log(txt: str) -> None:
    print(f"[WhatsApp] {txt}")
    if _player:
        try:
            _player.write_log(f"SYS: {txt}")
        except Exception:
            pass


# ── ponte (Node) ─────────────────────────────────────────────────────────────

def _api(path: str, body: dict | None = None, timeout: float = 20):
    if not _port or requests is None:
        raise RuntimeError("a ponte do WhatsApp não está rodando")
    h = {"x-token": _token}
    url = f"http://127.0.0.1:{_port}{path}"
    r = requests.post(url, json=body, headers=h, timeout=timeout) if body is not None \
        else requests.get(url, headers=h, timeout=timeout)
    data = r.json()
    if r.status_code >= 400:
        raise RuntimeError(data.get("error") or f"erro {r.status_code}")
    return data


def _instalar_dependencias() -> bool:
    global _instalando
    if (WA_DIR / "node_modules" / "@whiskeysockets").exists():
        return True
    npm = _npm()
    if not npm:
        return False
    _instalando = True
    try:
        _log("Instalando componentes do WhatsApp (só na primeira vez, 1-2 minutos)...")
        r = subprocess.run([npm, "install", "--omit=dev", "--no-audit", "--no-fund"],
                           cwd=str(WA_DIR), capture_output=True, text=True,
                           timeout=600, creationflags=_flags(), shell=False)
        if r.returncode != 0:
            _log("Falha ao instalar: " + (r.stderr or r.stdout)[-300:])
            return False
        return True
    except Exception as e:
        _log(f"Falha ao instalar: {e}")
        return False
    finally:
        _instalando = False


def _iniciar_ponte() -> str:
    """Sobe a ponte se ainda não estiver rodando. Devolve '' se ok, ou o motivo."""
    global _proc, _port, _token, _after, _boot
    with _lock:
        if _proc and _proc.poll() is None:
            return ""
        node = _node()
        if not node:
            return ("O Node.js não está instalado. Instale a versão LTS em nodejs.org, "
                    "reinicie o JARVIS e peça de novo.")
        if _instalando:
            return "Ainda estou instalando os componentes do WhatsApp, aguarde um minuto."
        if not _instalar_dependencias():
            return "Não consegui instalar os componentes do WhatsApp (veja o console)."
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        _port = s.getsockname()[1]
        s.close()
        _token = secrets.token_hex(16)
        env = dict(os.environ, WA_PORT=str(_port), WA_TOKEN=_token)
        _proc = subprocess.Popen([node, "bridge.js"], cwd=str(WA_DIR), env=env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=_flags())
        _after, _boot = 0, ""
    for _ in range(40):                      # espera a ponte responder
        time.sleep(0.25)
        try:
            _api("/status", timeout=2)
            return ""
        except Exception:
            if _proc and _proc.poll() is not None:
                return "A ponte do WhatsApp fechou ao iniciar."
    return "A ponte do WhatsApp demorou para iniciar."


def _parar_ponte() -> None:
    global _proc
    try:
        if _proc and _proc.poll() is None:
            _proc.terminate()
    except Exception:
        pass


atexit.register(_parar_ponte)


def _status() -> dict:
    try:
        return _api("/status", timeout=3)
    except Exception:
        return {"state": "parado", "qr": ""}


# ── contatos ─────────────────────────────────────────────────────────────────

def _atualizar_contatos(force: bool = False) -> None:
    global _contatos_em
    if not force and time.time() - _contatos_em < 60:
        return
    try:
        lst = _api("/contacts", timeout=10).get("contacts", [])
    except Exception:
        return
    novo = {}
    for c in lst:
        jid = c.get("jid", "")
        if not jid.endswith("@s.whatsapp.net"):
            continue
        nome = c.get("name") or c.get("notify") or ""
        novo[jid] = {"nome": nome, "numero": c.get("number", ""), "agenda": bool(c.get("name"))}
    # nomes vistos em mensagens recebidas
    try:
        with _lock, _db() as db:
            for r in db.execute("SELECT jid, push FROM msgs WHERE push != '' AND from_me=0 "
                                "GROUP BY jid"):
                if r["jid"] in novo and not novo[r["jid"]]["nome"]:
                    novo[r["jid"]]["nome"] = r["push"]
                elif r["jid"] not in novo and r["jid"].endswith("@s.whatsapp.net"):
                    novo[r["jid"]] = {"nome": r["push"], "numero": r["jid"].split("@")[0],
                                      "agenda": False}
    except Exception:
        pass
    _contatos.clear()
    _contatos.update(novo)
    _contatos_em = time.time()


def _nome_de(jid: str) -> str:
    c = _contatos.get(jid)
    if c and c["nome"]:
        return c["nome"]
    if jid.endswith("@g.us"):
        return _grupos.get(jid) or "um grupo"
    return jid.split("@")[0].split(":")[0]


def _atualizar_grupos(force: bool = False) -> None:
    global _grupos_em
    if not force and time.time() - _grupos_em < 300:
        return
    lst = None
    try:
        lst = _api("/groups", timeout=15).get("groups", [])
    except Exception:
        try:                                    # ponte parada: usa o que ficou salvo
            salvo = json.loads((WA_DIR / "groups.json").read_text(encoding="utf-8"))
            lst = [{"jid": k, "name": v} for k, v in salvo.items()]
        except Exception:
            return
    novo = {g["jid"]: g["name"] for g in lst if g.get("jid") and g.get("name")}
    if novo or force:
        _grupos.clear()
        _grupos.update(novo)
    _grupos_em = time.time()


def _pontuar(nq: str, nn: str) -> float:
    if nn == nq:
        return 1.0
    if nq in nn.split():
        return 0.92
    if nq in nn:
        return 0.85
    s = difflib.SequenceMatcher(None, nq, nn).ratio() * 0.9
    for parte in nn.split():
        s = max(s, difflib.SequenceMatcher(None, nq, parte).ratio() * 0.9)
    return s


def _resolver(consulta: str, grupos: bool = False) -> tuple[str | None, str]:
    """Nome/número -> (jid_ou_numero, mensagem_de_erro). Se ambíguo, lista as opções."""
    q = str(consulta or "").strip()
    if not q:
        return None, "Para quem?"
    digitos = "".join(ch for ch in q if ch.isdigit())
    if len(digitos) >= 8 and sum(ch.isalpha() for ch in q) == 0:
        if len(digitos) <= 11:                     # sem código do país: assume Brasil
            digitos = "55" + digitos
        return digitos, ""
    apelidos = {_norm(k): v for k, v in (_cfg().get("whatsapp_apelidos") or {}).items()}
    if _norm(q) in apelidos:
        return "".join(ch for ch in str(apelidos[_norm(q)]) if ch.isdigit()), ""

    _atualizar_contatos(force=True)
    nq = _norm(q)
    pontos: list[tuple[float, str]] = []
    for jid, c in _contatos.items():
        nn = _norm(c["nome"])
        if not nn:
            continue
        if nn == nq:
            s = 1.0
        elif nq in nn.split():
            s = 0.92
        elif nq in nn:
            s = 0.85
        else:
            s = difflib.SequenceMatcher(None, nq, nn).ratio() * 0.9
            for parte in nn.split():
                s = max(s, difflib.SequenceMatcher(None, nq, parte).ratio() * 0.9)
        if c.get("agenda"):
            s += 0.02
        pontos.append((s, jid))
    if grupos:
        _atualizar_grupos()
        for jid, nome in _grupos.items():
            nn = _norm(nome)
            if nn:
                pontos.append((_pontuar(nq, nn), jid))
    pontos.sort(reverse=True)
    if not pontos or pontos[0][0] < 0.72:
        return None, (f"Não achei ninguém chamado {q} no seu WhatsApp. "
                      "Diga o número com DDD ou o nome como está salvo.")
    melhor = pontos[0]
    if len(pontos) > 1 and pontos[1][0] >= melhor[0] - 0.06 and pontos[1][1] != melhor[1]:
        ops = [_nome_de(j) for sc, j in pontos[:3] if sc >= melhor[0] - 0.15]
        return None, f"Tenho mais de um '{q}': {', '.join(ops)}. Qual deles?"
    return melhor[1], ""


# ── mensagens que chegam ─────────────────────────────────────────────────────

def _guardar_evento(ev: dict) -> bool:
    """Grava no banco. Devolve True se era mensagem nova."""
    with _lock, _db() as db:
        cur = db.execute(
            "INSERT OR IGNORE INTO msgs(msg_id, jid, ts, from_me, kind, texto, audio, seg, "
            "lida, chave, push, grupo, participante) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ev["msg_id"], ev["jid"], ev["ts"], int(ev["from_me"]), ev["kind"], ev.get("text", ""),
             ev.get("audio_path", ""), ev.get("seconds", 0), 1 if ev["from_me"] else 0,
             json.dumps(ev.get("key") or {}), ev.get("push_name", ""), int(ev.get("group", False)),
             ev.get("participant", "")))
        return cur.rowcount > 0


_KIND_PT = {"audio": "um áudio", "image": "uma foto", "video": "um vídeo", "document": "um documento",
            "sticker": "uma figurinha", "location": "uma localização", "contact": "um contato",
            "other": "uma mensagem"}


def _resumo(ev: dict) -> str:
    if ev["kind"] == "text":
        return ev.get("text", "")
    base = _KIND_PT.get(ev["kind"], "uma mensagem")
    return f"enviou {base}" + (f": {ev['text']}" if ev.get("text") else "")


def _na_memoria(quem: str, texto: str) -> None:
    if not _cfg().get("whatsapp_na_memoria"):
        return
    try:
        from core import memoria_infinita
        memoria_infinita.registrar("whatsapp", f"{quem}: {texto}")
    except Exception:
        pass


def _processar(events: list[dict]) -> None:
    novas = []
    for ev in events:
        t = ev.get("type")
        if t == "msg":
            if _guardar_evento(ev) and ev.get("live") and not ev["from_me"]:
                novas.append(ev)
        elif t == "call":
            try:
                from core.wa_toast import show_toast
                show_toast("📞 WhatsApp", f"{_nome_de(ev['jid'])} está te ligando", "#ffb300")
            except Exception:
                pass
    if not novas:
        return
    _atualizar_contatos()
    limite = time.time() - 6 * 3600
    mostrar = [e for e in novas if not e.get("group") and e["ts"] >= limite]
    try:
        from core.wa_toast import show_toast
    except Exception:
        show_toast = None
    for ev in mostrar[:4]:
        nome = _nome_de(ev["jid"])
        resumo = _resumo(ev)
        if ev["kind"] != "text":
            resumo = f"📎 {nome} {resumo}" if ev["kind"] != "audio" else f"🎤 áudio de {ev['seconds']}s"
        if show_toast:
            show_toast(f"💬 {nome}", resumo[:180])
        _na_memoria(nome, resumo)
    if len(mostrar) > 4 and show_toast:
        show_toast("💬 WhatsApp", f"+{len(mostrar) - 4} mensagens novas")
    if _player and mostrar:
        try:
            _player.write_log(f"SYS: WhatsApp — {len(mostrar)} mensagem(ns) nova(s)")
        except Exception:
            pass


def _loop_eventos() -> None:
    global _after, _boot
    while True:
        time.sleep(1.5)
        try:
            if not _proc or _proc.poll() is not None:
                continue
            d = _api(f"/events?after={_after}", timeout=5)
            if d.get("boot") != _boot:
                _boot = d.get("boot")
                _after = 0
                d = _api("/events?after=0", timeout=5)
            evs = d.get("events", [])
            if evs:
                _after = max(e["id"] for e in evs)
                _processar(evs)
        except Exception:
            pass


def _loop_vigia() -> None:
    """Se a ponte cair, sobe de novo (só se o WhatsApp já foi vinculado)."""
    while True:
        time.sleep(20)
        try:
            if (WA_DIR / "auth").exists() and not (_proc and _proc.poll() is None):
                _iniciar_ponte()
        except Exception:
            pass


def _arrancar_em_segundo_plano() -> None:
    global _threads_ok
    if _threads_ok:
        return
    _threads_ok = True
    threading.Thread(target=_loop_eventos, daemon=True, name="wa-eventos").start()
    threading.Thread(target=_loop_vigia, daemon=True, name="wa-vigia").start()
    if (WA_DIR / "auth").exists() and _node():          # já vinculado: sobe sozinho
        threading.Thread(target=_iniciar_ponte, daemon=True, name="wa-start").start()


_arrancar_em_segundo_plano()


# ── áudio ────────────────────────────────────────────────────────────────────

def _tocar(paths: list[str]) -> None:
    def work():
        if _player is not None:
            try:
                _player.external_audio = True       # o microfone do JARVIS ignora enquanto toca
            except Exception:
                pass
        try:
            for p in paths:
                _tocar_um(p)
        finally:
            time.sleep(0.8)
            if _player is not None:
                try:
                    _player.external_audio = False
                except Exception:
                    pass
    threading.Thread(target=work, daemon=True, name="wa-audio").start()


def _tocar_um(path: str) -> None:
    try:
        import numpy as np
        import sounddevice as sd
        import soundfile as sf
        data, sr = sf.read(path, dtype="float32", always_2d=False)
        try:
            sd.play(data, sr)
        except Exception:
            alvo = int(sd.query_devices(kind="output")["default_samplerate"])
            if alvo != sr:
                n = int(len(data) * alvo / sr)
                data = np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data
                                 ).astype("float32")
            sd.play(data, alvo)
        sd.wait()
        return
    except Exception as e:
        print(f"[WhatsApp] soundfile falhou ({e}); tentando ffmpeg")
    ff = shutil.which("ffmpeg")
    if ff:
        wav = str(Path(path).with_suffix(".wav"))
        try:
            subprocess.run([ff, "-y", "-loglevel", "error", "-i", path, wav],
                           check=True, creationflags=_flags(), timeout=60)
            import sounddevice as sd
            import soundfile as sf
            d, sr = sf.read(wav, dtype="float32")
            sd.play(d, sr)
            sd.wait()
            return
        except Exception as e:
            print(f"[WhatsApp] ffmpeg falhou: {e}")
    if sys.platform == "win32":
        os.startfile(path)                           # último recurso: player padrão do Windows
        time.sleep(15)


# ── ações ────────────────────────────────────────────────────────────────────

def _garantir_conectado() -> str:
    erro = _iniciar_ponte()
    if erro:
        return erro
    st = _status()
    if st["state"] == "open":
        return ""
    if st["state"] in ("qr", "logged_out"):
        return ("O WhatsApp ainda não está vinculado. Peça 'conectar o WhatsApp' para eu "
                "mostrar o código QR.")
    for _ in range(16):                              # reconectando
        time.sleep(0.5)
        if _status()["state"] == "open":
            return ""
    return "O WhatsApp ainda está conectando. Tente de novo em instantes."


def _acao_conectar() -> str:
    erro = _iniciar_ponte()
    if erro:
        return erro
    for _ in range(40):
        st = _status()
        if st["state"] == "open":
            return "O WhatsApp já está conectado, senhor."
        if st["state"] == "qr" and st.get("qr"):
            try:
                if sys.platform == "win32":
                    os.startfile(st["qr"])
                else:
                    import webbrowser
                    webbrowser.open(Path(st["qr"]).as_uri())
            except Exception:
                pass
            return ("Abri o código QR na tela. No celular: WhatsApp > Configurações > "
                    "Aparelhos conectados > Conectar um aparelho, e aponte a câmera para o código. "
                    "Depois me avise.")
        time.sleep(0.5)
    return "Ainda estou preparando o código QR. Peça 'conectar o WhatsApp' de novo em alguns segundos."


def _acao_enviar(contato: str, texto: str) -> str:
    texto = (texto or "").strip()
    if not texto:
        return "O que devo escrever na mensagem?"
    erro = _garantir_conectado()
    if erro:
        return erro
    alvo, erro = _resolver(contato)
    if not alvo:
        return erro
    try:
        r = _api("/send", {"to": alvo, "text": texto}, timeout=30)
    except Exception as e:
        return f"Não consegui enviar: {e}"
    _atualizar_contatos(force=True)
    nome = _nome_de(r.get("jid", alvo + "@s.whatsapp.net"))
    _na_memoria(f"eu para {nome}", texto)
    return f"Mensagem enviada para {nome}."


def _marcar_lidas(rows) -> None:
    ids = [r["msg_id"] for r in rows]
    if not ids:
        return
    keys = []
    for r in rows:
        try:
            keys.append(json.loads(r["chave"]))
        except Exception:
            pass
    with _lock, _db() as db:
        db.execute(f"UPDATE msgs SET lida=1 WHERE msg_id IN ({','.join('?' * len(ids))})", ids)
    try:
        _api("/read", {"keys": keys}, timeout=10)
    except Exception:
        pass


def _acao_ler(contato: str) -> str:
    erro = _iniciar_ponte() if not (_proc and _proc.poll() is None) else ""
    _atualizar_contatos()
    jid = None
    if contato:
        alvo, e = _resolver(contato)
        if not alvo:
            return e
        jid = alvo if "@" in alvo else alvo + "@s.whatsapp.net"
    with _lock, _db() as db:
        if jid:
            rows = db.execute("SELECT * FROM msgs WHERE jid=? AND from_me=0 AND lida=0 "
                              "ORDER BY ts", (jid,)).fetchall()
            if not rows:
                rows = list(reversed(db.execute(
                    "SELECT * FROM msgs WHERE jid=? AND from_me=0 ORDER BY ts DESC LIMIT 3",
                    (jid,)).fetchall()))
                if not rows:
                    return f"Não há mensagens de {_nome_de(jid)} guardadas ainda."
        else:
            rows = db.execute("SELECT * FROM msgs WHERE from_me=0 AND lida=0 AND grupo=0 "
                              "ORDER BY ts").fetchall()
    if not rows:
        return "Nenhuma mensagem nova no WhatsApp." + (f" ({erro})" if erro else "")

    por_pessoa: dict[str, list] = {}
    for r in rows:
        por_pessoa.setdefault(r["jid"], []).append(r)
    falas, tela, audios = [], [], []
    for j, msgs in list(por_pessoa.items())[:6]:
        nome = _nome_de(j)
        partes = []
        for m in msgs[-6:]:
            if m["kind"] == "text":
                partes.append(m["texto"])
            elif m["kind"] == "audio":
                partes.append(f"[áudio de {m['seg']}s]")
                if m["audio"] and os.path.exists(m["audio"]):
                    audios.append(m["audio"])
            else:
                partes.append(f"[{_KIND_PT.get(m['kind'], 'mensagem')}"
                              + (f": {m['texto']}" if m["texto"] else "") + "]")
        falas.append(f"{nome} disse: " + " ... ".join(partes))
        tela.append(f"{nome}\n  " + "\n  ".join(partes))
    _marcar_lidas(rows)
    if _player:
        try:
            _player.show_content("WhatsApp", "\n\n".join(tela))
        except Exception:
            pass
    saida = " | ".join(falas)
    if audios:
        _tocar(audios)
        saida += " (Estou reproduzindo o áudio agora; não fale por cima dele.)"
    return saida


def _acao_audio(contato: str) -> str:
    if not contato:
        return "De quem é o áudio?"
    alvo, e = _resolver(contato)
    if not alvo:
        return e
    jid = alvo if "@" in alvo else alvo + "@s.whatsapp.net"
    with _lock, _db() as db:
        r = db.execute("SELECT * FROM msgs WHERE jid=? AND kind='audio' AND from_me=0 "
                       "AND audio != '' ORDER BY ts DESC LIMIT 1", (jid,)).fetchone()
    if not r or not os.path.exists(r["audio"]):
        return f"Não tenho nenhum áudio de {_nome_de(jid)} guardado."
    _tocar([r["audio"]])
    return f"Reproduzindo o último áudio de {_nome_de(jid)}."


# ── leitura: conversas, histórico, busca, contatos ───────────────────────────

_DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def _quando(ts: int) -> str:
    t = time.localtime(ts)
    hm = time.strftime("%H:%M", t)
    dia = time.strftime("%Y-%m-%d", t)
    if dia == time.strftime("%Y-%m-%d"):
        return f"hoje às {hm}"
    if dia == time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400)):
        return f"ontem às {hm}"
    if time.time() - ts < 6 * 86400:
        return f"{_DIAS[t.tm_wday]} às {hm}"
    return time.strftime("%d/%m", t) + f" às {hm}"


def _texto_msg(r) -> str:
    k = r["kind"]
    if k == "text":
        return r["texto"] or ""
    if k == "audio":
        return f"[áudio de {r['seg']}s]"
    base = _KIND_PT.get(k, "uma mensagem")
    return f"[{base}" + (f": {r['texto']}" if r["texto"] else "") + "]"


def _quem(r) -> str:
    if r["from_me"]:
        return "Você"
    if r["grupo"]:
        part = (r["participante"] if "participante" in r.keys() else "") or ""
        nome = (_contatos.get(part) or {}).get("nome") if part else ""
        return nome or r["push"] or (part.split("@")[0].split(":")[0] if part else "alguém")
    return _nome_de(r["jid"])


def _curto(txt: str, n: int = 160) -> str:
    txt = " ".join(str(txt or "").split())
    return txt if len(txt) <= n else txt[: n - 1] + "…"


def _qtd(v, padrao: int, maximo: int) -> int:
    try:
        n = int(v)
    except Exception:
        n = padrao
    return max(1, min(n, maximo))


def _mostrar(titulo: str, texto: str) -> None:
    if _player:
        try:
            _player.show_content(titulo, texto)
        except Exception:
            pass


def _preparar_leitura() -> None:
    """Lê do banco local (funciona mesmo com a ponte parada); sobe a ponte se der."""
    if not (_proc and _proc.poll() is None) and (WA_DIR / "auth").exists():
        _iniciar_ponte()
    _atualizar_contatos()
    _atualizar_grupos()


def _jid_de(alvo: str) -> str:
    return alvo if "@" in alvo else alvo + "@s.whatsapp.net"


def _acao_conversas(qtd: int) -> str:
    _preparar_leitura()
    with _lock, _db() as db:
        rows = db.execute(
            "SELECT jid, MAX(ts) AS ultimo, MAX(grupo) AS grupo, "
            "SUM(CASE WHEN from_me=0 AND lida=0 THEN 1 ELSE 0 END) AS nao_lidas "
            "FROM msgs GROUP BY jid ORDER BY ultimo DESC LIMIT ?", (qtd,)).fetchall()
        ultimas = {r["jid"]: db.execute("SELECT * FROM msgs WHERE jid=? ORDER BY ts DESC LIMIT 1",
                                        (r["jid"],)).fetchone() for r in rows}
    if not rows:
        return "Ainda não tenho nenhuma conversa do WhatsApp guardada."
    falas, tela = [], []
    for r in rows:
        m = ultimas[r["jid"]]
        nome = _nome_de(r["jid"]) + (" (grupo)" if r["grupo"] else "")
        quem = _quem(m)
        corpo = _curto(_texto_msg(m))
        linha = f"{nome} — {quem}: {corpo} ({_quando(m['ts'])})"
        if r["nao_lidas"]:
            linha += f" — {r['nao_lidas']} não lida(s)"
        falas.append(linha)
        tela.append(linha)
    _mostrar("WhatsApp — conversas recentes", "\n\n".join(tela))
    return "Conversas recentes (da mais nova para a mais antiga): " + " | ".join(falas)


def _acao_historico(contato: str, qtd: int) -> str:
    if not contato:
        return "De qual conversa? Diga o nome da pessoa ou do grupo."
    _preparar_leitura()
    alvo, e = _resolver(contato, grupos=True)
    if not alvo:
        return e
    jid = _jid_de(alvo)
    with _lock, _db() as db:
        rows = list(reversed(db.execute(
            "SELECT * FROM msgs WHERE jid=? ORDER BY ts DESC LIMIT ?", (jid, qtd)).fetchall()))
    nome = _nome_de(jid)
    if not rows:
        return (f"Não tenho mensagens guardadas de {nome}. Eu só guardo o que chegou ou foi "
                "enviado depois que o WhatsApp foi vinculado ao JARVIS.")
    linhas = [f"{_quem(r)} ({_quando(r['ts'])}): {_curto(_texto_msg(r), 300)}" for r in rows]
    _mostrar(f"WhatsApp — {nome}", "\n".join(linhas))
    audios = sum(1 for r in rows if r["kind"] == "audio" and not r["from_me"])
    extra = (f" Há {audios} áudio(s) nessa conversa; posso tocar o mais recente se quiser."
             if audios else "")
    cab = ("Última mensagem da conversa com " if len(rows) == 1
           else f"Últimas {len(rows)} mensagens da conversa com ")
    return f"{cab}{nome}: " + " | ".join(linhas) + extra


def _acao_buscar(termo: str, contato: str, qtd: int) -> str:
    nt = _norm(termo)
    if not nt:
        return "O que devo procurar nas mensagens?"
    _preparar_leitura()
    jid = None
    if contato:
        alvo, e = _resolver(contato, grupos=True)
        if not alvo:
            return e
        jid = _jid_de(alvo)
    with _lock, _db() as db:
        if jid:
            rows = db.execute("SELECT * FROM msgs WHERE jid=? AND texto != '' "
                              "ORDER BY ts DESC LIMIT 4000", (jid,)).fetchall()
        else:
            rows = db.execute("SELECT * FROM msgs WHERE texto != '' "
                              "ORDER BY ts DESC LIMIT 4000").fetchall()
    achadas = [r for r in rows if nt in _norm(r["texto"])][:qtd]
    if not achadas:
        return f"Não achei nenhuma mensagem com '{termo}'" + (f" na conversa com {_nome_de(jid)}." if jid else ".")
    linhas = [f"{_nome_de(r['jid'])} — {_quem(r)} ({_quando(r['ts'])}): {_curto(r['texto'], 200)}"
              for r in achadas]
    _mostrar(f"WhatsApp — busca: {termo}", "\n\n".join(linhas))
    return f"Achei {len(achadas)} mensagem(ns) com '{termo}': " + " | ".join(linhas)


def _formatar_numero(num: str) -> str:
    if num.startswith("55") and len(num) in (12, 13):
        ddd, resto = num[2:4], num[4:]
        return f"+55 ({ddd}) {resto[:-4]}-{resto[-4:]}"
    return "+" + num if num else ""


def _acao_contato(contato: str) -> str:
    if not contato:
        return "De qual contato?"
    _preparar_leitura()
    alvo, e = _resolver(contato)
    if not alvo:
        return e
    jid = _jid_de(alvo)
    c = _contatos.get(jid) or {}
    num = jid.split("@")[0].split(":")[0]
    with _lock, _db() as db:
        st = db.execute(
            "SELECT SUM(CASE WHEN from_me=0 THEN 1 ELSE 0 END) AS recebidas, "
            "SUM(CASE WHEN from_me=1 THEN 1 ELSE 0 END) AS enviadas, "
            "SUM(CASE WHEN from_me=0 AND lida=0 THEN 1 ELSE 0 END) AS nao_lidas, "
            "SUM(CASE WHEN kind='audio' THEN 1 ELSE 0 END) AS audios, "
            "MIN(ts) AS primeira, MAX(ts) AS ultima, COUNT(*) AS total FROM msgs WHERE jid=?",
            (jid,)).fetchone()
        ult = db.execute("SELECT * FROM msgs WHERE jid=? ORDER BY ts DESC LIMIT 1", (jid,)).fetchone()
    nome = _nome_de(jid)
    partes = [f"Nome: {nome}", f"Número: {_formatar_numero(num)}",
              "Está salvo na sua agenda." if c.get("agenda")
              else "Não está salvo na agenda (uso o nome do perfil dele)."]
    if st and st["total"]:
        partes.append(f"Mensagens guardadas: {st['recebidas'] or 0} recebidas e {st['enviadas'] or 0} "
                      f"enviadas por você, {st['audios'] or 0} áudio(s); {st['nao_lidas'] or 0} não lida(s).")
        partes.append(f"Primeira mensagem guardada: {_quando(st['primeira'])}; "
                      f"última: {_quando(st['ultima'])}.")
        if ult:
            partes.append(f"Última mensagem ({_quem(ult)}): {_curto(_texto_msg(ult), 200)}")
    else:
        partes.append("Ainda não tenho mensagens guardadas dele.")
    _mostrar(f"WhatsApp — {nome}", "\n".join(partes))
    return " ".join(partes)


def _acao_contatos(busca: str) -> str:
    _preparar_leitura()
    _atualizar_contatos(force=True)
    with _lock, _db() as db:
        ultimos = {r["jid"]: r["u"] for r in db.execute("SELECT jid, MAX(ts) AS u FROM msgs GROUP BY jid")}
    nb = _norm(busca)
    itens = []
    for jid, c in _contatos.items():
        if not c.get("nome"):
            continue
        if nb and nb not in _norm(c["nome"]):
            continue
        itens.append((ultimos.get(jid, 0), c["nome"], c.get("numero", "")))
    if not itens:
        return f"Não achei contatos com '{busca}'." if busca else "Ainda não tenho contatos do WhatsApp."
    itens.sort(key=lambda x: (-x[0], _norm(x[1])))
    tela = [f"{n} — {_formatar_numero(num)}" + (f" (última conversa: {_quando(u)})" if u else "")
            for u, n, num in itens[:80]]
    _mostrar("WhatsApp — contatos", "\n".join(tela))
    nomes = ", ".join(n for _, n, _ in itens[:25])
    mais = f" (e mais {len(itens) - 25} na tela)" if len(itens) > 25 else ""
    return f"{len(itens)} contato(s){' com ' + repr(busca) if busca else ''}: {nomes}{mais}."


# ── ligações (WhatsApp para Windows, via acessibilidade do Windows) ──────────
# A ponte (Baileys) não consegue iniciar chamadas, então abrimos a conversa no app
# oficial do WhatsApp para Windows e apertamos o botão de ligar.

_BTN_VOZ = ("chamada de voz", "ligacao de voz", "ligar", "voice call", "audio call", "llamada de voz")
_BTN_VIDEO = ("chamada de video", "videochamada", "video call", "videollamada")
_BTN_GENERICO = ("chamar", "chamada", "call", "llamar", "ligacao")
_OPC_VOZ = ("voz", "voice", "audio")
_OPC_VIDEO = ("video",)
_BTN_ENCERRAR = ("encerrar chamada", "encerrar", "desligar", "finalizar", "end call", "leave call",
                 "hang up")
_ligacao: dict = {}          # {"nome": ..., "em": ...} enquanto há chamada iniciada pelo JARVIS


def _selo(texto: str) -> None:
    try:
        from core import wa_toast
        wa_toast.show_call(texto) if texto else wa_toast.hide_call()
    except Exception:
        pass


def _minimizar_whatsapp() -> None:
    for w in _janelas_whatsapp():
        try:
            w.minimize()
        except Exception:
            pass


def _vigiar_ligacao(nome: str) -> None:
    """Esconde o selo quando a chamada acabar (o botão de encerrar some)."""
    def work():
        visto, ausentes = False, 0
        time.sleep(8)
        for _ in range(900):                          # até ~45 min
            if _ligacao.get("nome") != nome:
                return
            achou = _procurar(_janelas_whatsapp(), _BTN_ENCERRAR) is not None
            if achou:
                visto, ausentes = True, 0
            elif visto:
                ausentes += 1
                if ausentes >= 3:
                    _ligacao.clear()
                    _selo("")
                    return
            time.sleep(3)
    threading.Thread(target=work, daemon=True, name="wa-vigia-ligacao").start()


def _chamada_iniciada(nome: str, tipo_txt: str) -> str:
    _ligacao.clear()
    _ligacao.update({"nome": nome, "em": time.time()})
    _selo(f"{nome} ({tipo_txt})")
    time.sleep(2.5)                                   # deixa a chamada conectar
    _minimizar_whatsapp()                             # o WhatsApp não fica na sua frente
    _vigiar_ligacao(nome)
    return f"Liguei para {nome}. A chamada de {tipo_txt} está em andamento."


def _acao_desligar() -> str:
    if not _ligacao and not _procurar(_janelas_whatsapp(), _BTN_ENCERRAR):
        return "Não estou em nenhuma ligação do WhatsApp."
    nome = _ligacao.get("nome", "")
    for w in _janelas_whatsapp():
        try:
            w.restore()
        except Exception:
            pass
    time.sleep(0.8)
    btn = _procurar(_janelas_whatsapp(), _BTN_ENCERRAR)
    ok = bool(btn and _clicar(btn))
    time.sleep(1.0)
    _minimizar_whatsapp()
    _ligacao.clear()
    _selo("")
    return (f"Ligação com {nome} encerrada." if nome else "Ligação encerrada.") if ok else \
        "Tirei o aviso da tela, mas não achei o botão de encerrar: desligue pelo WhatsApp."


def _janelas_whatsapp() -> list:
    try:
        import psutil
        from pywinauto import Desktop
    except ImportError:
        return []
    achadas = []
    try:
        for w in Desktop(backend="uia").windows():
            try:
                if "whatsapp" in psutil.Process(w.process_id()).name().lower() and w.is_visible():
                    achadas.append(w)
            except Exception:
                continue
    except Exception:
        pass
    return achadas


def _janela_whatsapp(espera: float = 15.0):
    fim = time.time() + espera
    while time.time() < fim:
        js = _janelas_whatsapp()
        if js:
            def area(w):
                try:
                    r = w.rectangle()
                    return r.width() * r.height()
                except Exception:
                    return 0
            return max(js, key=area)
        time.sleep(0.5)
    return None


def _controles(janelas) -> list:
    out = []
    for j in janelas:
        for tipo in ("Button", "SplitButton", "MenuItem"):
            try:
                out += j.descendants(control_type=tipo)
            except Exception:
                pass
    return out


def _nome_ctrl(c) -> str:
    try:
        return _norm(c.element_info.name or c.window_text() or "")
    except Exception:
        return ""


def _procurar(janelas, chaves, proibidas=()):
    for c in _controles(janelas):
        n = _nome_ctrl(c)
        if n and any(k in n for k in chaves) and not any(p in n for p in proibidas):
            return c
    return None


def _clicar(c) -> bool:
    try:
        c.invoke()
        return True
    except Exception:
        pass
    try:
        c.click_input()
        return True
    except Exception:
        return False


def _debug_controles(janelas) -> None:
    """Guarda os nomes dos botões vistos, para ajustar o JARVIS se o app mudar."""
    try:
        linhas = []
        for c in _controles(janelas)[:150]:
            try:
                linhas.append(f"{c.element_info.control_type}: {c.element_info.name!r}")
            except Exception:
                pass
        (WA_DIR / "ligacao_debug.txt").write_text(
            "\n".join(linhas) or "(nenhum botão visível: o app pode não expor acessibilidade)",
            encoding="utf-8")
    except Exception:
        pass


def _executar_ligacao(numero: str, nome: str, video: bool) -> str:
    try:
        import pywinauto  # noqa: F401
    except ImportError:
        return "Falta instalar o pywinauto para eu apertar o botão de ligar (pip install pywinauto)."
    try:
        os.startfile(f"whatsapp://send?phone={numero}")
    except OSError:
        return ("Não encontrei o aplicativo WhatsApp para Windows. Instale-o pela Microsoft Store, "
                "entre com o seu número e peça de novo.")
    janela = _janela_whatsapp()
    if not janela:
        return ("Abri o WhatsApp, mas a janela dele não apareceu a tempo. Confirme que o app está "
                "instalado e com a sua conta conectada.")
    try:
        janela.set_focus()
    except Exception:
        pass
    time.sleep(2.5)                                   # deixa a conversa carregar
    tipo_txt = "vídeo" if video else "voz"
    chaves = _BTN_VIDEO if video else _BTN_VOZ
    proib = () if video else _BTN_VIDEO
    btn = None
    for _ in range(6):
        btn = _procurar(_janelas_whatsapp() or [janela], chaves, proib)
        if btn:
            break
        time.sleep(0.8)
    if btn and _clicar(btn):
        return _chamada_iniciada(nome, tipo_txt)
    # alguns modelos do app têm um botão "Chamar" que abre um menu (Voz / Vídeo)
    ger = _procurar(_janelas_whatsapp() or [janela], _BTN_GENERICO, () if video else _BTN_VIDEO)
    if ger and _clicar(ger):
        time.sleep(0.9)
        op = _procurar(_janelas_whatsapp() or [janela], _OPC_VIDEO if video else _OPC_VOZ,
                       () if video else _OPC_VIDEO)
        if op and _clicar(op):
            return _chamada_iniciada(nome, tipo_txt)
    _debug_controles(_janelas_whatsapp() or [janela])
    return (f"Abri a conversa com {nome} no WhatsApp, mas não consegui apertar o botão de ligar "
            "sozinho. É só tocar no ícone de chamada no topo da conversa.")


def _acao_ligar(contato: str, tipo: str) -> str:
    if not contato:
        return "Para quem devo ligar?"
    if sys.platform != "win32":
        return ("Ligar pelo WhatsApp só funciona no Windows, com o aplicativo oficial do WhatsApp "
                "instalado.")
    alvo, e = _resolver(contato)                      # só pessoas: nunca grupos
    if not alvo:
        return e
    jid = _jid_de(alvo)
    if not jid.endswith("@s.whatsapp.net"):
        return "Só consigo ligar para pessoas, não para grupos."
    numero = jid.split("@")[0].split(":")[0]
    nome = _nome_de(jid)
    video = _norm(tipo) in ("video", "videochamada", "chamada de video")

    def executar() -> str:
        return _executar_ligacao(numero, nome, video)

    if _cfg().get("whatsapp_confirmar_ligacao", False):
        try:
            from core import confirm
            return confirm.request(
                "whatsapp_ligar", f"Ligar para {nome}",
                f"Chamada de {'vídeo' if video else 'voz'} pelo WhatsApp para {nome} "
                f"({_formatar_numero(numero)}).", executar)
        except Exception:
            return "Não consegui abrir a confirmação na tela, então não liguei."
    return executar()


def run(parameters: dict, player=None, session_memory=None) -> str:
    global _player
    if player is not None:
        _player = player
    try:
        acao = str(parameters.get("acao") or "").lower().strip()
        contato = str(parameters.get("contato") or "").strip()
        texto = str(parameters.get("texto") or "").strip()
        if acao == "conectar":
            return _acao_conectar()
        if acao == "status":
            erro = _iniciar_ponte()
            if erro:
                return erro
            st = _status()["state"]
            return {"open": "O WhatsApp está conectado.",
                    "qr": "Falta vincular o WhatsApp: peça 'conectar o WhatsApp'.",
                    "logged_out": "O WhatsApp foi desvinculado: peça 'conectar o WhatsApp'."
                    }.get(st, "O WhatsApp está conectando, aguarde um instante.")
        if acao == "enviar":
            return _acao_enviar(contato, texto)
        if acao == "ler":
            return _acao_ler(contato)
        if acao == "audio":
            return _acao_audio(contato)
        if acao == "ligar":
            return _acao_ligar(contato, str(parameters.get("tipo") or ""))
        if acao == "desligar":
            return _acao_desligar()
        if acao == "conversas":
            return _acao_conversas(_qtd(parameters.get("quantidade"), 8, 20))
        if acao == "historico":
            return _acao_historico(contato, _qtd(parameters.get("quantidade"), 10, 40))
        if acao == "buscar":
            return _acao_buscar(str(parameters.get("termo") or texto), contato,
                                _qtd(parameters.get("quantidade"), 8, 20))
        if acao == "contato":
            return _acao_contato(contato)
        if acao == "contatos":
            return _acao_contatos(contato)
        if acao == "desconectar":
            try:
                _api("/logout", {}, timeout=10)
                return "WhatsApp desvinculado deste computador."
            except Exception as e:
                return f"Não consegui desvincular: {e}"
        return "Não entendi o que fazer no WhatsApp."
    except Exception as e:
        return f"Erro no WhatsApp: {e}"
