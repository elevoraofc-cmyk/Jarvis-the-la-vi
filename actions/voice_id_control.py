"""Cadastro e controle da identificação de voz (só a voz do dono é obedecida)."""
from core.voice_id import get_gate


def voice_id_control(parameters: dict, player=None, session_memory=None) -> str:
    action = (parameters.get("action") or "status").strip().lower()
    gate = get_gate()
    try:
        if action == "enroll":
            gate.start_enrollment()
            return ("Registration started. Tell the user, in one or two short sentences, "
                    "to speak normally for about twenty-five seconds (any sentences, "
                    "close to the microphone, quiet room); you will confirm when it is done. "
                    "Do not speak again until you are told it finished.")
        if action == "off":
            gate.set_enabled(False)
            return "Voice identification turned off: any voice is accepted now."
        if action == "on":
            if not gate.has_profile:
                return "There is no registered voice yet; ask the user if he wants to register it."
            gate.set_enabled(True)
            return "Voice identification turned on: only the owner's voice is accepted."
        return f"Voice identification status: {gate.status_text()}."
    except Exception as e:
        return f"Voice identification failed: {e}"


TOOL = {
    "name": "voice_id_control",
    "description": (
        "Controls the voice recognition that makes the assistant obey only the owner. "
        "action='enroll' when the user asks to register / record / update his voice "
        "(e.g. 'cadastre minha voz'); 'off' / 'on' to disable / enable the voice check; "
        "'status' to say whether it is working."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "enroll, on, off or status"},
        },
        "required": ["action"],
    },
    "handler": voice_id_control,
}
