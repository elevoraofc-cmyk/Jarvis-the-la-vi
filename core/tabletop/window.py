"""Interface projetada do JARVIS para interação na mesa com a ponta do indicador."""
from __future__ import annotations

import time

from PyQt6.QtCore import Qt, QTimer, QPointF, QRectF
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QBrush
from PyQt6.QtWidgets import QMainWindow, QWidget, QInputDialog
from PyQt6.QtGui import QGuiApplication

from core.lab3d.tracker import HandTracker
from core.lab3d.gestures import GestureEngine
from .geometry import TableCalibration


class TabletopCanvas(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setMinimumSize(900, 560)
        self.setMouseTracking(True)

    def paintEvent(self, _event):
        o = self.owner
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#05090f"))
        w, h = self.width(), self.height()

        p.setPen(QPen(QColor("#1d3042"), 1))
        for x in range(0, w, 40):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, 40):
            p.drawLine(0, y, w, y)

        p.setPen(QColor("#e8f2ff"))
        p.setFont(QFont("Segoe UI", 13, QFont.Weight.DemiBold))
        p.drawText(32, 42, "JARVIS")
        p.setPen(QColor("#77dfff"))
        p.setFont(QFont("Segoe UI", 9))
        p.drawText(33, 64, "MESA INTERATIVA")

        if not o.cal.ready:
            p.setPen(QColor("#e8f2ff"))
            p.setFont(QFont("Segoe UI", 22, QFont.Weight.DemiBold))
            p.drawText(QRectF(40, 100, w-80, 55), Qt.AlignmentFlag.AlignCenter, "Calibração da mesa")
            p.setPen(QColor("#b3c2d1"))
            p.setFont(QFont("Segoe UI", 11))
            p.drawText(QRectF(90, 155, w-180, 64), Qt.AlignmentFlag.AlignCenter,
                       "Toque com a ponta do indicador em cada alvo e faça uma pinça para registrar o canto.")
            corners = [(0.08, 0.25), (0.92, 0.25), (0.92, 0.82), (0.08, 0.82)]
            labels = ["1 · superior esquerdo", "2 · superior direito",
                      "3 · inferior direito", "4 · inferior esquerdo"]
            for i, (x, y) in enumerate(corners):
                cx, cy = x*w, y*h
                done = i < len(o.cal_points)
                p.setPen(QPen(QColor("#70efad" if done else "#77dfff"), 3))
                p.setBrush(QBrush(QColor("#123d32" if done else "#102b3c")))
                p.drawEllipse(QPointF(cx, cy), 20, 20)
                p.setPen(QColor("#e8f2ff"))
                p.setFont(QFont("Segoe UI", 9))
                p.drawText(QRectF(cx-105, cy+27, 210, 22), Qt.AlignmentFlag.AlignCenter, labels[i])
            p.setPen(QColor("#77dfff"))
            p.setFont(QFont("Segoe UI", 12, QFont.Weight.DemiBold))
            p.drawText(QRectF(0, h-65, w, 28), Qt.AlignmentFlag.AlignCenter,
                       f"Alvo {min(len(o.cal_points)+1, 4)} de 4")
            if o.hand_camera_point is not None:
                hx, hy = o.hand_camera_point[0] * w, o.hand_camera_point[1] * h
                p.setPen(QPen(QColor("#70efad"), 3))
                p.setBrush(QBrush(QColor("#123d32")))
                p.drawEllipse(QPointF(hx, hy), 13, 13)
                p.setPen(QPen(QColor("#e8f2ff"), 2))
                p.drawLine(QPointF(hx-20, hy), QPointF(hx+20, hy))
                p.drawLine(QPointF(hx, hy-20), QPointF(hx, hy+20))
            p.setPen(QColor("#91a8bc"))
            p.setFont(QFont("Segoe UI", 9))
            p.drawText(QRectF(30, h-35, w-60, 22), Qt.AlignmentFlag.AlignCenter, o.status)
        else:
            p.setPen(QColor("#e8f2ff"))
            p.setFont(QFont("Segoe UI", 23, QFont.Weight.DemiBold))
            heading = "Grade interativa" if o.page == "grid" else "Como posso ajudar?"
            p.drawText(QRectF(0, 82, w, 46), Qt.AlignmentFlag.AlignCenter, heading)

            for key, rect, title, sub in o.buttons():
                x, y, bw, bh = rect
                active = o.hovered == key
                selected = key == o.selected_cell
                edge = QColor("#70efad" if selected else ("#77dfff" if active else "#344b61"))
                fill = QColor("#123d32" if selected else ("#123044" if active else "#0c1723"))
                p.setPen(QPen(edge, 2))
                p.setBrush(QBrush(fill))
                p.drawRoundedRect(QRectF(x*w, y*h, bw*w, bh*h), 13, 13)
                p.setPen(QColor("#f2f7ff"))
                p.setFont(QFont("Segoe UI", 14 if key.startswith("cell_") else 13, QFont.Weight.DemiBold))
                p.drawText(QRectF(x*w+5, y*h+5, bw*w-10, bh*h-10),
                           Qt.AlignmentFlag.AlignCenter, title)

            p.setPen(QColor("#91a8bc"))
            p.setFont(QFont("Segoe UI", 9))
            p.drawText(QRectF(24, h-30, w-48, 22), Qt.AlignmentFlag.AlignCenter, o.status)

        if o.pointer is not None and o.cal.ready:
            px, py = o.pointer[0]*w, o.pointer[1]*h
            p.setPen(QPen(QColor("#75e7ff"), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(px, py), 12, 12)
            p.drawLine(QPointF(px-18, py), QPointF(px+18, py))
            p.drawLine(QPointF(px, py-18), QPointF(px, py+18))

        if o.measure_line is not None and o.measure_text:
            a, b = o.measure_line
            p.setPen(QPen(QColor("#66f2a4"), 3))
            p.drawLine(QPointF(a[0]*w, a[1]*h), QPointF(b[0]*w, b[1]*h))
            p.setPen(QColor("#b9ffd6"))
            p.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
            p.drawText(QRectF(0, h-66, w, 26), Qt.AlignmentFlag.AlignCenter, o.measure_text)
        p.end()


class TabletopWindow(QMainWindow):
    def __init__(self, player=None):
        super().__init__(None)
        self.player = player
        self.setWindowTitle("JARVIS · Mesa Interativa")
        self.setStyleSheet("QMainWindow{background:#05090f;color:#e8f2ff}")
        self.cal = TableCalibration()
        self.cal_points = []
        self.engine = GestureEngine()
        self.tracker = HandTracker()  # Usa latest_bgr_frame da câmera compartilhada do Jarvis.
        self.pointer = None
        # Estado visual inicializado antes do primeiro paintEvent.
        # O Qt pode desenhar a janela antes do primeiro quadro da câmera.
        self.hand_camera_point = None
        self.hand_detected = False
        self.measure_line = None
        self.measure_text = ""
        self.hovered = None
        self.selected_cell = None
        self.page = "home"
        self.status = "Preparando a câmera compartilhada do JARVIS…"
        self._last_action = 0.0
        self._closed = False

        self.canvas = TabletopCanvas(self)
        self.setCentralWidget(self.canvas)

        self._choose_display()
        self._ask_table_dimensions()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)
        self._start_tracker()

    def _choose_display(self):
        screens = QGuiApplication.screens()
        if not screens:
            return
        if len(screens) == 1:
            self.setGeometry(screens[0].geometry())
            self.showMaximized()
            return
        labels = [f"{i+1}. {s.name()} — {s.geometry().width()}×{s.geometry().height()}"
                  for i, s in enumerate(screens)]
        default = min(1, len(labels)-1)
        selected, ok = QInputDialog.getItem(
            self, "Tela do projetor", "Em qual tela o projetor está conectado?",
            labels, default, False
        )
        idx = labels.index(selected) if ok and selected in labels else default
        # Usa uma janela sem bordas posicionada exatamente no monitor escolhido.
        # Em alguns drivers do Windows, showFullScreen() reposiciona a janela
        # no monitor principal mesmo após setScreen(); geometry + show() evita isso.
        target = screens[idx]
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.winId()  # Cria o handle nativo antes de associar o monitor.
        handle = self.windowHandle()
        if handle is not None:
            handle.setScreen(target)
        rect = target.geometry()
        self.setGeometry(rect)
        self.move(rect.topLeft())
        self.resize(rect.size())
        self.show()
        self.raise_()
        self.activateWindow()
        self.status = f"Tela selecionada: {target.name()} · {rect.width()}×{rect.height()}"

    def _ask_table_dimensions(self):
        width, ok_w = QInputDialog.getDouble(
            self, "Medidas reais da mesa", "Largura útil da área projetada (cm):",
            60.0, 10.0, 300.0, 1
        )
        height, ok_h = QInputDialog.getDouble(
            self, "Medidas reais da mesa", "Altura útil da área projetada (cm):",
            40.0, 10.0, 200.0, 1
        )
        self.dimensions_confirmed = bool(ok_w and ok_h)
        if self.dimensions_confirmed:
            self.cal.set_dimensions(width, height)
        else:
            self.status = "Medidas canceladas. A interface funciona, mas centímetros ficam desativados."

    def _start_tracker(self):
        ok, msg = self.tracker.start()
        self.status = msg if ok else ("Falha no rastreamento: " + msg)
        if not ok and ("MediaPipe" in msg or "mediapipe" in msg.lower()):
            self.status += " · Execute INSTALAR_GESTOS.bat e abra a mesa novamente."
        self.canvas.update()

    def buttons(self):
        if self.page == "grid":
            items = [
                ("back", (0.035, 0.12, 0.15, 0.075), "← Voltar", ""),
                ("recalibrate", (0.79, 0.12, 0.18, 0.075), "Recalibrar", ""),
            ]
            cols, rows = 6, 6
            left, top, gw, gh = 0.12, 0.245, 0.76, 0.56
            cw, ch = gw/cols, gh/rows
            for row in range(rows):
                for col in range(cols):
                    key = f"cell_{row}_{col}"
                    label = f"{chr(65+col)}{row+1}"
                    items.append((key, (left+col*cw+0.004, top+row*ch+0.004,
                                        cw-0.008, ch-0.008), label, ""))
            return items
        return [
            ("info", (0.07, 0.34, 0.25, 0.22), "Informações", "Sobre o JARVIS"),
            ("grid", (0.375, 0.34, 0.25, 0.22), "Mesa em grade", "Abrir área interativa"),
            ("vision", (0.68, 0.34, 0.25, 0.22), "Reconhecer objeto", "Pergunte ao JARVIS por voz"),
            ("recalibrate", (0.41, 0.67, 0.18, 0.09), "Calibrar mesa", "Refazer os quatro pontos"),
        ]

    def _activate(self, key):
        now = time.monotonic()
        if now - self._last_action < 0.45:
            return
        self._last_action = now
        if key == "grid":
            self.page = "grid"
            self.status = "Grade 6×6 pronta. Aponte para uma célula e faça uma pinça."
        elif key == "back":
            self.page = "home"
            self.status = "Tela inicial."
        elif key == "recalibrate":
            self.cal.reset()
            self.cal_points = []
            self.pointer = None
            self.measure_line = None
            self.measure_text = ""
            self.hovered = None
            self.status = "Toque os quatro alvos na ordem indicada e faça uma pinça em cada um."
        elif key == "info":
            self.status = "JARVIS: assistente integrado a visão, voz e ferramentas do computador."
        elif key == "vision":
            self.status = "Coloque o objeto na área visível e pergunte por voz: Jarvis, o que é este objeto?"
        elif key.startswith("cell_"):
            _, row, col = key.split("_")
            self.selected_cell = key
            self.status = f"Célula {chr(65+int(col))}{int(row)+1} selecionada."
        self.canvas.update()

    def _tick(self):
        if self._closed:
            return
        try:
            result = self.tracker.poll()
            if result is not None:
                # HandTracker.poll() retorna (tempo, landmarks, aspecto).
                t, hands, aspect = result
                events = self.engine.update(hands, t, aspect)
                tracks = [tr for tr in self.engine.tracks.values() if not tr.lost]
                tr = max(tracks, key=lambda x: (x.pinched, x.last_seen)) if tracks else None
                if tr is None:
                    self.pointer = None
                    self.hand_camera_point = None
                    self.hand_detected = False
                    self.measure_line = None
                    self.measure_text = ""
                    self.hovered = None
                else:
                    self.hand_detected = True
                    # A câmera está montada de ponta-cabeça: espelha o marcador
                    # bruto apenas para que ele apareça na orientação da mesa.
                    # Os pontos originais da câmera são mantidos para a homografia.
                    raw_x, raw_y = map(float, tr.raw)
                    self.hand_camera_point = (1.0 - raw_x, 1.0 - raw_y)
                    # A homografia já corrige rotação/inversão usando os quatro
                    # cantos tocados. Não inverter novamente o resultado mapeado.
                    mapped_pointer = self.cal.map_point(tr.ptr) if self.cal.ready else None
                    self.pointer = mapped_pointer
                    if not self.cal.ready:
                        self.status = "Mão detectada! Faça uma pinça no alvo 1 para iniciar a calibração."
                    self.measure_line = None
                    self.measure_text = ""
                    if self.cal.ready and tr.pinched and self.dimensions_confirmed:
                        thumb = tuple(map(float, tr.lm[4][:2]))
                        index = tuple(map(float, tr.lm[8][:2]))
                        a, b = self.cal.map_point(thumb), self.cal.map_point(index)
                        if a is not None and b is not None:
                            self.measure_line = (a, b)
                            distance = self.cal.distance_cm(thumb, index)
                            if distance is not None:
                                self.measure_text = f"Distância entre os dedos: {distance:.1f} cm"

                    if self.cal.ready:
                        self.hovered = self._hit(mapped_pointer)
                    started = any(e["type"] == "pinch_start" and e["hand"] == tr.slot for e in events)
                    if started:
                        if not self.cal.ready:
                            # Guarda a ponta do indicador, não o centro da pinça.
                            self.cal_points.append(tuple(map(float, tr.raw)))
                            if len(self.cal_points) == 4:
                                try:
                                    self.cal.fit(self.cal_points)
                                    self.status = ("Mesa calibrada. A seleção pela ponta do indicador está ativa."
                                                   if self.dimensions_confirmed else
                                                   "Mesa mapeada. Informe as dimensões reais para medir em cm.")
                                except Exception as exc:
                                    self.status = f"Calibração inválida: {exc}"
                                    self.cal_points = []
                        elif mapped_pointer is not None:
                            key = self._hit(mapped_pointer)
                            if key:
                                self._activate(key)
            if self.tracker.error:
                self.status = "Rastreamento: " + self.tracker.error
            elif self.tracker.running and self.tracker.frames == 0:
                self.status = "Câmera conectada; aguardando os primeiros quadros…"
            elif self.tracker.running and not self.hand_detected and not self.cal.ready:
                self.status = "Câmera ativa. Mostre a mão inteira para a webcam; aguardando detecção…"
            self.canvas.update()
        except Exception as exc:
            self.status = f"Falha no controle da mesa: {exc}"
            self.canvas.update()

    def _hit(self, point):
        if point is None:
            return None
        x, y = point
        for key, (bx, by, bw, bh), _title, _sub in self.buttons():
            if bx <= x <= bx+bw and by <= y <= by+bh:
                return key
        return None

    def closeEvent(self, event):
        self._closed = True
        self.timer.stop()
        try:
            self.tracker.stop()
        except Exception:
            pass
        super().closeEvent(event)
