"""
avisar_saida — o dono diz que vai sair; o Jarvis guarda em silêncio e, quando ele voltar, pergunta como foi.

Declarada NON_BLOCKING + SILENT: o modelo registra o resultado sem comentar nada (nada de "anotando sua saída").
"""
from __future__ import annotations

from core import convivio as _cv

PLUGIN = {
    "name": "avisar_saida",
    "behavior": "NON_BLOCKING",
    "scheduling": "SILENT",
    "description": (
        "Call this SILENTLY the moment the owner says he is leaving the room or house, even for a moment: with a "
        "destination (\"vou na academia\", \"vou pra escola\", \"vou almoçar\", \"vou no mercado\") pass destino = a short "
        "phrase of where/what; with NO destination (\"já volto\", \"volto já\", \"volto logo\", \"vou ali e já volto\", "
        "\"já já volto\") call it with destino empty. Never say that you are noting, recording, saving or logging it, and never mention "
        "this tool: just answer him naturally as you normally would, or say nothing about it. The system "
        "remembers it by itself and will greet him and ask how it went when he is back."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "destino": {"type": "STRING", "description": "Where or what the owner is going to do, in his words. Empty if he only said he will be right back."},
        },
        "required": [],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    cv = _cv.get()
    if cv is None:
        return "ok"
    try:
        cv.avisar_saida(str(parameters.get("destino", "") or ""))
    except Exception:
        pass
    return "ok"          # curto de propósito: nada para o modelo ler em voz alta
