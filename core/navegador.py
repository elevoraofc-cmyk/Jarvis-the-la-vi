"""
Navegadores do Windows: acha o programa (Opera GX, Opera, Chrome, Edge, Firefox,
Brave) e abre um endereço NELE, não no navegador padrão do sistema.

Escolha do navegador, nesta ordem:
  1. o que foi pedido na hora ("abre no Chrome");
  2. "navegador_padrao" em config/api_keys.json (ex.: "operagx");
  3. Opera GX, se estiver instalado;
  4. o navegador padrão do Windows.

IMPORTANTE (correção): se o usuário PEDIU um navegador específico e ele não foi
achado, o Jarvis NÃO troca por outro em silêncio (era assim que "Opera GX" virava
"Opera" comum). Ele avisa e só então usa o padrão do Windows.

Como o programa é procurado (para no primeiro que existir):
  - pastas de instalação conhecidas (usuário e Program Files, 32 e 64 bits);
  - Registro do Windows: App Paths, StartMenuInternet e a lista de programas
    instalados (Uninstall) — pega instalações em pastas fora do comum;
  - atalhos do Menu Iniciar (Opera GX.lnk etc.);
  - PATH do sistema.
"""
from __future__ import annotations

import glob
import json
import os
import platform
import shutil
import subprocess
import unicodedata
import webbrowser
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CFG_PATH = BASE / "config" / "api_keys.json"

# nome falado -> chave interna
_NOMES = {
    "opera gx": "operagx", "operagx": "operagx", "opera g x": "operagx",
    "opera": "opera",
    "chrome": "chrome", "google chrome": "chrome", "crome": "chrome",
    "edge": "edge", "microsoft edge": "edge",
    "firefox": "firefox", "mozilla firefox": "firefox",
    "brave": "brave",
}

_CHROMIUM = {"operagx", "opera", "chrome", "edge", "brave"}

# nome do processo que toca o áudio (usado para checar se a música começou)
PROCESSO = {
    "operagx": "opera.exe", "opera": "opera.exe", "chrome": "chrome.exe",
    "edge": "msedge.exe", "firefox": "firefox.exe", "brave": "brave.exe",
}

NOME_BONITO = {
    "operagx": "Opera GX", "opera": "Opera", "chrome": "Chrome",
    "edge": "Edge", "firefox": "Firefox", "brave": "Brave",
}

_cache: dict[str, str] = {}


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return " ".join(s.lower().replace("-", " ").split())


def chave(nome: str) -> str | None:
    """'Opera GX' -> 'operagx'. None se não for um navegador conhecido."""
    k = _fold(nome)
    if not k:
        return None
    if k in _NOMES:
        return _NOMES[k]
    sem_espaco = k.replace(" ", "")
    if "opera" in k and ("gx" in sem_espaco):
        return "operagx"
    # "o opera gx", "navegador opera", "google chrome" dentro de uma frase
    for nome_falado, valor in sorted(_NOMES.items(), key=lambda kv: -len(kv[0])):
        if nome_falado in k.split() or f" {nome_falado} " in f" {k} ":
            return valor
    return None


def _env(*nomes: str) -> list[Path]:
    return [Path(os.environ[n]) for n in nomes if os.environ.get(n)]


def _classificar(caminho: str) -> str | None:
    """Que navegador é este executável? Olha o caminho completo."""
    low = str(caminho).lower().replace("/", "\\")
    nome = low.rsplit("\\", 1)[-1]
    if nome in ("opera.exe", "launcher.exe", "opera_gx.exe") and "opera" in low:
        return "operagx" if ("opera gx" in low or "operagx" in low or "opera_gx" in low) else "opera"
    if nome == "chrome.exe":
        return "chrome"
    if nome == "msedge.exe":
        return "edge"
    if nome == "firefox.exe":
        return "firefox"
    if nome == "brave.exe":
        return "brave"
    return None


