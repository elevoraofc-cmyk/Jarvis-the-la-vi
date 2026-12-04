"""Hora e data certas de Fernandópolis (horário de Brasília, UTC-3)."""
from datetime import datetime, timedelta, timezone

_BRT = timezone(timedelta(hours=-3))       # o Brasil não tem horário de verão desde 2019
_DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
         "sexta-feira", "sábado", "domingo"]
_MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
          "agosto", "setembro", "outubro", "novembro", "dezembro"]


def current_time(parameters: dict, player=None, session_memory=None) -> str:
    now = datetime.now(_BRT)
    msg = (f"It is {now:%H:%M} in Fernandópolis, São Paulo (Brasília time), "
           f"{_DIAS[now.weekday()]}, {now.day} de {_MESES[now.month - 1]} de {now.year}.")
    if player:
        try:
            player.write_log(f"JARVIS: {msg}")
        except Exception:
            pass
    return msg


TOOL = {
    "name": "current_time",
    "description": (
        "Gives the exact current time and date. Use it whenever the user asks what "
        "time it is, today's date or the day of the week. The time is ALWAYS the one "
        "in Fernandópolis, São Paulo, the user's home city: never ask which city. "
        "Say only the time (and the date if asked), in Portuguese, naturally."
    ),
    "parameters": {"type": "OBJECT", "properties": {}, "required": []},
    "handler": current_time,
}
