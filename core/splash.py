"""
Tela de inicialização do JARVIS.

Roda em um PROCESSO SEPARADO: os imports pesados do main.py (Qt, Gemini,
sounddevice...) bloqueiam a thread principal por vários segundos, e uma
splash dentro do mesmo processo ficaria congelada. Em processo próprio ela
anima de forma fluida desde o primeiro instante.

Uso (no main.py):
    from core import splash
    splash.launch()                       # abre a tela imediatamente
    splash.progress(35, "Carregando...")  # opcional: avança a barra/mensagem
    splash.finish()                       # fecha com fade-out

Comunicação: um arquivo JSON temporário. A splash lê o arquivo a cada 100 ms.
Ela se fecha sozinha se o JARVIS morrer ou se passar de 90 segundos.

Para desligar sem mexer no código: "splash_enabled": false em
config/api_keys.json.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_STATE: dict = {"file": None, "proc": None}

# Mensagens exibidas conforme a barra avança: (porcentagem mínima, texto)
STAGES = [
    (0,  "Iniciando núcleo do sistema"),
    (12, "Carregando módulos de voz"),
    (30, "Calibrando reconhecimento de fala"),
    (48, "Sincronizando memória"),
    (64, "Montando interface holográfica"),
    (80, "Estabelecendo conexões"),
    (94, "Todos os sistemas online"),
]


# ══════════════════════════════════════════════════════════════════════════════
#  Lado do JARVIS (processo principal)
# ══════════════════════════════════════════════════════════════════════════════
def _enabled() -> bool:
    if getattr(sys, "frozen", False):      # executável empacotado: sem splash
        return False
    try:
        cfg = json.loads((Path(__file__).resolve().parent.parent / "config" /
                          "api_keys.json").read_text(encoding="utf-8"))
        return bool(cfg.get("splash_enabled", True))
    except Exception:
        return True


def _write(data: dict) -> None:
    path = _STATE.get("file")
    if not path:
        return
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except Exception:
        pass


def launch() -> None:
    """Abre a splash. Nunca levanta exceção: se falhar, o JARVIS abre normal."""
    if _STATE["proc"] is not None or not _enabled():
        return
    try:
        fd, path = tempfile.mkstemp(prefix="jarvis_splash_", suffix=".json")
        os.close(fd)
        _STATE["file"] = path
        _write({"pct": 3, "msg": STAGES[0][1], "done": False})
        _STATE["proc"] = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), path, str(os.getpid())],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True,
        )
    except Exception as e:
        print(f"[Splash] não foi possível abrir: {e}")
        _STATE["proc"] = None


def progress(pct: float, msg: str | None = None) -> None:
    if _STATE["proc"] is None:
        return
    data = {"pct": max(0, min(99, float(pct))), "done": False}
    if msg:
        data["msg"] = msg
    _write(data)


def finish() -> None:
    """Completa a barra, faz o fade-out e fecha a splash."""
    if _STATE["proc"] is None:
        return
    _write({"pct": 100, "msg": "Todos os sistemas online", "done": True})
    _STATE["proc"] = None


# ══════════════════════════════════════════════════════════════════════════════
#  Lado da splash (processo filho) — só carrega Qt aqui
# ══════════════════════════════════════════════════════════════════════════════
def _run(state_file: str, parent_pid: int, frames_dir: str | None = None) -> int:
    from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
    from PyQt6.QtGui import (QColor, QFont, QGuiApplication, QLinearGradient,
                             QPainter, QPen, QRadialGradient)
    from PyQt6.QtWidgets import QApplication, QWidget

    PRI = QColor("#00d4ff")
    PRI_DIM = QColor("#007a99")
    BG = QColor("#00060a")
    TEXT = QColor("#8ffcff")
    TEXT_DIM = QColor("#3a8a9a")

    def alpha(c: QColor, a: float) -> QColor:
        c = QColor(c)
        c.setAlphaF(max(0.0, min(1.0, a)))
        return c

    def pid_alive(pid: int) -> bool:
        try:
            if sys.platform == "win32":
                import ctypes
                h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
                if not h:
                    return False
                code = ctypes.c_ulong()
                ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
                ctypes.windll.kernel32.CloseHandle(h)
                return code.value == 259          # STILL_ACTIVE
            os.kill(pid, 0)
            return True
        except Exception:
            return False

    class Splash(QWidget):
        W, H = 640, 400

        def __init__(self):
            super().__init__()
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint |
                                Qt.WindowType.WindowStaysOnTopHint |
                                Qt.WindowType.Tool)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setFixedSize(self.W, self.H)
            scr = QGuiApplication.primaryScreen().availableGeometry()
            self.move(scr.center().x() - self.W // 2, scr.center().y() - self.H // 2)

            self.t0 = time.time()
            self.target = 3.0          # alvo informado pelo JARVIS
            self.shown = 0.0           # valor exibido (suaviza)
            self.msg = STAGES[0][1]
            self.done = False
            self.done_at = 0.0
            self.opacity = 0.0
            self.frame_i = 0

            self.timer = QTimer(self)
            self.timer.timeout.connect(self.tick)
            self.timer.start(16)
            self._last_poll = 0.0

        # ── estado ───────────────────────────────────────────────────────────
        def poll(self):
            try:
                with open(state_file, "r", encoding="utf-8") as f:
                    d = json.load(f)
                self.target = max(self.target, float(d.get("pct", 0)))
                if d.get("msg"):
                    self.msg = d["msg"]
                if d.get("done") and not self.done:
                    self.done = True
                    self.done_at = time.time()
            except Exception:
                pass

        def tick(self):
            now = time.time()
            if now - self._last_poll > 0.1:
                self._last_poll = now
                self.poll()
                if not frames_dir and (not pid_alive(parent_pid) or now - self.t0 > 90):
                    self.finish_and_quit()
                    return

            # Barra: anda sempre um pouquinho (parece viva) mas nunca passa
            # do alvo real, e corre até 100 quando o JARVIS terminou.
            creep = min(self.target + 4.0, 94.0) if not self.done else 100.0
            goal = creep if not self.done else 100.0
            speed = 0.06 if not self.done else 0.18
            self.shown += (goal - self.shown) * speed
            if not self.done:
                self.shown = min(self.shown, self.target + 4.0)

            # Mensagem de acordo com a barra, se o JARVIS não mandou uma própria
            for p, txt in STAGES:
                if self.shown >= p and not self.done and self.msg in [s[1] for s in STAGES]:
                    self.msg = txt

            # Fade-in no começo, fade-out ao terminar
            if self.done and self.shown > 99.0:
                self.opacity -= 0.06
                if self.opacity <= 0.0:
                    self.finish_and_quit()
                    return
            else:
                self.opacity = min(1.0, self.opacity + 0.08)
            self.setWindowOpacity(max(0.0, self.opacity))
            self.update()

        def finish_and_quit(self):
            self.timer.stop()
            try:
                os.remove(state_file)
            except Exception:
                pass
            QApplication.quit()

        # ── desenho ──────────────────────────────────────────────────────────
        def paintEvent(self, _):
            t = time.time() - self.t0
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            w, h = self.W, self.H

            # Fundo com cantos cortados (estilo HUD)
            cut = 22
            path = [QPointF(cut, 0), QPointF(w - cut, 0), QPointF(w, cut),
                    QPointF(w, h - cut), QPointF(w - cut, h), QPointF(cut, h),
                    QPointF(0, h - cut), QPointF(0, cut)]
            from PyQt6.QtGui import QPainterPath, QPolygonF
            bg = QPainterPath()
            bg.addPolygon(QPolygonF(path + [path[0]]))
            grad = QRadialGradient(QPointF(w / 2, h * 0.42), w * 0.7)
            grad.setColorAt(0.0, QColor("#021a26"))
            grad.setColorAt(1.0, BG)
            p.fillPath(bg, grad)
            p.setPen(QPen(alpha(PRI, 0.55), 1.4))
            p.drawPath(bg)

            # Grade tênue
            p.setPen(QPen(alpha(PRI, 0.045), 1))
            for x in range(0, w, 32):
                p.drawLine(x, 0, x, h)
            for y in range(0, h, 32):
                p.drawLine(0, y, w, y)

            # Marcadores de canto
            p.setPen(QPen(alpha(PRI, 0.9), 2))
            L = 26
            m = 14
            for (cx, cy, dx, dy) in ((m, m, 1, 1), (w - m, m, -1, 1),
                                     (m, h - m, 1, -1), (w - m, h - m, -1, -1)):
                p.drawLine(cx, cy, cx + dx * L, cy)
                p.drawLine(cx, cy, cx, cy + dy * L)

            # ── Reator central ───────────────────────────────────────────────
            cx, cy = w / 2, 132
            R = 66
            glow = QRadialGradient(QPointF(cx, cy), R * 1.8)
            pulse = 0.55 + 0.25 * math.sin(t * 2.2)
            glow.setColorAt(0.0, alpha(PRI, 0.28 * pulse))
            glow.setColorAt(0.55, alpha(PRI, 0.08))
            glow.setColorAt(1.0, alpha(PRI, 0.0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QPointF(cx, cy), R * 1.8, R * 1.8)

            def arc_ring(radius, width, span_deg, gaps, speed, color, a=1.0):
                p.setPen(QPen(alpha(color, a), width, Qt.PenStyle.SolidLine,
                              Qt.PenCapStyle.FlatCap))
                rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
                base = (t * speed) % 360
                step = 360 / gaps
                for i in range(gaps):
                    start = base + i * step
                    p.drawArc(rect, int(-start * 16), int(-span_deg * 16))

            arc_ring(R + 26, 2.0, 38, 4, 40, PRI_DIM, 0.8)
            arc_ring(R + 14, 3.0, 62, 3, -75, PRI, 0.95)
            arc_ring(R + 2, 1.6, 20, 12, 110, PRI, 0.7)
            arc_ring(R - 14, 2.4, 80, 2, -140, PRI, 0.9)

            # Marcas de régua girando
            p.save()
            p.translate(cx, cy)
            p.rotate(t * 18)
            p.setPen(QPen(alpha(PRI, 0.55), 1))
            for i in range(60):
                p.rotate(6)
                ln = 7 if i % 5 == 0 else 3
                p.drawLine(QPointF(R + 34, 0), QPointF(R + 34 + ln, 0))
            p.restore()

            # Núcleo
            core = QRadialGradient(QPointF(cx, cy), R * 0.5)
            core.setColorAt(0.0, QColor("#d8f8ff"))
            core.setColorAt(0.35, alpha(PRI, 0.95))
            core.setColorAt(1.0, alpha(PRI, 0.0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(core)
            r2 = R * 0.46 * (0.94 + 0.06 * math.sin(t * 3.0))
            p.drawEllipse(QPointF(cx, cy), r2, r2)

            # ── Título ───────────────────────────────────────────────────────
            f = QFont("Segoe UI", 30, QFont.Weight.Light)
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 14)
            p.setFont(f)
            p.setPen(TEXT)
            p.drawText(QRectF(0, 240, w, 46), Qt.AlignmentFlag.AlignCenter, "J.A.R.V.I.S")

            f2 = QFont("Segoe UI", 8)
            f2.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 4)
            p.setFont(f2)
            p.setPen(TEXT_DIM)
            p.drawText(QRectF(0, 286, w, 18), Qt.AlignmentFlag.AlignCenter,
                       "ASSISTENTE VIRTUAL INTELIGENTE")

            # ── Barra de progresso ───────────────────────────────────────────
            bx, bw, by, bh = 90, w - 180, 326, 6
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(alpha(PRI, 0.12))
            p.drawRoundedRect(QRectF(bx, by, bw, bh), 3, 3)
            fill = bw * (self.shown / 100.0)
            if fill > 1:
                g = QLinearGradient(bx, 0, bx + bw, 0)
                g.setColorAt(0.0, PRI_DIM)
                g.setColorAt(1.0, PRI)
                p.setBrush(g)
                p.drawRoundedRect(QRectF(bx, by, fill, bh), 3, 3)
                # brilho correndo na ponta
                sx = bx + fill
                sg = QRadialGradient(QPointF(sx, by + bh / 2), 18)
                sg.setColorAt(0.0, alpha(QColor("#d8f8ff"), 0.9))
                sg.setColorAt(1.0, alpha(PRI, 0.0))
                p.setBrush(sg)
                p.drawEllipse(QPointF(sx, by + bh / 2), 18, 10)

            # Mensagem + porcentagem
            f3 = QFont("Consolas", 9)
            p.setFont(f3)
            p.setPen(alpha(TEXT, 0.9))
            dots = "." * (int(t * 2.5) % 4)
            p.drawText(QRectF(bx, by + 14, bw - 60, 20),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"> {self.msg}{'' if self.done else dots}")
            p.setPen(PRI)
            p.drawText(QRectF(bx + bw - 60, by + 14, 60, 20),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{int(self.shown):d}%")
            p.end()

            if frames_dir:                         # modo de teste: salva quadros
                self.frame_i += 1
                if self.frame_i in (20, 70, 140):
                    self.grab().save(os.path.join(frames_dir, f"frame_{self.frame_i}.png"))

    app = QApplication(sys.argv[:1])
    w = Splash()
    w.show()
    return app.exec()


if __name__ == "__main__":
    # python core/splash.py <state_file> <parent_pid> [frames_dir]
    sf = sys.argv[1]
    pp = int(sys.argv[2])
    fd = sys.argv[3] if len(sys.argv) > 3 else None
    sys.exit(_run(sf, pp, fd))
