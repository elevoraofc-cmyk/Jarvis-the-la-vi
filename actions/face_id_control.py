"""Cadastro e gerenciamento local do reconhecimento facial do JARVIS."""
from core.face_id import get_face_gate


def face_id_control(parameters: dict, player=None, session_memory=None) -> str:
    action = (parameters.get("action") or "status").strip().lower()
    gate = get_face_gate()
    try:
        if action in {"enroll", "register", "cadastro"}:
            # Avoid a lockout: face enrollment is only enabled after the owner's
            # voice profile already exists, because both factors are required.
            from core.voice_id import get_gate as get_voice_gate
            voice_gate = get_voice_gate()
            if not voice_gate.has_profile:
                return ("Cadastre sua voz primeiro. Depois, cadastre seu rosto. "
                        "O JARVIS exige os dois cadastros para ativar a autenticação dupla.")
            voice_gate.set_enabled(True)
            from actions.screen_processor import start_background_camera, background_camera_is_running
            if not background_camera_is_running():
                ok, message = start_background_camera()
                if not ok:
                    return "Não consegui iniciar a câmera: " + message
            if player is not None:
                try:
                    player.write_log("SYS: Cadastro facial iniciado. Olhe para a câmera por alguns segundos.")
                except Exception:
                    pass
            ok, message = gate.enroll_from_camera()
            return ("Cadastro facial concluído: " if ok else "Cadastro facial não concluído: ") + message
        if action in {"delete", "remove", "apagar"}:
            return gate.delete_profile()
        if action in {"status", "state"}:
            return ("Rosto cadastrado e pronto para verificação." if gate.has_profile
                    else "Nenhum rosto cadastrado ainda.")
        return "Ação inválida. Use enroll, delete ou status."
    except Exception as exc:
        return f"Falha no reconhecimento facial: {str(exc)[:160]}"


TOOL = {
    "name": "face_id_control",
    "description": (
        "Manage the owner's local face enrollment. Use action='enroll' when the user "
        "asks to register their face; tell them to look directly at the webcam with "
        "good lighting for several seconds. Use 'status' to check enrollment or 'delete' "
        "to erase the stored face template. Face verification is combined with the "
        "existing voice identity gate; it never overrides a voice that is far outside "
        "the enrolled voice profile."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "enroll, status or delete"}
        },
        "required": ["action"],
    },
    "handler": face_id_control,
}
