"""Janela do JARVIS 3D LAB (PyQt6): canvas holográfico, lixeira interativa e painel.

O que é desenhado vem da Display do render.py (a mesma que os testes verificam). Aqui só
há pintura e widgets. Visual metálico monocromático do JARVIS, com superfícies brancas e contornos luminosos.
"""
from __future__ import annotations

import math
import sys
import threading
import time

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import (QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPolygonF,
                         QRadialGradient)
from PyQt6.QtWidgets import QApplication, QVBoxLayout, QWidget

from . import render

CYAN = (232, 238, 246)
STYLE = "QWidget { background:qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #050607, stop:0.48 #15191f, stop:1 #030405); color:#d8dee8; font-family:Consolas,'Segoe UI'; font-size:12px; }"


# ── ponte para a thread da interface ────────────────────────────────────────
class _Bridge(QObject):
    _sig = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        # O sinal só é conectado DEPOIS de a ponte morar na thread da interface (ver bridge()).
        # Conectar antes, numa thread de trabalho, deixa o slot preso nessa thread, que não tem
        # loop de eventos: o pedido nunca era entregue e dava "a interface não respondeu a tempo".
        self._ready = False

    def _connect(self):
        if not self._ready:
            self._sig.connect(self._run, Qt.ConnectionType.QueuedConnection)
            self._ready = True

    def _run(self, job):
        try:
            job["res"] = job["fn"]()
        except Exception as e:                       # devolve o erro a quem chamou
            job["err"] = e
        finally:
            job["ev"].set()

    def call(self, fn, timeout: float = 15.0):
        app = QApplication.instance()
        if app is None or QThread.currentThread() == app.thread():
            return fn()
        job = {"fn": fn, "ev": threading.Event()}
        self._sig.emit(job)
        if not job["ev"].wait(timeout):
            raise TimeoutError("a interface do JARVIS não respondeu a tempo")
        if "err" in job:
            raise job["err"]
        return job.get("res")


_bridge: _Bridge | None = None
_bridge_lock = threading.Lock()


def bridge() -> _Bridge:
    global _bridge
    with _bridge_lock:
        if _bridge is None:
            b = _Bridge()
            app = QApplication.instance()
            if app is not None and QThread.currentThread() != app.thread():
                b.moveToThread(app.thread())
            b._connect()
            _bridge = b
        return _bridge


def _beep(kind: str) -> None:
    freq = {"select": 880, "drop": 620, "delete": 330}.get(kind, 700)
    dur = 140 if kind == "delete" else 45

    def go():
        try:
            if sys.platform == "win32":
                import winsound
                winsound.Beep(freq, dur)
            else:
                QApplication.beep()
        except Exception:
            pass
    threading.Thread(target=go, daemon=True).start()


