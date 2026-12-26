"""Abre no Paint uma imagem criada ou escolhida pelo JARVIS."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path


def open_in_paint(parameters: dict, **_context) -> str:
    if os.name != "nt":
        return "A abertura integrada do Paint está disponível apenas no Windows."

    raw_path = str(parameters.get("image_path") or "").strip()
    if not raw_path:
        return "Informe o caminho completo da imagem que deseja abrir no Paint."

    path = Path(raw_path).expanduser().resolve()
    if not path.is_file():
        return f"Não encontrei a imagem: {path}"
    if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff"}:
        return "Formato não suportado pelo Paint. Use PNG, JPG, BMP, GIF ou TIFF."

    try:
        subprocess.Popen(
            ["mspaint.exe", str(path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:
        return f"Não consegui abrir o Paint: {exc}"

    return f"Abri no Paint: {path}"


TOOL = {
    "name": "open_image_in_paint",
    "description": (
        "Abre uma imagem PNG/JPG/BMP/GIF/TIFF no Paint do Windows para o usuário "
        "continuar editando. Use o caminho completo retornado pela ferramenta de "
        "criação de imagem ou por outra ação de arquivo. Não altera nem sobrescreve "
        "a imagem automaticamente."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "image_path": {
                "type": "STRING",
                "description": "Caminho completo da imagem que será aberta no Paint.",
            },
        },
        "required": ["image_path"],
    },
    "handler": open_in_paint,
}