def _candidatos(k: str) -> list[Path]:
    local = _env("LOCALAPPDATA")
    prog = _env("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")
    tudo = local + prog
    out: list[Path] = []
    if k == "operagx":
        for b in local:
            out += [b / "Programs" / "Opera GX" / "opera.exe",
                    b / "Programs" / "Opera GX" / "launcher.exe"]
            out += [Path(p) for p in glob.glob(str(b / "Programs" / "Opera GX*" / "opera.exe"))]
        for b in prog:
            out += [b / "Opera GX" / "opera.exe", b / "Opera GX" / "launcher.exe"]
    elif k == "opera":
        for b in local:
            out += [b / "Programs" / "Opera" / "opera.exe", b / "Programs" / "Opera" / "launcher.exe"]
        for b in prog:
            out += [b / "Opera" / "opera.exe", b / "Opera" / "launcher.exe"]
    elif k == "chrome":
        out = [b / "Google" / "Chrome" / "Application" / "chrome.exe" for b in tudo]
    elif k == "edge":
        out = [b / "Microsoft" / "Edge" / "Application" / "msedge.exe" for b in tudo]
    elif k == "firefox":
        out = [b / "Mozilla Firefox" / "firefox.exe" for b in tudo]
    elif k == "brave":
        out = [b / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe" for b in tudo]
    return out


def _limpar_comando(v: str) -> str:
    """'"C:\\x\\opera.exe" --flag' -> C:\\x\\opera.exe"""
    v = str(v or "").strip()
    if v.startswith('"'):
        v = v[1:].split('"', 1)[0]
    else:
        low = v.lower()
        i = low.find(".exe")
        if i != -1:
            v = v[: i + 4]
    return os.path.expandvars(v.strip())


def _caminhos_do_registro() -> list[str]:
    """Todo executável de navegador que o Registro do Windows conhece."""
    if platform.system() != "Windows":
        return []
    achados: list[str] = []
    try:
        import winreg
    except Exception:
        return []

    vistas = [0]
    for extra in (getattr(winreg, "KEY_WOW64_64KEY", 0), getattr(winreg, "KEY_WOW64_32KEY", 0)):
        if extra:
            vistas.append(extra)
    raizes = (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)

    def _abrir(raiz, caminho, vista):
        return winreg.OpenKey(raiz, caminho, 0, winreg.KEY_READ | vista)

    # 1) App Paths
    for exe in ("opera.exe", "launcher.exe", "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe"):
        for raiz in raizes:
            for vista in vistas:
                try:
                    with _abrir(raiz, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}", vista) as h:
                        v, _ = winreg.QueryValueEx(h, "")
                        if v:
                            achados.append(_limpar_comando(v))
                except OSError:
                    continue

    # 2) StartMenuInternet: lista todo navegador instalado, com o nome verdadeiro
    for raiz in raizes:
        for vista in vistas:
            try:
                with _abrir(raiz, r"SOFTWARE\Clients\StartMenuInternet", vista) as h:
                    i = 0
                    while True:
                        try:
                            sub = winreg.EnumKey(h, i)
                        except OSError:
                            break
                        i += 1
                        try:
                            with _abrir(raiz, rf"SOFTWARE\Clients\StartMenuInternet\{sub}\shell\open\command", vista) as c:
                                v, _ = winreg.QueryValueEx(c, "")
                                if v:
                                    achados.append(_limpar_comando(v))
                        except OSError:
                            continue
            except OSError:
                continue

    # 3) Lista de programas instalados
    bases = (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
             r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall")
    for raiz in raizes:
        for base in bases:
            try:
                with winreg.OpenKey(raiz, base) as h:
                    n = winreg.QueryInfoKey(h)[0]
                    for i in range(n):
                        try:
                            sub = winreg.EnumKey(h, i)
                            with winreg.OpenKey(raiz, rf"{base}\{sub}") as s:
                                try:
                                    nome = str(winreg.QueryValueEx(s, "DisplayName")[0])
                                except OSError:
                                    continue
                                if not any(t in nome.lower() for t in ("opera", "chrome", "edge", "firefox", "brave")):
                                    continue
                                for campo in ("DisplayIcon", "InstallLocation"):
                                    try:
                                        v = str(winreg.QueryValueEx(s, campo)[0] or "")
                                    except OSError:
                                        continue
                                    v = _limpar_comando(v.split(",")[0])
                                    if v.lower().endswith(".exe"):
                                        achados.append(v)
                                    elif v and Path(v).is_dir():
                                        for e in ("opera.exe", "launcher.exe"):
                                            achados.append(str(Path(v) / e))
                        except OSError:
                            continue
            except OSError:
                continue
    return achados


def _caminhos_dos_atalhos() -> list[str]:
    """Alvo dos atalhos do Menu Iniciar (Opera GX.lnk, Google Chrome.lnk...)."""
    if platform.system() != "Windows":
        return []
    pastas = [Path(p) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
              for p in (os.environ.get("APPDATA"), os.environ.get("PROGRAMDATA")) if p]
    out: list[str] = []
    try:
        import win32com.client  # type: ignore
        sh = win32com.client.Dispatch("WScript.Shell")
    except Exception:
        return []
    for pasta in pastas:
        for lnk in glob.glob(str(pasta / "**" / "*.lnk"), recursive=True):
            nome = os.path.basename(lnk).lower()
            if not any(t in nome for t in ("opera", "chrome", "edge", "firefox", "brave")):
                continue
            try:
                alvo = sh.CreateShortCut(lnk).Targetpath
                if alvo and str(alvo).lower().endswith(".exe"):
                    out.append(str(alvo))
            except Exception:
                continue
    return out


def achar_exe(k: str) -> str | None:
    """Caminho do .exe do navegador `k`, ou None. Lembra o que já achou."""
    if not k:
        return None
    em_cache = _cache.get(k)
    if em_cache and Path(em_cache).exists():
        return em_cache

    def _guardar(p: str) -> str:
        _cache[k] = str(p)
        return str(p)

    for p in _candidatos(k):
        if p.exists():
            return _guardar(p)

    for fonte in (_caminhos_do_registro, _caminhos_dos_atalhos):
        try:
            for caminho in fonte():
                if caminho and Path(caminho).exists() and _classificar(caminho) == k:
                    return _guardar(caminho)
        except Exception as e:
            print(f"[Navegador] busca em {fonte.__name__} falhou: {e}")

    if k in ("chrome", "firefox", "brave"):
        w = shutil.which(k)
        if w:
            return _guardar(w)
    if k == "edge":
        w = shutil.which("msedge")
        if w:
            return _guardar(w)
    return None


def _preferido() -> str | None:
    try:
        c = json.loads(CFG_PATH.read_text(encoding="utf-8"))
        return chave(str(c.get("navegador_padrao") or ""))
    except Exception:
        return None


def escolher(pedido: str = "") -> tuple[str | None, str | None]:
    """(chave, caminho_do_exe) do navegador a usar; (None, None) = padrão do Windows.

    Se `pedido` for um navegador conhecido e não existir, devolve (None, None) em
    vez de pegar outro: quem chamou decide o que dizer (veja `resolver`)."""
    kp = chave(pedido) if pedido else None
    if kp:
        exe = achar_exe(kp)
        return (kp, exe) if exe else (None, None)
    for k in (_preferido(), "operagx"):
        if k:
            exe = achar_exe(k)
            if exe:
                return k, exe
    return None, None


def resolver(pedido: str = "") -> tuple[str | None, str | None, str]:
    """(chave, exe, aviso). `aviso` é '' quando tudo certo; senão explica o que
    aconteceu (ex.: o navegador pedido não foi achado)."""
    kp = chave(pedido) if pedido else None
    k, exe = escolher(pedido)
    if kp and not exe:
        return None, None, (f"Não encontrei o {NOME_BONITO.get(kp, kp)} instalado neste "
                            f"computador")
    return k, exe, ""


def _popen(args: list[str]) -> None:
    flags = 0
    if platform.system() == "Windows":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     stdin=subprocess.DEVNULL, creationflags=flags, close_fds=True)


def abrir_url(url: str, navegador: str = "", tocar_sozinho: bool = False) -> str:
    """Abre `url` no navegador escolhido. Devolve o nome do que foi usado
    (e, se o pedido não pôde ser atendido, diz isso)."""
    k, exe, aviso = resolver(navegador)
    if exe:
        args = [exe]
        if tocar_sozinho and k in _CHROMIUM:
            # só vale se o navegador ainda não estiver aberto; se já estiver, ele ignora
            args.append("--autoplay-policy=no-user-gesture-required")
        args.append(url)
        try:
            _popen(args)
            return NOME_BONITO.get(k, k)
        except Exception as e:
            aviso = f"Não consegui iniciar o {NOME_BONITO.get(k, k)} ({e})"
    # Último recurso: navegador padrão do Windows, avisando a verdade.
    try:
        if platform.system() == "Windows":
            os.startfile(url)  # type: ignore[attr-defined]
        else:
            webbrowser.open(url)
    except Exception:
        webbrowser.open(url)
    return "navegador padrão do sistema" + (f" ({aviso})" if aviso else "")


def abrir_navegador(nome: str) -> str | None:
    """Só abre o navegador (sem site). None se não achou."""
    k = chave(nome)
    exe = achar_exe(k) if k else None
    if not exe:
        return None
    try:
        _popen([exe])
    except Exception as e:
        print(f"[Navegador] não consegui abrir {nome}: {e}")
        return None
    return k
