"""Cabeça do JARVIS em miniatura, no canto da simulação 3D.

Usa o MESMO avatar do HUD principal (o HudCanvas continua animando a boca e o olhar, mesmo fora da tela),
então a cabeça pequena fala, pensa e escuta em sincronia com a voz. Sem botões, sem mouse.
"""
from __future__ import annotations

import math
import time

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QRadialGradient
from PyQt6.QtWidgets import QWidget

DEFAULT_COLORS = {"pri": "#00d4ff", "acc": "#ffb347", "acc2": "#c58bff", "green": "#39d98a", "muted": "#ff4d6d",
                  "bg": "#01080d"}


class LabHead(QWidget):
    W, H = 168, 196

    def __init__(self, hud, colors: dict | None = None, parent=None):
        super().__init__(parent)
        self.hud = hud
        self.col = {**DEFAULT_COLORS, **(colors or {})}
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(self.W, self.H)
        self._t0 = time.monotonic()
        self._tmr = QTimer(self)
        self._tmr.setInterval(33)
        self._tmr.timeout.connect(self._maybe_update)
        self._tmr.start()

    def _maybe_update(self) -> None:
        if self.isVisible():
            self.update()

    def _tone(self) -> tuple[QColor, QColor]:
        h, c = self.hud, self.col
        if getattr(h, "muted", False):
            m = QColor(c["muted"])
            return m, m
        main = QColor(c["pri"])
        if getattr(h, "speaking", False):
            return main, QColor(c["acc"])
        st = getattr(h, "state", "")
        if st in ("THINKING", "PROCESSING"):
            return main, QColor(c["acc2"])
        if st == "LISTENING":
            return main, QColor(c["green"])
        return main, QColor(c["pri"])

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            W, H = self.W, self.H
            main, acc = self._tone()
            # moldura holográfica translúcida
            g = QLinearGradient(0, 0, 0, H)
            g.setColorAt(0.0, QColor(0, 26, 40, 150))
            g.setColorAt(1.0, QColor(0, 8, 14, 120))
            p.setPen(QPen(QColor(main.red(), main.green(), main.blue(), 110), 1.2))
            p.setBrush(QBrush(g))
            p.drawRoundedRect(QRectF(1, 1, W - 2, H - 2), 10, 10)
            # cantoneiras
            p.setPen(QPen(QColor(main.red(), main.green(), main.blue(), 220), 2.0))
            L = 14
            for (x, y, sx, sy) in ((4, 4, 1, 1), (W - 4, 4, -1, 1), (4, H - 4, 1, -1), (W - 4, H - 4, -1, -1)):
                p.drawLine(QPointF(x, y), QPointF(x + sx * L, y))
                p.drawLine(QPointF(x, y), QPointF(x, y + sy * L))

            av = getattr(self.hud, "_avatar", None)
            drawn = False
            if av is not None and getattr(self.hud, "hud_style", "face") == "face":
                try:
                    band_h = H - 30
                    r = min(W * 0.36, band_h / (av.SPAN + 0.08))
                    cy = 10 + (band_h - av.SPAN * r) / 2.0 + r
                    p.save()
                    p.setClipRect(QRectF(2, 2, W - 4, H - 4))
                    av.paint(p, W / 2.0, cy, r, main, acc, QColor(self.col["bg"]))
                    p.restore()
                    drawn = True
                except Exception:
                    drawn = False
            if not drawn:
                self._orb(p, W / 2.0, (H - 22) / 2.0 + 4, main, acc)

            # rótulo de estado (só texto, nada clicável)
            st = "MUDO" if getattr(self.hud, "muted", False) else \
                ("FALANDO" if getattr(self.hud, "speaking", False) else
                 {"THINKING": "PENSANDO", "PROCESSING": "PROCESSANDO", "LISTENING": "OUVINDO"}.get(
                     getattr(self.hud, "state", ""), "EM ESPERA"))
            p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
            p.setPen(QColor(acc.red(), acc.green(), acc.blue(), 230))
            p.drawText(QRectF(0, H - 24, W, 18), Qt.AlignmentFlag.AlignCenter, f"J.A.R.V.I.S · {st}")
        finally:
            p.end()

    def _orb(self, p: QPainter, cx: float, cy: float, main: QColor, acc: QColor) -> None:
        t = time.monotonic() - self._t0
        sp = bool(getattr(self.hud, "speaking", False))
        r = 30 + (6 * math.sin(t * 9) if sp else 2 * math.sin(t * 2))
        g = QRadialGradient(cx, cy, r * 2.2)
        g.setColorAt(0.0, QColor(main.red(), main.green(), main.blue(), 150))
        g.setColorAt(1.0, QColor(main.red(), main.green(), main.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), r * 2.2, r * 2.2)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(main, 2))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setPen(QPen(acc, 1.5))
        p.drawEllipse(QPointF(cx, cy), r * 0.6, r * 0.6)
