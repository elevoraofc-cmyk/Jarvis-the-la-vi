"""Desenha uma composição em PNG e abre o resultado no Paint do Windows.

A imagem é criada numa folha nova; arquivos existentes nunca são sobrescritos.
O usuário pode continuar editando no Paint normalmente.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw


def _color(value: str) -> tuple[int, int, int]:
    raw = str(value or "#202020").strip().lstrip("#")
    if len(raw) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", raw):
        raise ValueError(f"Cor inválida: {value}. Use hexadecimal RRGGBB.")
    return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))


def _destination(name: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9À-ÿ _.-]", "", str(name or "desenho_jarvis"))
    safe = re.sub(r"\s+", "_", safe.strip(" ._"))[:64] or "desenho_jarvis"
    folder = Path.home() / "Pictures" / "JARVIS"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{safe}.png"
    n = 2
    while path.exists():
        path = folder / f"{safe}_{n}.png"
        n += 1
    return path


def draw_in_paint(parameters: dict, **_context) -> str:
    if os.name != "nt":
        return "O Paint está disponível apenas no Windows."

    try:
        width = int(parameters.get("width", 1200))
        height = int(parameters.get("height", 800))
        if not (320 <= width <= 2400 and 240 <= height <= 1800):
            return "A folha precisa ter largura entre 320–2400 e altura entre 240–1800 pixels."

        background = _color(parameters.get("background", "#FFFFFF"))
        image = Image.new("RGB", (width, height), background)
        draw = ImageDraw.Draw(image)

        strokes = parameters.get("strokes") or []
        shapes = parameters.get("shapes") or []
        if len(strokes) > 160 or len(shapes) > 160:
            return "Limite de 160 traços e 160 formas por desenho."

        def point(pair):
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise ValueError("Cada ponto precisa ser [x, y].")
            x, y = int(pair[0]), int(pair[1])
            if not (0 <= x < width and 0 <= y < height):
                raise ValueError(f"Ponto fora da folha: [{x}, {y}].")
            return x, y

        for stroke in strokes:
            pts = [point(p) for p in stroke.get("points", [])]
            if len(pts) < 2 or len(pts) > 1000:
                raise ValueError("Cada traço precisa ter de 2 a 1000 pontos.")
            color = _color(stroke.get("color", "#202020"))
            thickness = max(1, min(40, int(stroke.get("width", 5))))
            draw.line(pts, fill=color, width=thickness, joint="curve")
            radius = thickness // 2
            for x, y in (pts[0], pts[-1]):
                draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=color)

        for shape in shapes:
            kind = str(shape.get("type", "")).lower()
            x1, y1 = point(shape.get("from", [0, 0]))
            x2, y2 = point(shape.get("to", [0, 0]))
            color = _color(shape.get("color", "#202020"))
            fill_value = shape.get("fill")
            fill = _color(fill_value) if fill_value else None
            thickness = max(1, min(40, int(shape.get("width", 4))))
            box = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
            if kind == "rectangle":
                draw.rectangle(box, outline=color, fill=fill, width=thickness)
            elif kind == "ellipse":
                draw.ellipse(box, outline=color, fill=fill, width=thickness)
            elif kind == "line":
                draw.line((x1, y1, x2, y2), fill=color, width=thickness)
            elif kind == "triangle":
                mid = (x1 + x2) // 2
                draw.polygon([(mid, y1), (x2, y2), (x1, y2)], outline=color, fill=fill)
            else:
                raise ValueError(f"Forma não reconhecida: {kind}")

        destination = _destination(parameters.get("filename", "desenho_jarvis"))
        image.save(destination, format="PNG", optimize=True)
        subprocess.Popen(
            ["mspaint.exe", str(destination)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return f"Desenho criado e aberto no Paint: {destination}"
    except Exception as exc:
        return f"Não consegui criar o desenho: {exc}"


TOOL = {
    "name": "draw_in_paint",
    "description": (
        "Cria um desenho numa folha PNG e abre no Paint do Windows para continuar "
        "editando. Use strokes para linhas livres (cada item tem points [[x,y],...], "
        "color hexadecimal e width); use shapes para rectangle, ellipse, line ou "
        "triangle (from, to, color, width e fill opcional). Coordenadas partem do "
        "canto superior esquerdo. A folha padrão é 1200x800. Informe uma composição "
        "completa e organizada; não use coordenadas fora da folha."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "filename": {"type": "STRING", "description": "Nome do arquivo sem extensão."},
            "width": {"type": "INTEGER", "description": "Largura entre 320 e 2400."},
            "height": {"type": "INTEGER", "description": "Altura entre 240 e 1800."},
            "background": {"type": "STRING", "description": "Cor hexadecimal, padrão #FFFFFF."},
            "strokes": {
                "type": "ARRAY",
                "items": {"type": "OBJECT", "properties": {
                    "points": {"type": "ARRAY", "items": {"type": "ARRAY", "items": {"type": "INTEGER"}}},
                    "color": {"type": "STRING"},
                    "width": {"type": "INTEGER"}
                }, "required": ["points"]}
            },
            "shapes": {
                "type": "ARRAY",
                "items": {"type": "OBJECT", "properties": {
                    "type": {"type": "STRING"},
                    "from": {"type": "ARRAY", "items": {"type": "INTEGER"}},
                    "to": {"type": "ARRAY", "items": {"type": "INTEGER"}},
                    "color": {"type": "STRING"},
                    "fill": {"type": "STRING"},
                    "width": {"type": "INTEGER"}
                }, "required": ["type", "from", "to"]}
            }
        },
        "required": ["filename", "strokes", "shapes"]
    },
    "handler": draw_in_paint
}
