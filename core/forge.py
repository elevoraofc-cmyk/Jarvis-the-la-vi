"""core/forge.py — o Jarvis cria, testa e evolui projetos sozinho (v22).

PIPELINE
    1. pede o código a uma IA (Gemini do próprio Jarvis; cai para o LLM local)
    2. valida os arquivos (caminhos, tamanhos, extensões)
    3. varredura estática (AST): acha eval/exec, shell, rede servidor, ctypes,
       leitura de chaves... Achado grave => NÃO roda sem confirmação na tela.
    4. dependências: lista segura instala sozinha em workshop/<projeto>/libs;
       qualquer outra pede permissão.
    5. roda o teste num subprocesso (timeout, ambiente SEM chaves de API)
    6. se falhar, devolve o erro à IA e tenta de novo (até 2 correções)
    7. "promover" copia o plugin para plugins/ (com backup) — pede permissão.

HONESTIDADE SOBRE SEGURANÇA
    O subprocesso é isolamento LEVE (pasta de trabalho própria, ambiente limpo,
    timeout) — não é uma máquina virtual. Quem protege de verdade é a varredura
    + o botão de confirmação. Por isso código com achado grave nunca roda sozinho.

LIMITES FIXOS (não dependem do modelo)
    • só escreve dentro de workshop/ e, ao promover, em plugins/
    • nunca toca em main.py, core/, config/, whatsapp/auth (core.autonomy.PROTECTED)
"""
from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from core import autonomy

BASE_DIR = Path(__file__).resolve().parent.parent
WORKSHOP = BASE_DIR / "workshop"
PLUGINS = BASE_DIR / "plugins"

ALLOWED_EXT = {".py", ".md", ".txt", ".json", ".html", ".css", ".js"}
MAX_FILES, MAX_FILE_BYTES = 12, 60_000
SAFE_PACKAGES = {"requests", "numpy", "pandas", "pillow", "beautifulsoup4", "matplotlib", "psutil",
                 "pyperclip", "rich", "python-dateutil", "tqdm", "openpyxl", "pyyaml"}

_SEVERE_CALLS = {"eval", "exec", "compile", "__import__"}
_SEVERE_ATTRS = {("os", "system"), ("os", "popen"), ("os", "startfile"), ("shutil", "rmtree"),
                 ("os", "remove"), ("os", "unlink"), ("os", "rmdir"), ("os", "removedirs")}
_SEVERE_IMPORTS = {"ctypes", "winreg", "pickle", "marshal", "pty", "paramiko", "keyring"}
_SECRET_WORDS = ("api_keys", "google_token", "google_credentials", "whatsapp/auth", "whatsapp\\auth",
                 "jarvis.key", "voice_profile", ".ssh", "Login Data", "Cookies")


# ── utilidades ────────────────────────────────────────────────────────────────
def slugify(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (s or "projeto").lower()).strip("-")
    return (s or "projeto")[:40]


def _llm(prompt: str) -> str:
    """Gemini do Jarvis; se falhar, LLM local."""
    try:
        from core import gemini
        return gemini.text(prompt, tier=gemini.SMART) or ""
    except Exception:
        pass
    from core.llm_client import call_llm_text
    return call_llm_text(prompt, timeout=240)


def _json_from(text: str) -> dict:
    m = re.search(r"\{.*\}", re.sub(r"```(?:json)?", "", text or ""), re.S)
    if not m:
        raise ValueError("a IA não devolveu JSON")
    return json.loads(m.group(0))


_PROMPT = """You are a senior Python engineer. Build a SMALL, SELF-CONTAINED project for this request:

REQUEST: {spec}
{base}
Rules:
- Return ONLY a JSON object: {{"nome": str, "resumo": str, "arquivos": {{"relative/path.py": "full file content"}},
  "teste": "command to self-test, e.g. python main.py --selftest", "dependencias": [pip names]}}
- Max {maxf} files, python 3.10+, Windows 10 friendly, low RAM (8 GB machine), no GPU.
- If it is a JARVIS plugin, the main file MUST be plugin.py defining PLUGIN = {{name, description, parameters}} and
  run(parameters, player=None, session_memory=None) -> str, never raising.
- Must include a --selftest mode that exits 0 on success and does not need internet.
- Do NOT use eval/exec/os.system/shell=True/ctypes, do NOT open sockets as a server, do NOT read API keys or tokens.
- Write comments in Portuguese (Brazil).
{errors}"""


def _validate_files(files: dict) -> dict:
    if not isinstance(files, dict) or not files:
        raise ValueError("projeto sem arquivos")
    if len(files) > MAX_FILES:
        raise ValueError(f"arquivos demais ({len(files)} > {MAX_FILES})")
    clean = {}
    for rel, content in files.items():
        p = Path(str(rel).replace("\\", "/"))
        if p.is_absolute() or ".." in p.parts or p.suffix.lower() not in ALLOWED_EXT:
            raise ValueError(f"caminho/extensão não permitidos: {rel}")
        text = str(content)
        if len(text.encode("utf-8")) > MAX_FILE_BYTES:
            raise ValueError(f"arquivo grande demais: {rel}")
        clean[p.as_posix()] = text
    return clean


