"""
Notificação lateral (toast) do WhatsApp no estilo do HUD.

init_toast() precisa ser chamado UMA vez, na thread principal, depois que o
QApplication existe (main.py faz isso). show_toast() pode ser chamado de
qualquer thread.
"""
from __future__ import annotations

from PyQt6.QtCore import QObject, QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QGuiApplication
from PyQt6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

_bus: "_Bus | None" = None


class _Toast(QWidget):
    def __init__(self, title: str, text: str, accent: str):
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setFixedWidth(330)
        self.setStyleSheet(
            f"QWidget{{background:#07131f;border:1px solid {accent};border-left:4px solid {accent};}}"
            "QLabel{border:none;background:transparent;}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 9, 12, 10)
        lay.setSpacing(3)
        t = QLabel(title)
        t.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        t.setStyleSheet(f"color:{accent};")
        b = QLabel(text)
        b.setWordWrap(True)
        b.setFont(QFont("Segoe UI", 10))
        b.setStyleSheet("color:#d7f3ff;")
        lay.addWidget(t)
        lay.addWidget(b)
        self.adjustSize()

    def mousePressEvent(self, _e):  # clicar dispensa
        self.close()


class _Bus(QObject):
    _sig = pyqtSignal(str, str, str)
    _call_sig = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._sig.connect(self._show)     # fila entre threads automática
        self._call_sig.connect(self._show_call)
        self._ativos: list[_Toast] = []
        self._call: "_Toast | None" = None

    def _show_call(self, text: str):
        """Selo fixo no canto inferior direito; texto vazio = esconde."""
        if self._call is not None:
            self._call.close()
            self._call = None
        if not text:
            return
        t = _Toast("📞 Em ligação", text[:120], "#25d366")
        scr = QGuiApplication.primaryScreen()
        if scr is not None:
            g = scr.availableGeometry()
            t.move(QPoint(g.right() - t.width() - 14, g.bottom() - t.height() - 14))
        t.show()
        self._call = t

    def _show(self, title: str, text: str, accent: str):
        t = _Toast(title, text[:220], accent)
        self._ativos = [x for x in self._ativos if x.isVisible()]
        self._ativos.append(t)
        self._reposicionar()
        t.show()
        QTimer.singleShot(9000, t.close)
        QTimer.singleShot(9200, self._reposicionar)

    def _reposicionar(self):
        scr = QGuiApplication.primaryScreen()
        if scr is None:
            return
        g = scr.availableGeometry()
        y = g.top() + 90
        for t in self._ativos[-4:]:
            if not t.isVisible() and t is not self._ativos[-1]:
                continue
            t.move(QPoint(g.right() - t.width() - 14, y))
            y += t.height() + 8


def init_toast() -> None:
    global _bus
    if _bus is None and QApplication.instance() is not None:
        _bus = _Bus()


def show_toast(title: str, text: str, accent: str = "#25d366") -> bool:
    """Devolve False se a notificação ainda não foi inicializada."""
    if _bus is None:
        return False
    _bus._sig.emit(str(title), str(text), str(accent))
    return True


def show_call(text: str) -> bool:
    """Selo 'em ligação com ...' que fica na tela até hide_call()."""
    if _bus is None:
        return False
    _bus._call_sig.emit(str(text))
    return True


def hide_call() -> None:
    if _bus is not None:
        _bus._call_sig.emit("")
