"""
convivio — o Jarvis percebe quem entra e sai do quarto e conhece as pessoas da casa (câmera, 100% local).
Não altera voz nem respostas.
"""
from __future__ import annotations

from core import convivio as _cv

PLUGIN = {
    "name": "convivio",
    "description": (
        "People the owner introduces and the room presence, using the webcam, all local. Use it when: (1) he "
        "INTRODUCES a person who is physically there (\"essa é minha mãe, a Lu\", \"esse é meu irmão Pedro\") -> "
        "action=apresentar, nome=, relacao= (mãe, pai, irmão, amigo...); tell the person to look at the camera for a "
        "few seconds; only for a person who is present and aware. After it succeeds follow the instruction in the "
        "result. (2) \"me conheça\" / \"cadastre meu rosto\" for the owner himself -> cadastrar_dono (he must be "
        "alone in front of the camera). (3) \"esquece a Lu\" -> esquecer, nome=; \"esquece todo mundo\" -> "
        "esquecer_tudo. Faces are kept FOREVER, so forgetting needs confirmation: the first call only asks; ask the "
        "owner \"quer mesmo?\" and, only if he says yes, call again with confirmar=sim. (4) \"quem você conhece?\" -> listar; status or diagnostico (what the room-watcher is doing "
        "and why it did or did not speak); cancelar_aviso; configurar chave=silencio|saudar_volta_sem_aviso|"
        "saudar_primeira_vez_do_dia|uma_vez_por_dia|virada_do_dia|dono_cedo|identificar_quem_fala|nota_silenciosa|religar_camera|ativo, valor=. Leaving the room is handled by the separate tool avisar_saida. "
        "Never use this for strangers: unknown faces are ignored and never stored."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "apresentar | cadastrar_dono | esquecer | esquecer_tudo | "
                       "listar | cancelar_aviso | status | diagnostico | configurar"},
            "nome": {"type": "STRING", "description": "Person's name (apresentar, esquecer)."},
            "relacao": {"type": "STRING", "description": "Relationship to the owner: mãe, pai, irmão, amigo..."},
            "destino": {"type": "STRING", "description": "(compat) where the owner is going."},
            "confirmar": {"type": "STRING", "description": "sim only after the owner confirmed (esquecer, esquecer_tudo)."},
            "chave": {"type": "STRING", "description": "Setting name for configurar."},
            "valor": {"type": "STRING", "description": "Setting value for configurar."},
        },
        "required": ["action"],
    },
}


def _camera_ligada() -> str | None:
    """Garante a câmera ligada; devolve mensagem de erro ou None."""
    try:
        from actions.screen_processor import start_background_camera, background_camera_is_running
        if not background_camera_is_running():
            ok, msg = start_background_camera()
            if not ok:
                return "Não consegui ligar a câmera: " + str(msg)
    except Exception as e:                      # noqa: BLE001
        return f"Câmera indisponível: {e}"
    return None


def run(parameters: dict, player=None, session_memory=None) -> str:
    cv = _cv.get()
    if cv is None:
        return "O módulo de convívio não está ativo (reinicie o Jarvis depois de aplicar a atualização)."
    a = str(parameters.get("action", "status")).lower().strip()
    nome = str(parameters.get("nome", "") or "")
    try:
        if a == "avisar_saida":                  # compatibilidade: o caminho normal é a ferramenta avisar_saida
            cv.avisar_saida(str(parameters.get("destino", "") or ""))
            return "ok"
        if a == "diagnostico":
            return cv.diagnostico()
        if a in ("apresentar", "cadastrar_dono"):
            erro = _camera_ligada()
            if erro:
                return erro
            if a == "cadastrar_dono":
                return cv.cadastrar_dono()
            return cv.apresentar(nome, str(parameters.get("relacao", "") or ""))
        sim = str(parameters.get("confirmar", "") or "").lower().strip() in ("sim", "yes", "true", "confirmo", "s")
        if a == "esquecer":
            return cv.esquecer(nome, confirmar=sim)
        if a == "esquecer_tudo":
            return cv.esquecer_tudo(confirmar=sim)
        if a == "listar":
            return cv.listar()
        if a == "cancelar_aviso":
            return cv.cancelar_aviso()
        if a == "configurar":
            return cv.configurar(str(parameters.get("chave", "")), str(parameters.get("valor", "")))
        return cv.status()
    except Exception as e:                      # noqa: BLE001
        return f"convivio falhou: {e}"