# ── canvas ──────────────────────────────────────────────────────────────────
class SceneCanvas(QWidget):
    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.s = session
        self.quality = 2
        self.D = None
        self.show_labels = False
        self._ms: list[float] = []
        self._qa = 0
        self._pen: dict = {}
        self._brush: dict = {}
        self.setMinimumSize(400, 300)
        self.fps = 0.0
        self._t_fps = time.perf_counter()
        self._n_fps = 0
        self._stars: list = []
        self._toast = ("", 0.0)
        self.display = False        # True = modo apresentação (esconde estrelas e HUD); padrão: mostra tudo

    def toast(self, text: str) -> None:
        """Aviso curto na parte de baixo (some sozinho). Sem botões: tudo é por voz."""
        self._toast = (str(text or ""), time.monotonic())

    # quadro de simulação ----------------------------------------------------
    def render_frame(self, active: bool) -> None:
        s = self.s
        if s.scene is None or s.ctl is None:
            return
        W, H = max(2, self.width()), max(2, self.height())
        ctl = s.ctl
        if active:
            ctl.set_size(W, H)
        t0 = time.perf_counter()
        self.D = render.build(s.scene, s.cam, W, H, self.quality, ctl.warn_ids if active else (),
                              ctl.hover_id if active else None, self.show_labels)
        if active:
            ctl.set_display(self.D)
        self._adapt((time.perf_counter() - t0) * 1000)
        self.update()

    def _adapt(self, build_ms: float) -> None:
        """Controle de qualidade: reduz detalhes se o quadro estiver pesado, recupera se sobrar folga."""
        self._ms.append(build_ms + getattr(self, "_paint_ms", 0.0))
        if len(self._ms) < 30:
            return
        avg = sum(self._ms) / len(self._ms)
        self._ms.clear()
        if avg > 30 and self.quality > 0:
            self.quality -= 1
            self._qa = 0
        elif avg < 11 and self.quality < 2:
            self._qa += 1
            if self._qa >= 4:
                self.quality += 1
                self._qa = 0
        else:
            self._qa = 0

    # pintura ----------------------------------------------------------------
    def _pen_for(self, r, g, b, a, w):
        k = (r >> 2, g >> 2, b >> 2, a >> 3, round(w, 1))
        p = self._pen.get(k)
        if p is None:
            p = QPen(QColor(r, g, b, a), w)
            p.setCosmetic(True)
            if len(self._pen) > 600:
                self._pen.clear()
            self._pen[k] = p
        return p

    def _brush_for(self, r, g, b, a):
        k = (r >> 2, g >> 2, b >> 2, a >> 3)
        br = self._brush.get(k)
        if br is None:
            br = QBrush(QColor(r, g, b, a))
            if len(self._brush) > 600:
                self._brush.clear()
            self._brush[k] = br
        return br

    def paintEvent(self, _ev) -> None:
        t0 = time.perf_counter()
        p = QPainter(self)
        try:
            W, H = self.width(), self.height()
            p.fillRect(0, 0, W, H, QColor(3, 4, 6))
            p.setRenderHint(QPainter.RenderHint.Antialiasing, self.quality >= 1)
            g = QLinearGradient(0, 0, 0, H)
            g.setColorAt(0.0, QColor(12, 14, 18))
            g.setColorAt(1.0, QColor(3, 4, 6))
            p.fillRect(QRectF(0, 0, W, H), QBrush(g))
            if not self.display:
                self._paint_stars(p, W, H)
            D = self.D
            if D is not None and self.s.ctl is not None:
                self._paint_scene(p, D)
                self._paint_overlay(p, W, H)
        finally:
            p.end()
        self._paint_ms = (time.perf_counter() - t0) * 1000
        self._n_fps += 1
        now = time.perf_counter()
        if now - self._t_fps >= 1.0:
            self.fps, self._t_fps, self._n_fps = self._n_fps / (now - self._t_fps), now, 0

    def _paint_scene(self, p: QPainter, D) -> None:
        p.setBrush(Qt.BrushStyle.NoBrush)
        for (x0, y0, x1, y1, ax) in D.grid:
            p.setPen(self._pen_for(190, 200, 214, 52 if ax else 24, 1.0))
            p.drawLine(QPointF(x0, y0), QPointF(x1, y1))
        p.setPen(Qt.PenStyle.NoPen)
        for (cx, cy, rx, ry, a) in D.shadows:
            p.setBrush(self._brush_for(0, 0, 0, int(255 * a)))
            p.drawEllipse(QPointF(cx, cy), rx, ry)
        polys = D.poly.tolist()
        fills, edges, ews = D.fill.tolist(), D.edge.tolist(), D.ew.tolist()
        for i in range(len(polys)):
            f, e = fills[i], edges[i]
            p.setBrush(self._brush_for(f[0], f[1], f[2], f[3]) if f[3] > 2 else Qt.BrushStyle.NoBrush)
            p.setPen(self._pen_for(e[0], e[1], e[2], e[3], ews[i]))
            p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in polys[i]]))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for (pts, col, w, closed) in D.lines:
            if len(pts) >= 2:
                p.setPen(self._pen_for(col[0], col[1], col[2], col[3], w))
                poly = QPolygonF([QPointF(float(x), float(y)) for x, y in pts])
                p.drawPolygon(poly) if closed else p.drawPolyline(poly)
        for (pts, w, col) in D.points:
            pen = QPen(QColor(*col), max(1.0, w))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.drawPoints(QPolygonF([QPointF(float(x), float(y)) for x, y in pts]))
        for (x0, y0, x1, y1, c) in D.brackets:
            L = max(8.0, min(22.0, (x1 - x0) * 0.25, (y1 - y0) * 0.25))
            p.setPen(self._pen_for(c[0], c[1], c[2], 255, 2.0))
            for (ax, ay, sx, sy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
                p.drawLine(QPointF(ax, ay), QPointF(ax + sx * L, ay))
                p.drawLine(QPointF(ax, ay), QPointF(ax, ay + sy * L))
        p.setFont(QFont("Consolas", 9))
        for (txt, x, y, c) in D.labels:
            p.setPen(QColor(c[0], c[1], c[2], 235))
            p.drawText(QPointF(x - 3.4 * len(txt), y), txt)

    def _paint_overlay(self, p: QPainter, W: int, H: int) -> None:
        ctl = self.s.ctl
        self._paint_trash(p, ctl)
        now = time.monotonic()
        tx, ty = ctl.trash.center
        for g in ctl.ghosts:                                   # animação de descarte
            f = min(1.0, (now - g["t0"]) / 0.6)
            ease = f * f
            cx = g["cx"] + (tx - g["cx"]) * ease
            cy = g["cy"] + (ty - g["cy"]) * ease
            r = max(2.0, g["r"] * (1 - ease))
            c = g["cor"]
            p.setBrush(QBrush(QColor(c[0], c[1], c[2], int(120 * (1 - f)))))
            p.setPen(QPen(QColor(255, 255, 255, int(220 * (1 - f))), 1.5))
            p.drawEllipse(QPointF(cx, cy), r, r)
            for k in range(8):
                a = k * math.pi / 4 + f * 3
                p.drawLine(QPointF(cx + math.cos(a) * r * 1.2, cy + math.sin(a) * r * 1.2),
                           QPointF(cx + math.cos(a) * (r * 1.2 + 8 * (1 - f)), cy + math.sin(a) * (r * 1.2 + 8 * (1 - f))))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if ctl.gestures_on:                                    # indicadores de rastreamento
            for slot, tr in ctl.engine.tracks.items():
                pts = ctl.skel.get(slot)
                if pts is not None:
                    p.setPen(QPen(QColor(245, 248, 255, 90 if not tr.pinched else 150), 1.2))
                    for x, y in pts:
                        p.drawEllipse(QPointF(float(x), float(y)), 1.6, 1.6)
                    p.drawLine(QPointF(*map(float, pts[4])), QPointF(*map(float, pts[8])))
                ptr = ctl.ptr_s.get(slot)
                if ptr is not None:
                    # Retículo ciano de alto contraste: desenhado na própria janela,
                    # usando as mesmas coordenadas do canvas que recebe os objetos 3D.
                    x, y = float(ptr[0]), float(ptr[1])
                    col = QColor(70, 225, 255, 255) if tr.pinched else QColor(95, 205, 255, 235)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(QColor(0, 0, 0, 210), 5.0))
                    p.drawEllipse(QPointF(x, y), 13, 13)
                    p.setPen(QPen(col, 2.8))
                    p.drawEllipse(QPointF(x, y), 11 if tr.pinched else 15, 11 if tr.pinched else 15)
                    p.drawLine(QPointF(x - 22, y), QPointF(x - 7, y))
                    p.drawLine(QPointF(x + 7, y), QPointF(x + 22, y))
                    p.drawLine(QPointF(x, y - 22), QPointF(x, y - 7))
                    p.drawLine(QPointF(x, y + 7), QPointF(x, y + 22))
                    if tr.pinched:
                        p.setBrush(QBrush(QColor(70, 225, 255, 105)))
                        p.drawEllipse(QPointF(x, y), 4.5, 4.5)
                        p.setBrush(Qt.BrushStyle.NoBrush)
            # O toque aparece como uma onda luminosa na interface, exatamente no ponto clicado.
            for pulse in ctl.click_pulses:
                age = max(0.0, now - pulse["t"])
                f = min(1.0, age / 0.55)
                radius = 8.0 + 52.0 * f
                alpha = int(235 * (1.0 - f))
                x, y = pulse["x"], pulse["y"]
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(65, 225, 255, alpha), 3.0 - 1.5 * f))
                p.drawEllipse(QPointF(x, y), radius, radius)
                p.setPen(QPen(QColor(225, 250, 255, alpha), 1.2))
                p.drawEllipse(QPointF(x, y), max(2.0, radius * 0.42), max(2.0, radius * 0.42))
        if not self.display:
            self._paint_hud(p, W, H, ctl)

    def _paint_stars(self, p: QPainter, W: int, H: int) -> None:
        if not self._stars:
            import random
            rnd = random.Random(11)
            self._stars = [(rnd.random(), rnd.random(), rnd.choice((1.0, 1.0, 1.4, 1.8)), rnd.randint(40, 150))
                           for _ in range(150)]
        t = time.monotonic()
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i, (fx, fy, sz, al) in enumerate(self._stars):
            tw = 0.75 + 0.25 * math.sin(t * 1.3 + i)
            p.setPen(QPen(QColor(235, 240, 248, int(al * tw)), sz))
            p.drawPoint(QPointF(fx * W, fy * H))

    def _paint_hud(self, p: QPainter, W: int, H: int, ctl) -> None:
        sc = self.s.scene
        # cantoneiras da moldura
        p.setPen(QPen(QColor(235, 242, 250, 150), 1.6))
        L, m = 24, 10
        for (x, y, sx, sy) in ((m, m, 1, 1), (W - m, m, -1, 1), (m, H - m, 1, -1), (W - m, H - m, -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + sx * L, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + sy * L))
        # Identidade visual única do HUD: aparece em TODAS as simulações,
        # independentemente do tema, gerador ou modelo 3D carregado.
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.setPen(QPen(QColor(205, 215, 228, 125), 1.0))
        panel = QRectF(max(26, W - 236), 18, 210, 34)
        p.setBrush(QBrush(QColor(4, 16, 24, 185)))
        p.drawRoundedRect(panel, 5, 5)
        p.setPen(QColor(242, 246, 252, 230))
        p.drawText(QRectF(panel.x() + 10, panel.y() + 4, panel.width() - 20, 12),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), "J.A.R.V.I.S  /  3D LAB")
        p.setFont(QFont("Consolas", 7))
        p.setPen(QColor(225, 233, 244, 210))
        p.drawText(QRectF(panel.x() + 10, panel.y() + 17, panel.width() - 20, 11),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), "METAL HUD  ·  HOLOGRAPHIC DISPLAY")
        # título
        f = QFont("Consolas", 13, QFont.Weight.Bold)
        p.setFont(f)
        p.setPen(QColor(248, 250, 255, 245))
        title = "◈  " + sc.nome.upper()
        p.drawText(QPointF(26, 38), title)
        tw = p.fontMetrics().horizontalAdvance(title)
        g = QLinearGradient(26, 0, 26 + tw + 60, 0)
        g.setColorAt(0.0, QColor(220, 228, 238, 210))
        g.setColorAt(1.0, QColor(220, 228, 238, 0))
        p.setPen(QPen(QBrush(g), 1.4))
        p.drawLine(QPointF(26, 46), QPointF(26 + tw + 60, 46))
        y = 64
        if sc.aproximada:
            p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
            p.setPen(QColor(245, 248, 255, 230))
            p.drawText(QPointF(26, y), "REPRESENTAÇÃO APROXIMADA")
            y += 8
        if sc.nota:
            p.setFont(QFont("Consolas", 8))
            p.setPen(QColor(205, 215, 228, 200))
            p.drawText(QRectF(26, y, min(W * 0.42, 460), 70), int(Qt.TextFlag.TextWordWrap), sc.nota)
        # estado embaixo à esquerda
        st = ctl.status()
        on = st["gestos"]
        p.setFont(QFont("Consolas", 9))
        p.setPen(QColor(255, 255, 255, 230) if on else QColor(185, 195, 208, 200))
        txt = (f"{'●' if on else '○'} GESTOS {'ATIVOS' if on else 'DESLIGADOS'}"
               + (f" · MÃOS {st['maos']}" if on else "") + f"  ·  MODO {ctl.mode.upper()}")
        if st["selecionados"]:
            txt += "  ·  SELECIONADO: " + ", ".join(st["selecionados"])[:60]
        p.drawText(QPointF(26, H - 24), txt)
        # aviso temporário (resultado de comandos)
        msg, t0 = self._toast
        age = time.monotonic() - t0
        if msg and age < 6.0:
            a = 1.0 if age < 5.0 else max(0.0, 6.0 - age)
            p.setFont(QFont("Consolas", 10))
            w = min(W * 0.7, p.fontMetrics().horizontalAdvance(msg) + 36)
            r = QRectF((W - w) / 2, H - 78, w, 30)
            p.setPen(QPen(QColor(235, 242, 250, int(120 * a)), 1.0))
            p.setBrush(QBrush(QColor(10, 12, 16, int(190 * a))))
            p.drawRoundedRect(r, 8, 8)
            p.setPen(QColor(248, 250, 255, int(240 * a)))
            p.drawText(r, int(Qt.AlignmentFlag.AlignCenter), msg[:140])
            p.setBrush(Qt.BrushStyle.NoBrush)

    def _paint_trash(self, p: QPainter, ctl) -> None:
        """Lixeira em 3D de verdade: cilindro cônico girando devagar, com a tampa abrindo na dobradiça."""
        tz = ctl.trash
        x, y, w, h = tz.rect
        lid = max(0.0, min(1.0, tz.lid))
        hot = lid > 0.5
        base = QColor(255, 255, 255) if hot else QColor(220, 230, 240)
        br, bg_, bb = base.red(), base.green(), base.blue()
        now = time.monotonic()
        pulse = 0.5 + 0.5 * math.sin(now * 2.2)
        cx = x + w * 0.42
        floor_y = y + h * 0.84
        S = min(w * 0.84, h * 0.74)                         # unidades do modelo -> pixels
        yaw = now * 0.7
        pit = math.radians(24)
        cyw, syw, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pit), math.sin(pit)

        def proj(pt):
            px, py, pz = pt
            xr = px * cyw + pz * syw
            zr = -px * syw + pz * cyw
            return (cx + xr * S, floor_y - (py * cp - zr * sp) * S, py * sp + zr * cp)

        if tz.flash > 0:                                    # onda de choque ao descartar
            r = (1 - tz.flash) * w * 0.9 + w * 0.4
            p.setPen(QPen(QColor(255, 140, 90, int(200 * tz.flash)), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, floor_y), r, r * 0.35)
        # brilho no chão
        glow = 22 + int(16 * pulse) + int(80 * lid)
        gr = QRadialGradient(cx, floor_y, w * 0.75)
        gr.setColorAt(0.0, QColor(br, bg_, bb, glow))
        gr.setColorAt(1.0, QColor(br, bg_, bb, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(gr))
        p.drawEllipse(QPointF(cx, floor_y), w * 0.75, w * 0.26)

        N = 14
        rb, rt, hh = 0.36, 0.50, 1.0
        ang = [2 * math.pi * k / N for k in range(N)]
        bot = [(rb * math.cos(a), 0.0, rb * math.sin(a)) for a in ang]
        top = [(rt * math.cos(a), hh, rt * math.sin(a)) for a in ang]
        light = (-0.45, 0.80, 0.40)

        def poly(pts3):
            return QPolygonF([QPointF(*proj(q)[:2]) for q in pts3])

        faces = []
        for k in range(N):
            k2 = (k + 1) % N
            m = (ang[k] + ang[k2]) / 2 if k2 else (ang[k] + 2 * math.pi) / 2
            nx, ny, nz = math.cos(m), 0.18, math.sin(m)
            nzr = -nx * syw + nz * cyw                      # componente na direção do observador
            lx = nx * light[0] + ny * light[1] + nz * light[2]
            quad = [bot[k], bot[k2], top[k2], top[k]]
            faces.append((sum(proj(q)[2] for q in quad) / 4, quad, nzr > 0, max(0.0, min(1.0, 0.5 + 0.5 * lx))))
        faces.sort(key=lambda f: f[0])

        # interior (fundo escuro) e faces de trás
        for _d, quad, front, sh in faces:
            if not front:
                p.setPen(QPen(QColor(br, bg_, bb, 70), 1.0))
                p.setBrush(QBrush(QColor(0, 14, 22, 150)))
                p.drawPolygon(poly(quad))
        p.setPen(QPen(QColor(br, bg_, bb, 60), 1.0))
        p.setBrush(QBrush(QColor(0, 6, 10, 200)))
        p.drawPolygon(poly([(q[0] * 0.92, 0.04, q[2] * 0.92) for q in bot]))

        # tampa (hinge em x=-0.56, no topo): desenhada antes ou depois conforme a profundidade
        hx, hy = -0.56, hh + 0.03
        phi = math.radians(lid * 96)
        cphi, sphi = math.cos(phi), math.sin(phi)

        def lid_pt(lx, ly, lz):
            rx, ry = lx - hx, ly - hy
            return (hx + rx * cphi - ry * sphi, hy + rx * sphi + ry * cphi, lz)

        lid_ring = [lid_pt(0.58 * math.cos(a), hy, 0.58 * math.sin(a)) for a in ang]
        handle = [lid_pt(-0.14, hy, 0), lid_pt(-0.14, hy + 0.12, 0), lid_pt(0.14, hy + 0.12, 0), lid_pt(0.14, hy, 0)]
        lid_depth = sum(proj(q)[2] for q in lid_ring) / N

        def draw_lid():
            p.setPen(QPen(QColor(br, bg_, bb, 240), 2.0))
            p.setBrush(QBrush(QColor(0, 44, 66, 215)))
            p.drawPolygon(poly(lid_ring))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(br, bg_, bb, 255), 2.4))
            p.drawPolyline(poly(handle))

        lid_behind = lid_depth < 0.5 * sp - 0.02 and lid > 0.15
        if lid_behind:
            draw_lid()

        # faces da frente (sombreadas)
        for _d, quad, front, sh in faces:
            if front:
                a = 70 + int(90 * sh) + int(50 * lid)
                p.setPen(QPen(QColor(br, bg_, bb, 235), 1.6))
                p.setBrush(QBrush(QColor(int(br * 0.10 + 20 * sh), int(bg_ * 0.22 + 26 * sh), int(bb * 0.26 + 34 * sh), a)))
                p.drawPolygon(poly(quad))
        # cintas horizontais e borda
        p.setBrush(Qt.BrushStyle.NoBrush)
        for fy in (0.34, 0.68):
            rr = rb + (rt - rb) * fy
            ring = [(rr * math.cos(a), hh * fy, rr * math.sin(a)) for a in ang]
            p.setPen(QPen(QColor(br, bg_, bb, 95), 1.0))
            p.drawPolygon(poly(ring))
        p.setPen(QPen(QColor(br, bg_, bb, 255), 2.2))
        p.drawPolygon(poly(top))
        if not lid_behind:
            draw_lid()

        p.setFont(QFont("Consolas", 8))
        p.setPen(QColor(br, bg_, bb, 200))
        p.drawText(QPointF(cx - 22, y + h + 2), "LIXEIRA")


