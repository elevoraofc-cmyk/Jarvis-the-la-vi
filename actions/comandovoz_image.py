"""Geração e edição de imagens para o JARVIS usando o Codex CLI já autenticado.

O recurso não usa uma chave de API própria. Ele usa a sessão do Codex do usuário
e respeita os limites da conta/plano conectados.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

IMAGE_TIMEOUT_SECONDS = 300
CODEX_FLAGS = [
    "--json", "--ephemeral", "--skip-git-repo-check",
    "--ignore-user-config", "--ignore-rules", "-s", "read-only",
    "-c", "model_reasoning_effort=low",
    *(item for feature in (
        "shell_tool", "unified_exec", "hooks", "plugins", "apps",
        "browser_use", "multi_agent",
    ) for item in ("--disable", feature)),
]


def _safe_name(value: str) -> str:
    name = re.sub(r"[^A-Za-z0-9À-ÿ _.-]", "", str(value or "").strip())
    name = re.sub(r"\s+", " ", name).strip(" .")
    if not name:
        name = "imagem_jarvis"
    return name[:80]


def _next_destination(folder: Path, stem: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    candidate = folder / f"{stem}.png"
    index = 2
    while candidate.exists():
        candidate = folder / f"{stem}_{index}.png"
        index += 1
    return candidate


def create_image(parameters: dict, **_context) -> str:
    """Cria uma imagem ou edita uma imagem-base sem sobrescrever arquivos."""
    if os.name != "nt":
        return "A geração integrada está configurada para Windows."

    prompt = str(parameters.get("prompt") or "").strip()
    if not prompt or len(prompt) > 6000:
        return "Informe uma descrição de imagem com até 6000 caracteres."

    codex = shutil.which("codex")
    if not codex:
        return (
            "O Codex CLI não está instalado ou não está no PATH. "
            "Instale-o e conclua o login no próprio Codex para habilitar a geração."
        )

    from PIL import Image, ImageOps

    base_value = str(parameters.get("base_image") or "").strip()
    name = _safe_name(parameters.get("filename") or "imagem_jarvis")
    output_folder = Path.home() / "Pictures" / "JARVIS"
    output_folder.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="jarvis_image_") as temp_dir:
        work = Path(temp_dir)
        command = [codex, "exec"]
        if base_value:
            base = Path(base_value).expanduser()
            if not base.is_file():
                return f"Não encontrei a imagem-base: {base_value}"
            try:
                with Image.open(base) as source:
                    prepared = ImageOps.exif_transpose(source).convert("RGBA")
                    prepared.thumbnail((2048, 2048))
                    prepared.save(work / "base.png")
            except Exception as exc:
                return f"Não consegui abrir a imagem-base: {exc}"
            command += ["-i", "base.png"]

        task = "Edite a imagem anexada" if base_value else "Crie uma imagem"
        instruction = (
            f"{task} usando a ferramenta de geração de imagens, uma única vez. "
            "Não execute outras tarefas nem altere arquivos fora desta pasta. "
            f"Pedido do usuário: {prompt}"
        )
        try:
            process = subprocess.Popen(
                command + CODEX_FLAGS + ["-"],
                cwd=str(work),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            output, _ = process.communicate(
                instruction, timeout=IMAGE_TIMEOUT_SECONDS
            )
        except subprocess.TimeoutExpired:
            try:
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(process.pid)],
                    capture_output=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except Exception:
                process.kill()
            return "A geração demorou mais de cinco minutos e foi interrompida."
        except Exception as exc:
            return f"Não consegui iniciar a geração de imagem: {exc}"

        if process.returncode != 0:
            return "O Codex não concluiu a geração. Verifique o login e os limites da conta. " + (output or "")[-700:]

        match = re.search(r'"thread_id"\s*:\s*"([0-9a-f-]{36})"', output or "")
        if not match:
            return "O Codex terminou, mas não informou a conversa de geração. " + (output or "")[-500:]

        codex_home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        generated_dir = codex_home / "generated_images" / match.group(1)
        generated = sorted(
            generated_dir.glob("*.png"),
            key=lambda item: item.stat().st_mtime,
        ) if generated_dir.is_dir() else []
        if not generated:
            return (
                "Não encontrei a imagem gerada. Confirme se a ferramenta de imagens "
                "está disponível na conta do Codex. " + (output or "")[-500:]
            )

        destination = _next_destination(output_folder, name)
        try:
            shutil.copy2(generated[-1], destination)
        except Exception as exc:
            return f"A imagem foi gerada, mas não consegui salvá-la: {exc}"

    return f"Imagem pronta: {destination}"


TOOL = {
    "name": "create_image",
    "description": (
        "Cria uma imagem, ilustração, foto ou logotipo a partir de uma descrição, "
        "ou edita uma imagem-base. Salva uma nova imagem PNG na pasta Imagens/JARVIS. "
        "Não sobrescreve arquivos. A geração usa o Codex conectado à conta do usuário "
        "e pode consumir os limites dessa conta. prompt: descrição completa da imagem; "
        "filename: nome curto para o arquivo; base_image: caminho completo opcional "
        "da imagem a editar."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "prompt": {"type": "STRING", "description": "Descrição detalhada da imagem."},
            "filename": {"type": "STRING", "description": "Nome do arquivo, sem extensão."},
            "base_image": {"type": "STRING", "description": "Caminho completo opcional da imagem-base."},
        },
        "required": ["prompt", "filename"],
    },
    "handler": create_image,
}
