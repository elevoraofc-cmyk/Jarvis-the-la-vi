"""Busca no histórico completo de conversas (local + nuvem) e mostra o status da memória."""
from core import memoria_infinita as _m

PLUGIN = {
    "name": "buscar_conversas_antigas",
    "description": (
        "Search the user's FULL conversation history with JARVIS (everything ever said, "
        "including months ago and WhatsApp messages). Call this BEFORE saying you do not "
        "remember something: when the user asks 'do you remember...', 'what did I tell you "
        "about...', 'o que eu falei sobre...', 'lembra de...'. Use acao='status' when the "
        "user asks about the memory itself (how big it is, if the cloud backup is working) "
        "and acao='sincronizar' to force the cloud backup now."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "acao": {"type": "STRING", "description": "buscar (padrão) | status | sincronizar"},
            "consulta": {"type": "STRING", "description": "Palavras-chave do que procurar"},
        },
        "required": [],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        acao = str(parameters.get("acao") or "buscar").lower().strip()
        if acao == "status":
            return _m.status()
        if acao == "sincronizar":
            return _m.sincronizar_agora()
        achado = _m.buscar(str(parameters.get("consulta") or ""), limite=8)
        return achado or "Não encontrei nada sobre isso nas conversas guardadas."
    except Exception as e:
        return f"Não consegui consultar a memória: {e}"
