"""
tela — o Jarvis enxerga a tela do usuário na hora em que ele pede (leitura em alta resolução, anúncios do YouTube).
"""
from __future__ import annotations

from core import tela as _t

try:
    _t.iniciar_auto_se_ligado()        # se o modo automático de anúncios ficou ligado, retoma ao abrir o Jarvis
except Exception:
    pass

PLUGIN = {
    "name": "tela",
    "description": (
        "You CAN ALWAYS see the user's screen through this tool: never say you cannot. It captures the screen at high "
        "resolution at the moment of the call. Use it IMMEDIATELY, without asking permission, when the user says things "
        "like: 'lê o que está na tela', 'o que está escrito aqui', 'o que é isso', 'me explica isso', 'o que tem na tela', "
        "'resume esse texto', 'qual o erro que apareceu', 'o que eu estou vendo' -> action=ler (pergunta = his question if "
        "he asked something specific; regiao=janela to read only the active window, which makes small text much clearer; "
        "esquerda/direita/topo/base for part of the screen). "
        "'pula o anúncio', 'pular anúncio', 'skip the ad' -> action=pular_anuncio (it finds and clicks the Skip button, "
        "waiting up to 12 s for it to appear). 'pula os anúncios sempre / sozinho / modo sem anúncio' -> action=auto_anuncio "
        "valor=ligar; 'para de pular anúncios' -> valor=desligar. action=contexto tells which app/window is in front. "
        "If it refuses because a window looks like a bank/password page, tell the user and only retry with forcar=sim if he "
        "says 'pode ler mesmo assim'. For the WEBCAM keep using screen_process; for clicking other things on screen use "
        "computer_control."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "ler | pular_anuncio | auto_anuncio | contexto"},
            "pergunta": {"type": "STRING", "description": "Specific question about the screen (ler). Empty = transcribe everything."},
            "regiao": {"type": "STRING", "description": "tudo (default) | janela | esquerda | direita | topo | base"},
            "valor": {"type": "STRING", "description": "For auto_anuncio: ligar | desligar | status"},
            "forcar": {"type": "STRING", "description": "sim = read even if the window looks sensitive (only if the user insisted)."},
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    a = str(parameters.get("action", "ler")).lower().strip()
    try:
        if a in ("ler", "perguntar", "descrever", "read"):
            return _t.ler(str(parameters.get("regiao", "tudo") or "tudo").lower(), str(parameters.get("pergunta", "") or ""),
                          str(parameters.get("forcar", "") or "").lower() in ("sim", "true", "1"))
        if a in ("pular_anuncio", "pular"):
            return _t.pular_anuncio()
        if a == "auto_anuncio":
            return _t.auto_anuncio(str(parameters.get("valor", "status") or "status"))
        if a == "contexto":
            return _t.contexto()
        return f"Ação '{a}' desconhecida."
    except Exception as e:                      # noqa: BLE001
        return f"tela falhou: {e}"
