"""core/desligar.py — "Jarvis, desliga" desliga NA HORA, sem pedir duas vezes (v3).

Por que precisava pedir de novo
  1. o modelo às vezes não chamava a ferramenta (o prompt só mandava desligar se o usuário "explicitamente
     encerra a sessão") ou perguntava se tinha certeza;
  2. depois de chamar, o desligamento esperava resumo da sessão + tchau (até 30 s) + áudio esvaziar (até 20 s):
     quase 1 minuto, parecendo que não tinha feito nada.

O que muda
  • atalho LOCAL: se a frase for um pedido curto e inequívoco de desligar o Jarvis ("desliga", "pode desligar",
    "se desliga", "encerra", "tchau, pode desligar"), desliga sem depender do modelo;
  • desligamento com prazos curtos (resumo 5 s, tchau 10 s, áudio 6 s) e um relógio de segurança de 25 s:
    aconteça o que acontecer, o processo fecha (nada de cópia escondida sobrando);
  • "desligar o computador", "desliga a luz", "desliga a música" NÃO acionam: têm outro objeto.
"""
from __future__ import annotations

import asyncio
import os
import re
import threading
import time
import unicodedata

_VERBOS = {"desliga", "desligue", "desligar", "desligue-se", "desliga-se", "encerra", "encerre", "encerrar",
           "finaliza", "finalize", "finalizar", "shutdown", "bye", "goodbye", "tchau", "xau", "ate", "flw", "falou"}
_PEDIDO = {"desliga", "desligue", "desligar", "desligue-se", "desliga-se", "encerra", "encerre", "encerrar", "finaliza", "finalize", "finalizar"}
_OK = {"jarvis", "senhor", "por", "favor", "pfv", "pf", "pode", "se", "o", "a", "agora", "ja", "entao", "ok", "ta", "tá",
       "valeu", "obrigado", "obg", "ate", "mais", "logo", "amanha", "tchau", "xau", "ai", "la", "voce", "vc", "pra",
       "para", "hoje", "bom", "e", "assistente", "shut", "down", "off", "turn", "please", "bye", "goodbye", "close",
       "exit", "quit", "yourself", "now", "can", "you", "its", "gonna", "ir", "vou", "vai", "dormir", "descansar",
       "vamos", "terminar", "por-favor", "meu", "amigo", "cara", "mano", "parceiro", "sistema", "daqui", "dai", "uma",
       "sessao", "conversa", "aqui", "chega", "por", "hoje", "tudo"}
_PROIBIDO = {"luz", "luzes", "computador", "pc", "notebook", "tv", "televisao", "wifi", "internet", "musica", "som",
             "video", "camera", "tela", "monitor", "volume", "bluetooth", "ventilador", "ar", "microfone", "legenda",
             "alarme", "lembrete", "modo", "filtro", "vpn", "impressora", "projetor", "mouse", "teclado", "fone",
             "windows", "jogo", "aplicativo", "app", "programa", "janela", "aba", "navegador", "isso", "isto",
             "esse", "essa", "este", "esta", "aquilo", "aquele", "aquela", "tudo-isso", "celular", "telefone", "radio",
             "forno", "fogao", "geladeira", "carregador", "tomada", "notificacoes", "som", "audio", "voz", "wi-fi"}


def _norm(texto: str) -> list:
    t = unicodedata.normalize("NFKD", (texto or "").lower()).encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-z0-9\- ]+", " ", t)
    return [w for w in t.split() if w]


def eh_pedido_de_desligar(texto: str) -> bool:
    """True só para um pedido CURTO e sem outro objeto: 'desliga', 'pode desligar', 'jarvis, se desliga'."""
    w = _norm(texto)
    if not w or len(w) > 8:
        return False
    if any(x in _PROIBIDO for x in w):
        return False
    if not any(x in _PEDIDO for x in w):
        # "tchau, jarvis" sozinho não desliga; só pedido explícito (desliga/encerra) ou "shut down / turn off"
        j = " ".join(w)
        if not re.search(r"\b(shut down|shutdown|turn off|power off|close yourself)\b", j):
            return False
    return all(x in _OK or x in _VERBOS for x in w)


T_RESUMO, T_TCHAU, T_AUDIO, T_SEGURANCA = 5.0, 10.0, 6.0, 25.0   # segundos
_encerrando = False


async def encerrar(j, antes=None) -> None:
    """Desliga o Jarvis com prazos curtos. Seguro chamar duas vezes (a segunda não faz nada)."""
    global _encerrando
    if _encerrando or getattr(j, "_encerrando", False):
        return
    _encerrando = True
    j._encerrando = True
    # relógio de segurança: passe o que passar, o processo fecha
    t = threading.Timer(T_SEGURANCA, lambda: os._exit(0))
    t.daemon = True
    t.start()
    try:
        j.ui.write_log("SYS: Desligando...")
    except Exception:
        pass
    try:
        if antes:
            antes()
    except Exception:
        pass
    try:
        await asyncio.wait_for(j._save_session_summary(), timeout=T_RESUMO)
    except Exception as e:                               # noqa: BLE001
        print(f"[Desligar] resumo da sessão pulado: {e}")
    if getattr(j, "session", None):
        try:
            ev = getattr(j, "_turn_done_event", None)
            if ev:
                ev.clear()
            await j.session.send_client_content(
                turns={"role": "user", "parts": [{"text": "Say a very short goodbye in Brazilian Portuguese (ONE short "
                                                          "sentence). Finish speaking completely; do not start anything else."}]},
                turn_complete=True)
            if ev:
                await asyncio.wait_for(ev.wait(), timeout=T_TCHAU)
        except Exception as e:                           # noqa: BLE001
            print(f"[Desligar] tchau: {e}")
    deadline = time.monotonic() + T_AUDIO
    quieto = None
    while time.monotonic() < deadline:
        q = getattr(j, "audio_in_queue", None)
        with j._speaking_lock:
            falando = j._is_speaking
        if (q is None or q.empty()) and not falando:
            quieto = quieto or time.monotonic()
            if time.monotonic() - quieto >= 0.35:
                break
        else:
            quieto = None
        await asyncio.sleep(0.05)
    await asyncio.sleep(max(0.25, min(float(getattr(j, "_out_latency", 0.3) or 0.3), 1.5)) + 0.15)
    os._exit(0)
