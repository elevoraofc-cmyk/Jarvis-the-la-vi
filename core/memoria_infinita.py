"""
Memória infinita do JARVIS.

Como funciona
-------------
1. TUDO que você e o JARVIS falam é gravado na hora em um banco SQLite local
   (memory/jarvis_memory.db). Fechar o programa não apaga nada.
2. Em segundo plano, uma thread envia o que ainda não foi para a nuvem
   (Supabase, plano grátis). A nuvem guarda o histórico completo.
3. Para o computador não ficar pesado, conversas com mais de DIAS_LOCAL dias
   que já estão na nuvem são removidas do banco local. Elas continuam
   pesquisáveis: se a busca local não achar, o JARVIS consulta a nuvem.
4. Sem nuvem configurada, nada quebra: tudo fica só no SQLite local e o
   histórico antigo NÃO é apagado (só é apagado se já estiver seguro na nuvem).

Configuração (config/api_keys.json) — veja LEIA-ME-MEMORIA-E-WHATSAPP.md:
    "supabase_url": "https://xxxx.supabase.co",
    "supabase_key": "chave service_role ou anon"
    "memoria_dias_local": 30        (opcional)
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

try:
    import requests
except ImportError:  # requests já está no requirements.txt
    requests = None

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent

DB_PATH = BASE_DIR / "memory" / "jarvis_memory.db"
CFG_PATH = BASE_DIR / "config" / "api_keys.json"

DIAS_LOCAL_PADRAO = 30
LOTE = 200                 # linhas por envio à nuvem
INTERVALO_SYNC = 45        # segundos entre tentativas de envio
TIMEOUT = 15

_lock = threading.RLock()
_sync_thread: threading.Thread | None = None
_stop = threading.Event()
_ultimo_erro = ""


# ── Configuração ─────────────────────────────────────────────────────────────

def _cfg() -> dict:
    try:
        return json.loads(CFG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _nuvem() -> tuple[str, str] | None:
    c = _cfg()
    url = str(c.get("supabase_url") or "").strip().rstrip("/")
    key = str(c.get("supabase_key") or "").strip()
    if url and key and requests is not None:
        return url, key
    return None


def _dias_local() -> int:
    try:
        return max(1, int(_cfg().get("memoria_dias_local", DIAS_LOCAL_PADRAO)))
    except Exception:
        return DIAS_LOCAL_PADRAO


# ── Banco local ──────────────────────────────────────────────────────────────

def _conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=20)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def init() -> None:
    """Cria as tabelas. Seguro chamar várias vezes."""
    with _lock, _conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS turnos (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                uid     TEXT UNIQUE,              -- id global (vai para a nuvem)
                ts      TEXT NOT NULL,            -- ISO local
                quem    TEXT NOT NULL,            -- usuario | jarvis | whatsapp | sistema
                texto   TEXT NOT NULL,
                sessao  TEXT,
                enviado INTEGER NOT NULL DEFAULT 0
            )""")
        c.execute("CREATE INDEX IF NOT EXISTS ix_turnos_ts ON turnos(ts)")
        c.execute("CREATE INDEX IF NOT EXISTS ix_turnos_env ON turnos(enviado)")
        try:
            c.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS turnos_fts
                         USING fts5(texto, content='turnos', content_rowid='id',
                                    tokenize='unicode61 remove_diacritics 2')""")
            c.executescript("""
                CREATE TRIGGER IF NOT EXISTS turnos_ai AFTER INSERT ON turnos BEGIN
                  INSERT INTO turnos_fts(rowid, texto) VALUES (new.id, new.texto);
                END;
                CREATE TRIGGER IF NOT EXISTS turnos_ad AFTER DELETE ON turnos BEGIN
                  INSERT INTO turnos_fts(turnos_fts, rowid, texto)
                  VALUES('delete', old.id, old.texto);
                END;
            """)
        except sqlite3.OperationalError:
            pass  # SQLite sem FTS5: a busca cai para LIKE
        c.execute("""
            CREATE TABLE IF NOT EXISTS kv (
                chave TEXT PRIMARY KEY, valor TEXT, atualizado TEXT)""")


_SESSAO = datetime.now().strftime("%Y%m%d-%H%M%S")


def registrar(quem: str, texto: str) -> None:
    """Grava uma fala. Nunca levanta exceção (não pode atrapalhar a conversa)."""
    texto = (texto or "").strip()
    if not texto:
        return
    try:
        agora = datetime.now()
        uid = f"{_SESSAO}-{agora.strftime('%H%M%S%f')}-{abs(hash(texto)) % 99999}"
        with _lock, _conn() as c:
            c.execute(
                "INSERT OR IGNORE INTO turnos(uid, ts, quem, texto, sessao) "
                "VALUES (?,?,?,?,?)",
                (uid, agora.isoformat(timespec="seconds"), quem, texto[:4000], _SESSAO),
            )
    except Exception as e:
        print(f"[MemoriaInfinita] ⚠️ não consegui gravar: {e}")


# ── Busca ────────────────────────────────────────────────────────────────────

def _palavras(q: str) -> list[str]:
    return [w for w in re.split(r"[^\w]+", (q or "").lower()) if len(w) > 2]


def _buscar_local(consulta: str, limite: int) -> list[dict]:
    ws = _palavras(consulta)
    if not ws:
        return []
    with _lock, _conn() as c:
        try:
            expr = " OR ".join(f'"{w}"' for w in ws)
            rows = c.execute(
                "SELECT t.ts, t.quem, t.texto FROM turnos_fts f "
                "JOIN turnos t ON t.id=f.rowid WHERE turnos_fts MATCH ? "
                "ORDER BY t.ts DESC LIMIT ?", (expr, limite)).fetchall()
        except sqlite3.OperationalError:
            cond = " OR ".join("texto LIKE ?" for _ in ws)
            rows = c.execute(
                f"SELECT ts, quem, texto FROM turnos WHERE {cond} "
                "ORDER BY ts DESC LIMIT ?",
                [f"%{w}%" for w in ws] + [limite]).fetchall()
    return [dict(r) for r in rows]


def _buscar_nuvem(consulta: str, limite: int) -> list[dict]:
    n = _nuvem()
    ws = _palavras(consulta)
    if not n or not ws:
        return []
    url, key = n
    try:
        # AND entre as palavras; ilike não diferencia maiúsculas
        params = [("select", "ts,quem,texto"), ("order", "ts.desc"),
                  ("limit", str(limite))]
        for w in ws[:4]:
            params.append(("texto", f"ilike.*{w}*"))
        r = requests.get(f"{url}/rest/v1/jarvis_turnos", params=params,
                         headers=_headers(key), timeout=TIMEOUT)
        if r.status_code == 200:
            return r.json()
    except Exception as e:
        print(f"[MemoriaInfinita] ⚠️ busca na nuvem falhou: {e}")
    return []


def buscar(consulta: str, limite: int = 8) -> str:
    """Pesquisa no histórico completo (local primeiro, depois nuvem)."""
    achados = _buscar_local(consulta, limite)
    origem = "local"
    if len(achados) < max(2, limite // 3):
        extra = _buscar_nuvem(consulta, limite)
        vistos = {(a["ts"], a["texto"]) for a in achados}
        for e in extra:
            if (e["ts"], e["texto"]) not in vistos:
                achados.append(e)
        if extra:
            origem = "local+nuvem"
    if not achados:
        return ""
    achados.sort(key=lambda a: a["ts"], reverse=True)
    linhas = [f"[{a['ts'][:16].replace('T', ' ')}] {a['quem']}: {a['texto'][:300]}"
              for a in achados[:limite]]
    return f"Conversas antigas que combinam com '{consulta}' ({origem}):\n" + "\n".join(linhas)


def contexto_recente(max_chars: int = 900) -> str:
    """Últimas falas de conversas anteriores — vai no prompt ao abrir o JARVIS,
    para ele saber onde vocês pararam."""
    try:
        with _lock, _conn() as c:
            rows = c.execute(
                "SELECT ts, quem, texto FROM turnos WHERE sessao != ? "
                "AND quem IN ('usuario','jarvis') ORDER BY id DESC LIMIT 14",
                (_SESSAO,)).fetchall()
    except Exception:
        return ""
    if not rows:
        return ""
    linhas, usado = [], 0
    for r in reversed(rows):
        quem = "Usuário" if r["quem"] == "usuario" else "Você"
        ln = f"{r['ts'][5:16].replace('T', ' ')} {quem}: {r['texto'][:160]}"
        if usado + len(ln) > max_chars:
            break
        linhas.append(ln)
        usado += len(ln) + 1
    return ("[ÚLTIMAS FALAS DA CONVERSA ANTERIOR — só contexto, não recite]\n"
            + "\n".join(linhas) + "\n"
            "[Para qualquer coisa mais antiga, use a ferramenta buscar_conversas_antigas "
            "antes de dizer que não lembra]\n")


# ── Nuvem ────────────────────────────────────────────────────────────────────

def _headers(key: str) -> dict:
    h = {"apikey": key, "Content-Type": "application/json",
         "Prefer": "resolution=ignore-duplicates,return=minimal"}
    if not key.startswith("sb_"):          # chaves novas (sb_secret_...) não são JWT
        h["Authorization"] = f"Bearer {key}"
    return h


def _enviar_lote() -> int:
    """Envia um lote de turnos pendentes. Devolve quantos foram enviados."""
    global _ultimo_erro
    n = _nuvem()
    if not n:
        return 0
    url, key = n
    with _lock, _conn() as c:
        rows = c.execute(
            "SELECT id, uid, ts, quem, texto, sessao FROM turnos "
            "WHERE enviado=0 ORDER BY id LIMIT ?", (LOTE,)).fetchall()
    if not rows:
        return 0
    payload = [{"uid": r["uid"], "ts": r["ts"], "quem": r["quem"],
                "texto": r["texto"], "sessao": r["sessao"]} for r in rows]
    try:
        r = requests.post(f"{url}/rest/v1/jarvis_turnos?on_conflict=uid",
                          headers=_headers(key), data=json.dumps(payload),
                          timeout=TIMEOUT)
    except Exception as e:
        _ultimo_erro = str(e)
        return 0
    if r.status_code not in (200, 201, 204):
        _ultimo_erro = f"HTTP {r.status_code}: {r.text[:200]}"
        return 0
    _ultimo_erro = ""
    ids = [x["id"] for x in rows]
    with _lock, _conn() as c:
        c.execute(f"UPDATE turnos SET enviado=1 WHERE id IN ({','.join('?' * len(ids))})", ids)
    return len(ids)


def _limpar_antigos() -> int:
    """Apaga do PC o que é velho E já está na nuvem."""
    if not _nuvem():
        return 0
    corte = (datetime.now() - timedelta(days=_dias_local())).isoformat(timespec="seconds")
    with _lock, _conn() as c:
        cur = c.execute("DELETE FROM turnos WHERE enviado=1 AND ts < ?", (corte,))
        apagados = cur.rowcount
    if apagados > 500:
        try:
            with _lock, _conn() as c:
                c.execute("INSERT INTO turnos_fts(turnos_fts) VALUES('optimize')")
            with _lock:
                x = sqlite3.connect(DB_PATH)
                x.execute("VACUUM")
                x.close()
        except Exception:
            pass
    return apagados


def sincronizar_agora() -> str:
    """Envia tudo que falta e limpa o antigo. Devolve um texto de status."""
    if not _nuvem():
        return "Nuvem não configurada: a memória está só no computador."
    total = 0
    for _ in range(50):
        n = _enviar_lote()
        total += n
        if n < LOTE:
            break
    apagados = _limpar_antigos()
    if _ultimo_erro:
        return f"Falha ao falar com a nuvem: {_ultimo_erro}"
    return f"Nuvem em dia. Enviei {total} falas e liberei {apagados} antigas do computador."


def _loop() -> None:
    while not _stop.wait(INTERVALO_SYNC):
        try:
            sincronizar_agora()
        except Exception as e:
            print(f"[MemoriaInfinita] ⚠️ sync: {e}")


def iniciar() -> None:
    """Chame uma vez ao abrir o JARVIS."""
    global _sync_thread
    init()
    restaurar_fatos_se_preciso()
    if _sync_thread and _sync_thread.is_alive():
        return
    _stop.clear()
    _sync_thread = threading.Thread(target=_loop, daemon=True, name="memoria-sync")
    _sync_thread.start()


def parar() -> None:
    _stop.set()
    try:
        sincronizar_agora()
    except Exception:
        pass


# ── Fatos (long_term.json) também vão para a nuvem ───────────────────────────

FATOS_PATH = BASE_DIR / "memory" / "long_term.json"


def salvar_fatos_na_nuvem() -> None:
    n = _nuvem()
    if not n or not FATOS_PATH.exists():
        return
    url, key = n
    try:
        h = _headers(key)
        h["Prefer"] = "resolution=merge-duplicates,return=minimal"
        body = [{"chave": "fatos", "valor": FATOS_PATH.read_text(encoding="utf-8"),
                 "atualizado": datetime.now().isoformat(timespec="seconds")}]
        requests.post(f"{url}/rest/v1/jarvis_kv?on_conflict=chave", headers=h,
                      data=json.dumps(body), timeout=TIMEOUT)
    except Exception:
        pass


def restaurar_fatos_se_preciso() -> None:
    """Se o long_term.json sumiu (PC novo, reinstalação), puxa da nuvem."""
    n = _nuvem()
    if not n or FATOS_PATH.exists():
        return
    url, key = n
    try:
        r = requests.get(f"{url}/rest/v1/jarvis_kv",
                         params={"chave": "eq.fatos", "select": "valor"},
                         headers=_headers(key), timeout=TIMEOUT)
        if r.status_code == 200 and r.json():
            FATOS_PATH.parent.mkdir(parents=True, exist_ok=True)
            FATOS_PATH.write_text(r.json()[0]["valor"], encoding="utf-8")
            print("[MemoriaInfinita] ☁️ fatos restaurados da nuvem")
    except Exception:
        pass


def status() -> str:
    with _lock, _conn() as c:
        total = c.execute("SELECT COUNT(*) FROM turnos").fetchone()[0]
        pend = c.execute("SELECT COUNT(*) FROM turnos WHERE enviado=0").fetchone()[0]
    mb = DB_PATH.stat().st_size / 1e6 if DB_PATH.exists() else 0
    nuvem = "configurada" if _nuvem() else "NÃO configurada"
    s = (f"Memória local: {total} falas ({mb:.1f} MB), {pend} aguardando envio. "
         f"Nuvem {nuvem}.")
    if _ultimo_erro:
        s += f" Último erro: {_ultimo_erro}"
    return s