def scan(files: dict) -> list[str]:
    """Varredura estática. Devolve lista de achados; vazia = limpo."""
    found: list[str] = []
    for rel, code in files.items():
        for w in _SECRET_WORDS:
            if w.lower() in code.lower():
                found.append(f"{rel}: menciona dado sensível '{w}'")
        if not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse(code)
        except SyntaxError as e:
            found.append(f"{rel}: erro de sintaxe linha {e.lineno}")
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                f = n.func
                if isinstance(f, ast.Name) and f.id in _SEVERE_CALLS:
                    found.append(f"{rel}:{n.lineno}: chama {f.id}()")
                elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                    if (f.value.id, f.attr) in _SEVERE_ATTRS:
                        found.append(f"{rel}:{n.lineno}: chama {f.value.id}.{f.attr}()")
                    if f.value.id == "subprocess" and any(
                            k.arg == "shell" and getattr(k.value, "value", False) is True for k in n.keywords):
                        found.append(f"{rel}:{n.lineno}: subprocess com shell=True")
                    if f.attr in ("bind", "listen") and f.value.id in ("socket", "s", "sock", "server"):
                        found.append(f"{rel}:{n.lineno}: abre porta de rede")
            elif isinstance(n, ast.Import):
                for a in n.names:
                    if a.name.split(".")[0] in _SEVERE_IMPORTS:
                        found.append(f"{rel}:{n.lineno}: importa {a.name}")
            elif isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] in _SEVERE_IMPORTS:
                found.append(f"{rel}:{n.lineno}: importa de {n.module}")
    return found


def _write_project(slug: str, files: dict, meta: dict) -> Path:
    root = WORKSHOP / slug
    if autonomy.is_protected(root):
        raise PermissionError("pasta protegida")
    root.mkdir(parents=True, exist_ok=True)
    for rel, text in files.items():
        dest = (root / rel).resolve()
        if root.resolve() not in dest.parents:
            raise PermissionError(f"fora do projeto: {rel}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
    (root / "PROJECT.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return root


def _install_deps(root: Path, deps: list) -> tuple[list, list]:
    ok, pending = [], []
    for d in deps or []:
        name = re.sub(r"[^A-Za-z0-9_.\-]", "", str(d)).lower()
        if name in SAFE_PACKAGES:
            ok.append(name)
        elif name:
            pending.append(name)
    if ok:
        try:
            subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--target", str(root / "libs"), *ok],
                           capture_output=True, timeout=240)
        except Exception:
            pass
    return ok, pending


def _run_test(root: Path, cmd: str) -> tuple[bool, str]:
    args = cmd.split() if cmd else [sys.executable, "main.py", "--selftest"]
    if args and args[0] in ("python", "python3", "py"):
        args[0] = sys.executable
    env = {"PATH": "", "SYSTEMROOT": "", "TEMP": str(root), "PYTHONIOENCODING": "utf-8",
           "PYTHONPATH": str(root / "libs")}
    import os
    env["PATH"] = os.environ.get("PATH", "")
    env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "")
    try:
        r = subprocess.run(args, cwd=root, env=env, capture_output=True, text=True, timeout=60)
        out = (r.stdout + "\n" + r.stderr).strip()
        return r.returncode == 0, out[-1500:]
    except subprocess.TimeoutExpired:
        return False, "tempo esgotado (60 s)"
    except Exception as e:                      # noqa: BLE001
        return False, f"não consegui rodar: {e}"


