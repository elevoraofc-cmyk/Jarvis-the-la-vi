"""
jarvis_mind — a mente do Jarvis: rotina aprendida, permissões, diário e projetos próprios.

Uma única ferramenta com várias ações (menos ferramentas = resposta mais rápida do Gemini Live).
"""
from __future__ import annotations

import threading

from core import autonomy, forge
from core import mind as mind_core
from memory import habit_engine as habits

PLUGIN = {
    "name": "jarvis_mind",
    "description": (
        "The owner's routine, permissions and the assistant's own projects. Use it when he asks what you learned "
        "about his routine / habits / when he arrives and leaves; when he ANSWERS a habit suggestion (action "
        "responder_habito: resposta = sim | sempre | salvar | nao | nunca); when he says 'pode fazer sempre' / "
        "'não precisa mais perguntar' (conceder) or 'volta a perguntar' (revogar); to see what you may do alone "
        "(status); to STOP everything ('para tudo', 'modo seguro' -> parar) or resume (retomar); to show the audit "
        "log of what you did (auditoria); your diary or ideas (diario, ideias); to create a project/tool on your "
        "own with an AI (criar_projeto), run its test (testar_projeto), install it (ativar_projeto), improve an "
        "existing plugin (evoluir_plugin) or list projects (listar_projetos); to turn routine learning off/on "
        "(privacidade). Not for opening a site on request (use abrir_site) or desktop tasks (use execute_mission)."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": (
                "status | habitos | responder_habito | conceder | revogar | parar | retomar | auditoria | diario | "
                "ideias | criar_projeto | testar_projeto | ativar_projeto | evoluir_plugin | listar_projetos | privacidade")},
            "alvo": {"type": "STRING", "description": "Habit name (responder_habito), permission category (conceder/revogar: "
                     "apagar_arquivos, cancelar_agenda, enviar_mensagem, instalar_pacote, baixar_arquivo, "
                     "executar_codigo_gerado, promover_plugin, editar_plugin), or project/plugin name."},
            "resposta": {"type": "STRING", "description": "For responder_habito: sim | sempre | salvar | nao | nunca. "
                         "For privacidade: ligar | desligar."},
            "texto": {"type": "STRING", "description": "For criar_projeto/evoluir_plugin: what the project must do, in the owner's words."},
        },
        "required": ["action"],
    },
}

_CATS = {"apagar": "apagar_arquivos", "apagar arquivos": "apagar_arquivos", "agenda": "cancelar_agenda",
         "mensagem": "enviar_mensagem", "mensagens": "enviar_mensagem", "instalar": "instalar_pacote",
         "baixar": "baixar_arquivo", "download": "baixar_arquivo", "codigo": "executar_codigo_gerado",
         "código": "executar_codigo_gerado", "plugin": "promover_plugin", "editar plugin": "editar_plugin"}


def _cat(x: str) -> str:
    x = (x or "").lower().strip()
    return _CATS.get(x, x.replace(" ", "_"))


def run(parameters: dict, player=None, session_memory=None) -> str:
    a = str(parameters.get("action", "status")).lower().strip()
    alvo = str(parameters.get("alvo", "") or "")
    resp = str(parameters.get("resposta", "") or "")
    texto = str(parameters.get("texto", "") or "")
    try:
        if a == "status":
            return autonomy.status_text()
        if a == "habitos":
            return habits.summary()
        if a == "responder_habito":
            return habits.answer(alvo, resp)
        if a == "conceder":
            return autonomy.grant(_cat(alvo))
        if a == "revogar":
            return autonomy.revoke_all() if alvo.lower() in ("", "tudo", "todas") else autonomy.revoke(_cat(alvo))
        if a == "parar":
            autonomy.halt("pedido do usuário")
            return "Autonomia parada. Só obedeço comandos diretos até você dizer 'retomar'."
        if a == "retomar":
            autonomy.resume()
            return "Autonomia religada."
        if a == "auditoria":
            rows = autonomy.audit_tail(8)
            return "; ".join(f"{r['t'][11:16]} {r['a']} {r['d'][:50]}" for r in rows) or "Nada registrado ainda."
        if a == "diario":
            return mind_core.diary_text()
        if a == "ideias":
            return mind_core.ideas_text()
        if a in ("criar_projeto", "evoluir_plugin"):
            if not texto:
                return "Preciso saber o que o projeto deve fazer."
            say = getattr(player, "write_log", None)
            base = alvo if a == "evoluir_plugin" else ""
            if a == "evoluir_plugin" and not autonomy.check("editar_plugin").allowed:
                return autonomy.ask_or_go("editar_plugin", f"Evoluir plugin {alvo}",
                                          texto[:150], lambda: forge.build(texto, base_plugin=base))
            threading.Thread(target=lambda: _bg_build(texto, base, player), daemon=True).start()
            return "Comecei a construir no workshop. Aviso quando terminar; nada é ativado sem sua aprovação."
        if a == "testar_projeto":
            return forge.test_project(alvo)
        if a == "ativar_projeto":
            return forge.promote(alvo)
        if a == "listar_projetos":
            return forge.list_projects()
        if a == "privacidade":
            on = resp.lower() in ("ligar", "ativar", "on", "sim")
            habits.set_enabled(on)
            return "Aprendizado de rotina ligado." if on else "Aprendizado de rotina desligado e dados apagados."
        return f"Ação '{a}' desconhecida."
    except Exception as e:                      # noqa: BLE001
        return f"jarvis_mind falhou: {e}"


def _bg_build(texto: str, base: str, player) -> None:
    res = forge.build(texto, base_plugin=base)
    m = mind_core.get()
    if m:
        m.say(f"[MIND_REPORT] The project you were building finished. Result: {res[:240]} "
              f"Tell your owner briefly in his language. Do not call any tool.")
    elif player:
        try:
            player.write_log(f"JARVIS: {res}")
        except Exception:
            pass