class LabWindow(QWidget):
    """Janela do laboratório: mostra a cena (SceneCanvas) e roda o laço de quadros.

    Dentro do JARVIS ela é embutida na janela principal (host); sem host abre como janela própria.
    """

    def __init__(self, session, host=None):
        embedded = host is not None
        super().__init__(None) if embedded else super().__init__(None, Qt.WindowType.Window)
        self.s = session
        self.host = host
        self.head = None
        self.setStyleSheet(STYLE)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.canvas = SceneCanvas(session)
        lay.addWidget(self.canvas, 1)
        self._n = 0
        self._last = time.perf_counter()
        self._errs = 0
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)
        self.scene_changed()
        self._attached = False
        if embedded:
            self._attach_host()
        else:
            self.setWindowTitle("JARVIS 3D LAB")
            self.resize(1280, 760)
            self.show()
            self.raise_()

    def _attach_host(self) -> None:
        """Mostra a simulação dentro da janela principal do JARVIS."""
        if not self._attached and self.host is not None:
            try:
                self.host.lab_attach(self)
                self._attached = True
            except Exception as e:
                self.s.last_error = f"não consegui mostrar a simulação na janela: {e}"

    def set_head(self, head) -> None:
        self.head = head
        head.setParent(self)
        head.show()
        self._place_head()

    def _place_head(self) -> None:
        if self.head is not None:
            self.head.move(max(0, self.width() - self.head.width() - 16), 16)
            self.head.raise_()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._place_head()

    # API usada pela sessão ---------------------------------------------------
    def call(self, fn):
        return bridge().call(fn)

    def scene_changed(self) -> None:
        sc = self.s.scene
        if sc is None:
            return
        if self.s.ctl is not None:
            self.s.ctl.on_sound = _beep

    def say(self, text: str) -> None:
        self.canvas.toast(text)

    def _say(self, text: str) -> None:
        self.say(text)

    def _teardown(self) -> None:
        self.timer.stop()
        if self.host is not None:
            h, self.host = self.host, None
            try:
                h.lab_detach(self)
            except Exception:
                pass

    def close_view(self) -> None:
        self._teardown()
        self.close()
        self.deleteLater()

    def closeEvent(self, ev) -> None:
        if self.s.view is self:
            self._teardown()
            self.s.view = None
            self.s.gestures(False)
            self.s.scene = None
            self.s.ctl = None
        super().closeEvent(ev)

    # quadro -----------------------------------------------------------------
    def _tick(self) -> None:
        s = self.s
        if s.scene is None or s.ctl is None:
            return
        now = time.perf_counter()
        dt, self._last = now - self._last, now
        try:
            s.tick(dt)
            self.canvas.render_frame(True)
            self._n += 1
            iv = 16 if s.ctl.gestures_on else 33
            if self.timer.interval() != iv:
                self.timer.setInterval(iv)
            self._errs = 0
        except Exception as e:
            self._errs += 1
            s.last_error = f"{type(e).__name__}: {e}"
            if self._errs >= 5:
                self.timer.stop()
                # Erros dentro do timer Qt não chegam ao plugin. Registrar o
                # traceback aqui evita o caso "parou de abrir" sem diagnóstico.
                try:
                    from .session import log_error
                    log_path = log_error("atualização/desenho da janela 3D", e)
                except Exception:
                    log_path = "config/lab3d_erro.log"
                self._say(f"Erro na simulação: {s.last_error}. Detalhes: {log_path}")

def _is_identity(quad, W, H) -> bool:
    return all(abs(a - b) < 0.5 for (a, b) in zip([c for p in quad for c in p], [0, 0, W, 0, W, H, 0, H]))


def view_factory(session) -> LabWindow:
    """Cria a janela na thread da interface (chamável de qualquer thread)."""
    return bridge().call(lambda: LabWindow(session, host=getattr(session, "host", None)))