# ── API principal ─────────────────────────────────────────────────────────────
def build(spec: str, base_plugin: str = "", say=None) -> str:
    """Cria (ou evolui, se base_plugin) um projeto no workshop. Devolve um relatório curto."""
    d = autonomy.check("criar_projeto", spec)
    if not d.allowed:
        return f"Não posso criar projetos agora: {d.reason}."
    say = say or (lambda s: None)
    base = ""
    if base_plugin:
        src = PLUGINS / f"{slugify(base_plugin).replace('-', '_')}.py"
        if src.exists() and not autonomy.is_protected(src):
            base = "\nEXISTING PLUGIN TO IMPROVE (keep its PLUGIN name):\n" + src.read_text(encoding="utf-8")[:20000]
    errors, meta, root, files = "", {}, None, {}
    for attempt in range(3):
        try:
            data = _json_from(_llm(_PROMPT.format(spec=spec, base=base, maxf=MAX_FILES, errors=errors)))
            files = _validate_files(data.get("arquivos"))
        except Exception as e:                  # noqa: BLE001
            errors = f"\nPREVIOUS ATTEMPT INVALID: {e}\n"
            continue
        slug = slugify(data.get("nome") or spec)
        findings = scan(files)
        meta = {"nome": data.get("nome", slug), "resumo": data.get("resumo", ""), "pedido": spec,
                "criado": datetime.now().isoformat(timespec="seconds"), "achados": findings,
                "teste": data.get("teste", ""), "status": "criado"}
        root = _write_project(slug, files, meta)
        autonomy.audit("forge_criar", f"{slug}: {spec}", f"{len(files)} arquivos, {len(findings)} achados")
        ok_deps, pend = _install_deps(root, data.get("dependencias") or [])
        meta["dependencias_pendentes"] = pend
        if findings:
            meta["status"] = "aguardando-confirmacao"
            (root / "PROJECT.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            return (f"Criei '{meta['nome']}' em workshop/{slug}, mas a varredura achou {len(findings)} ponto(s) "
                    f"de risco (ex.: {findings[0]}). Não rodei o teste. Revise e use 'testar_projeto' para eu pedir "
                    f"confirmação na tela.")
        passed, out = _run_test(root, meta["teste"])
        if passed:
            meta.update(status="testado-ok", teste_saida=out[-400:])
            (root / "PROJECT.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            extra = f" Dependências que precisam de permissão: {', '.join(pend)}." if pend else ""
            return f"'{meta['nome']}' criado e testado com sucesso em workshop/{slug}.{extra} Diga 'ativar {slug}' para eu instalar."
        errors = f"\nPREVIOUS ATTEMPT FAILED THE SELFTEST. Output:\n{out}\nFix it and return the full JSON again.\n"
        meta.update(status="teste-falhou", teste_saida=out[-400:])
    if root:
        (root / "PROJECT.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return f"Criei '{meta.get('nome')}' em workshop, mas o teste falhou 3 vezes. Última saída: {meta.get('teste_saida', '')[:200]}"
    return "A IA não conseguiu produzir um projeto válido. Nada foi criado."


def test_project(slug: str) -> str:
    """Roda o teste de um projeto com achados — só depois da confirmação na tela."""
    root = WORKSHOP / slugify(slug)
    if not (root / "PROJECT.json").exists():
        return "Projeto não encontrado no workshop."
    meta = json.loads((root / "PROJECT.json").read_text(encoding="utf-8"))

    def _go() -> str:
        passed, out = _run_test(root, meta.get("teste", ""))
        meta["status"] = "testado-ok" if passed else "teste-falhou"
        (root / "PROJECT.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return ("Teste passou." if passed else f"Teste falhou: {out[-200:]}")
    detail = "; ".join(meta.get("achados", [])[:3]) or "sem achados"
    return autonomy.ask_or_go("executar_codigo_gerado", f"Rodar projeto {slug}", detail, _go)


def promote(slug: str) -> str:
    """Instala o plugin do projeto em plugins/ (com backup). Só vale após reiniciar o Jarvis."""
    root = WORKSHOP / slugify(slug)
    src = root / "plugin.py"
    if not src.exists():
        return "Esse projeto não tem plugin.py, então não dá para ativar como plugin."
    meta = json.loads((root / "PROJECT.json").read_text(encoding="utf-8")) if (root / "PROJECT.json").exists() else {}
    if meta.get("status") != "testado-ok":
        return "Só ativo projetos que passaram no teste."
    code = src.read_text(encoding="utf-8")
    if scan({"plugin.py": code}):
        return "O plugin tem pontos de risco na varredura; não ativo sem revisão sua."
    name = slugify(slug).replace("-", "_")
    dest = PLUGINS / f"{name}.py"
    if autonomy.is_protected(dest):
        return "Destino protegido."

    def _go() -> str:
        backup = None
        if dest.exists():
            backup = WORKSHOP / "_backups" / f"{name}_{int(time.time())}.py"
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, backup)
        shutil.copy2(src, dest)
        try:
            from core import undo

            def _undo() -> str:
                if backup:
                    shutil.copy2(backup, dest)
                else:
                    dest.unlink(missing_ok=True)
                return f"Plugin {name} revertido."
            undo.push_undo(f"plugin {name}", _undo)
        except Exception:
            pass
        return f"Plugin '{name}' instalado em plugins/. Vale na próxima vez que eu abrir."
    return autonomy.ask_or_go("promover_plugin", f"Ativar plugin {name}", meta.get("resumo", "")[:150], _go)


def list_projects() -> str:
    if not WORKSHOP.exists():
        return "O workshop está vazio."
    rows = []
    for p in sorted(WORKSHOP.iterdir()):
        mp = p / "PROJECT.json"
        if p.is_dir() and mp.exists():
            try:
                m = json.loads(mp.read_text(encoding="utf-8"))
                rows.append(f"{p.name} ({m.get('status')})")
            except Exception:
                pass
    return "Projetos no workshop: " + (", ".join(rows) if rows else "nenhum") + "."
