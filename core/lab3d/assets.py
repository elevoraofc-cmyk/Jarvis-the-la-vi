"""Download seguro de modelos 3D públicos em OBJ ou ZIP contendo OBJ."""
from __future__ import annotations

import hashlib
import ipaddress
import socket
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from io import BytesIO

MAX_BYTES = 50 * 1024 * 1024


def _validate_url(url: str) -> str:
    u = urllib.parse.urlparse(str(url).strip())
    if u.scheme != "https" or not u.hostname:
        raise ValueError("Modelo remoto precisa usar um link HTTPS público.")
    host = u.hostname.lower()
    if host in {"localhost"} or host.endswith((".local", ".internal")):
        raise ValueError("Endereço local não é permitido para baixar modelos.")
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            raise ValueError("Endereço de rede privada não é permitido.")
    except ValueError as e:
        if "não é permitido" in str(e):
            raise
        # hostname: também bloqueia DNS que resolva para redes privadas
        try:
            for info in socket.getaddrinfo(host, None):
                addr = ipaddress.ip_address(info[4][0])
                if not addr.is_global:
                    raise ValueError("O domínio resolve para uma rede privada.")
        except socket.gaierror:
            raise ValueError("Não foi possível resolver o domínio do modelo.")
    return url


def resolve_obj_url(url: str) -> str:
    """Baixa OBJ ou ZIP com OBJ para config/models/imported; retorna caminho local."""
    url = _validate_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "JARVIS-3D-Lab/1.0"})
    with urllib.request.urlopen(req, timeout=25) as response:
        final = response.geturl()
        _validate_url(final)  # revalidates redirects too (including private-network DNS)
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("O arquivo do modelo excede o limite de 50 MB.")
    digest = hashlib.sha256(data).hexdigest()[:20]
    dest = Path(__file__).resolve().parents[2] / "config" / "models" / "imported"
    dest.mkdir(parents=True, exist_ok=True)
    parsed = urllib.parse.urlparse(final)
    suffix = Path(parsed.path).suffix.lower()
    if data[:4] == b"PK\x03\x04" or suffix == ".zip":
        try:
            with zipfile.ZipFile(BytesIO(data)) as archive:
                candidates = [n for n in archive.namelist()
                              if n.lower().endswith(".obj") and not n.startswith(("/", "\\"))]
                candidates = [n for n in candidates if ".." not in Path(n).parts]
                if not candidates:
                    raise ValueError("O ZIP não contém um arquivo OBJ.")
                # Escolhe o OBJ principal, geralmente o maior arquivo.
                info = max((archive.getinfo(n) for n in candidates), key=lambda x: x.file_size)
                if info.file_size > MAX_BYTES:
                    raise ValueError("O OBJ extraído excede o limite permitido.")
                content = archive.read(info)
        except zipfile.BadZipFile:
            raise ValueError("O arquivo ZIP do modelo está inválido.")
        target = dest / f"modelo_{digest}.obj"
    elif suffix == ".obj" or data.lstrip().startswith((b"v ", b"#", b"o ", b"mtllib")):
        content = data
        target = dest / f"modelo_{digest}.obj"
    else:
        raise ValueError("Formato não suportado. Use OBJ direto ou ZIP contendo OBJ (GLB/GLTF ainda não é compatível).")
    # Checagem mínima antes de persistir; o parser OBJ fará a validação geométrica completa.
    if b"\nv " not in b"\n" + content or b"\nf " not in b"\n" + content:
        raise ValueError("O arquivo não parece conter geometria OBJ válida.")
    target.write_bytes(content)
    return str(target)
