"""Abre a interface da mesa projetada sem depender do comando de voz do JARVIS.

Uso: python abrir_mesa.py
"""
from __future__ import annotations

import sys
import traceback


def main() -> int:
    try:
        from PyQt6.QtWidgets import QApplication, QMessageBox
        from core.tabletop.window import TabletopWindow

        app = QApplication.instance() or QApplication(sys.argv)
        app.setApplicationName("JARVIS Mesa Interativa")
        window = TabletopWindow()
        window.show()
        return app.exec()
    except Exception as exc:
        detail = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        print("\n[FALHA AO ABRIR A MESA DO JARVIS]\n" + detail, file=sys.stderr)
        try:
            from PyQt6.QtWidgets import QApplication, QMessageBox
            app = QApplication.instance() or QApplication(sys.argv)
            QMessageBox.critical(None, "JARVIS — erro ao abrir a mesa", f"{type(exc).__name__}: {exc}\n\nVeja o erro completo no CMD.")
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
