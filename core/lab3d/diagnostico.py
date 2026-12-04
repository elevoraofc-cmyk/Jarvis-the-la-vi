"""Diagnóstico do JARVIS 3D LAB.

Execute na pasta principal do JARVIS:
    python -m core.lab3d.diagnostico

Gera config/lab3d_diagnostico.txt e também imprime o relatório no terminal.
Não altera configurações nem arquivos do usuário.
"""
from __future__ import annotations

import importlib
import os
import platform
import sys
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "config" / "lab3d_diagnostico.txt"
results: list[tuple[str, bool, str]] = []


def check(label: str, fn) -> None:
    try:
        value = fn()
        results.append((label, True, str(value or "OK")))
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}"
        tb = traceback.format_exc()
        results.append((label, False, detail + "\n" + tb))


def import_module(name: str):
    return importlib.import_module(name).__name__


def check_qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication, QWidget
    app = QApplication.instance() or QApplication([])
    widget = QWidget()
    widget.close()
    return f"PyQt6 importado; QApplication criada; Qt plataforma={app.platformName()}"


def check_write():
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    probe = REPORT.parent / ".lab3d_write_test.tmp"
    probe.write_text("ok", encoding="utf-8")
    probe.unlink(missing_ok=True)
    return f"pasta gravável: {REPORT.parent}"


def main() -> int:
    print("=== DIAGNÓSTICO JARVIS 3D LAB ===")
    print(f"Data: {datetime.now().astimezone().isoformat(timespec='seconds')}")
    print(f"Python: {sys.version}")
    print(f"Executável: {sys.executable}")
    print(f"Sistema: {platform.platform()}")
    print(f"Raiz detectada: {ROOT}")
    print()

    required = [
        "numpy",
        "PyQt6",
        "core.lab3d.generators",
        "core.lab3d.render",
        "core.lab3d.gestures",
        "core.lab3d.interaction",
        "core.lab3d.math3d",
        "core.lab3d.scene",
        "core.lab3d.tracker",
        "core.lab3d.session",
        "core.lab3d.window",
        "plugins.lab3d",
    ]
    for name in required:
        check(f"Importação: {name}", lambda n=name: import_module(n))

    check("Inicialização básica do Qt", check_qt)
    check("Permissão para gravar relatório", check_write)

    ok_count = sum(ok for _, ok, _ in results)
    fail_count = len(results) - ok_count
    lines = [
        "=== DIAGNÓSTICO JARVIS 3D LAB ===",
        f"Data: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"Python: {sys.version}",
        f"Executável: {sys.executable}",
        f"Sistema: {platform.platform()}",
        f"Raiz detectada: {ROOT}",
        "",
    ]
    for label, ok, detail in results:
        status = "OK" if ok else "FALHA"
        lines.extend([f"[{status}] {label}", detail, ""])
    lines.append(f"RESULTADO: {ok_count} OK | {fail_count} FALHAS")
    lines.append("")
    lines.append("Se houver falha, envie este arquivo e config/lab3d_erro.log.")
    report_text = "\n".join(lines)
    try:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(report_text, encoding="utf-8")
        print(f"Relatório salvo em: {REPORT}")
    except Exception as exc:
        print(f"Não foi possível salvar o relatório: {exc}")
    print(report_text)
    return 1 if fail_count else 0


if __name__ == "__main__":
    raise SystemExit(main())
