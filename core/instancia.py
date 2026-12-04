"""core/instancia.py — garante UM Jarvis só por pasta (v22).

Problema que resolve: o atalho abre o Jarvis com pythonw.exe (sem janela). Se uma cópia antiga fica
rodando escondida (travada, ou aberta duas vezes), ela segura a câmera e o microfone, e usa a mesma
chave do Gemini. A cópia nova então: não consegue ligar a câmera, ouve mas não responde, ou responde
atrasado. Aqui, ao abrir, o Jarvis procura outra cópia DESTA mesma pasta e a fecha.

Segurança: só fecha processos Python cuja linha de comando aponta para o main.py DESTA pasta.
Nunca fecha a si mesmo, nem os processos "pai" que o iniciaram (py.exe / atalho do venv).
"""
from __future__ import annotations

import os
from pathlib import Path

_PY_NAMES = {"python.exe", "pythonw.exe", "python3.exe", "python", "python3", "pythonw"}


def _mesmo_main(arg: str, cwd: str | None, alvo: Path) -> bool:
    try:
        p = Path(arg)
        if not p.is_absolute() and cwd:
            p = Path(cwd) / p
        return p.name.lower() == "main.py" and p.resolve() == alvo.resolve()
    except Exception:
        return False


def outras_copias(raiz: Path | None = None) -> list:
    """Lista de processos psutil que são OUTRO Jarvis desta pasta."""
    import psutil
    alvo = (raiz or Path(__file__).resolve().parent.parent) / "main.py"
    eu = psutil.Process(os.getpid())
    poupar = {eu.pid}
    try:
        poupar |= {p.pid for p in eu.parents()}
        poupar |= {p.pid for p in eu.children(recursive=True)}
    except Exception:
        pass
    achados = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            if p.pid in poupar or (p.info["name"] or "").lower() not in _PY_NAMES:
                continue
            cmd = p.info["cmdline"] or []
            try:
                cwd = p.cwd()
            except Exception:
                cwd = None
            if any(_mesmo_main(a, cwd, alvo) for a in cmd[1:]):
                achados.append(p)
        except Exception:
            continue
    return achados


def garantir_instancia_unica(log=print) -> int:
    """Fecha outras cópias deste Jarvis. Devolve quantas foram fechadas."""
    try:
        import psutil
    except Exception:
        return 0
    n = 0
    try:
        velhas = outras_copias()
        for p in velhas:
            try:
                log(f"[Instância] Outra cópia do Jarvis (PID {p.pid}) estava aberta; fechando.")
                p.terminate()
            except Exception:
                pass
        if velhas:
            _, vivas = psutil.wait_procs(velhas, timeout=4)
            for p in vivas:
                try:
                    p.kill()
                except Exception:
                    pass
            psutil.wait_procs(vivas, timeout=3)
            n = len(velhas)
            import time
            time.sleep(1.0)          # dá tempo do Windows liberar câmera e microfone
    except Exception as e:           # noqa: BLE001  (nunca impede o Jarvis de abrir)
        log(f"[Instância] verificação falhou: {e}")
    return n
