from __future__ import annotations
import time
from PyQt6.QtCore import Qt, QTimer, QPointF, QRectF
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QBrush
from PyQt6.QtWidgets import QMainWindow, QWidget, QInputDialog, QMessageBox, QApplication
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
        p.setPen(QPen(QColor("#24364a"), 1))
        for x in range(0, w, 40):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, 40):
            p.drawLine(0, y, w, y)
        p.setPen(QColor("#e8f2ff"))
        p.setFont(QFont("Segoe UI", 12, QFont.Weight.DemiBold))
        p.drawText(34, 48, "JARVIS")
        p.setPen(QColor("#77dfff"))
        p.setFont(QFont("Segoe UI", 9))
        p.drawText(35, 70, "MESA INTERATIVA")
        if not o.cal.ready:
            p.setPen(QColor("#e8f2ff"))
            p.setFont(QFont("Segoe UI", 20, QFont.Weight.DemiBold))
            p.drawText(QRectF(40, 110, w-80, 55), Qt.AlignmentFlag.AlignCenter, "Calibração da mesa")
            p.setPen(QColor("#a9bbce"))
            p.setFont(QFont("Segoe UI", 11))
            p.drawText(QRectF(80, 165, w-160, 70), Qt.AlignmentFlag.AlignCenter,
                       "Aponte o indicador para cada alvo e faça uma pinça para registrar os quatro cantos.")
            corners = [(0.07,0.17),(0.93,0.17),(0.93,0.88),(0.07,0.88)]
            labels = ["1 · superior esquerdo","2 · superior direito","3 · inferior direito","4 · inferior esquerdo"]
            for i,(x,y) in enumerate(corners):
                cx,cy=x*w,y*h
                p.setPen(QPen(QColor("#77dfff"), 2))
                p.setBrush(QBrush(QColor("#102b3c")))
                p.drawEllipse(QPointF(cx,cy), 19, 19)
                p.setPen(QColor("#e8f2ff"))
                p.drawText(QRectF(cx-95,cy+25,190,24),Qt.AlignmentFlag.AlignCenter,labels[i])
            p.setPen(QColor("#77dfff"))
            p.drawText(QRectF(0,h-55,w,30),Qt.AlignmentFlag.AlignCenter,
                       f"Alvo {min(len(o.cal_points)+1,4)} de 4")
        else:
            p.setPen(QColor("#e8f2ff"))
            p.setFont(QFont("Segoe UI", 24, QFont.Weight.DemiBold))
            p.drawText(QRectF(0,105,w,45),Qt.AlignmentFlag.AlignCenter,"Como posso ajudar?")
            buttons = o.buttons()
            for key, rect, title, sub in buttons:
                x,y,bw,bh=rect
                active=o.hovered==key
                p.setPen(QPen(QColor("#77dfff" if active else "#344b61"),2))
                p.setBrush(QBrush(QColor("#123044" if active else "#0c1723")))
                p.drawRoundedRect(QRectF(x*w,y*h,bw*w,bh*h),14,14)
                p.setPen(QColor("#f2f7ff"))
                p.setFont(QFont("Segoe UI", 15, QFont.Weight.DemiBold))
                p.drawText(QRectF(x*w+12,y*h+15,bw*w-24,28),Qt.AlignmentFlag.AlignCenter,title)
                p.setPen(QColor("#a9bbce"))
                p.setFont(QFont("Segoe UI", 9))
                p.drawText(QRectF(x*w+10,y*h+48,bw*w-20,24),Qt.AlignmentFlag.AlignCenter,sub)
            p.setPen(QColor("#91a8bc"))
            p.setFont(QFont("Segoe UI", 9))
            p.drawText(28,h-22,o.status)
            if o.page == "grid":
                p.setPen(QColor("#77dfff"))
                p.drawText(QRectF(0,h-58,w,25),Qt.AlignmentFlag.AlignCenter,"GRADE ATIVA · toque em Voltar para retornar")
        if o.pointer is not None:
            px,py=o.pointer[0]*w,o.pointer[1]*h
            p.setPen(QPen(QColor("#75e7ff"),2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(px,py),11,11)
            p.drawLine(QPointF(px-17,py),QPointF(px+17,py))
            p.drawLine(QPointF(px,py-17),QPointF(px,py+17))
        if o.measure_line is not None and o.measure_text:
            a,b=o.measure_line
            p.setPen(QPen(QColor("#66f2a4"),3))
            p.drawLine(QPointF(a[0]*w,a[1]*h),QPointF(b[0]*w,b[1]*h))
            p.setPen(QColor("#b9ffd6"))
            p.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
            p.drawText(QRectF(0, h-92, w, 28),Qt.AlignmentFlag.AlignCenter,o.measure_text)
        p.end()


class TabletopWindow(QMainWindow):
    def __init__(self, player=None):
        super().__init__(None)
        self.player=player
        self.setWindowTitle("JARVIS · Mesa Interativa")
        self.setStyleSheet("QMainWindow{background:#05090f;color:#e8f2ff}")
        self.canvas=TabletopCanvas(self)
        self.setCentralWidget(self.canvas)
        self.cal=TableCalibration()
        width, ok_w = QInputDialog.getDouble(self, "Medidas reais da mesa", "Largura útil da área projetada (cm):", 60.0, 10.0, 300.0, 1)
        height, ok_h = QInputDialog.getDouble(self, "Medidas reais da mesa", "Altura útil da área projetada (cm):", 40.0, 10.0, 200.0, 1)
        self.dimensions_confirmed = bool(ok_w and ok_h)
        if self.dimensions_confirmed:
            self.cal.set_dimensions(width, height)
        self.cal_points=[]
        self.engine=GestureEngine()
        self.tracker=HandTracker()
        self.pointer=None
        self.thumb=None
        self.measure_line=None
        self.measure_text=""
        self.hovered=None
        self.page="home"
        self.status=("Preparando câmera compartilhada do JARVIS…" if self.dimensions_confirmed else "Defina as dimensões reais para habilitar medidas em cm.")
        self._last_pinch=False
        self._hover_since=0.0
        self._last_action=0.0
        self._closed=False
        self.timer=QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)
        self._start_tracker()
        screens=QGuiApplication.screens()
        if len(screens)>1:
            self.setGeometry(screens[1].geometry())
            self.showFullScreen()
        else:
            self.showMaximized()

    def _start_tracker(self):
        ok,msg=self.tracker.start()
        self.status=msg if ok else ("Câmera: "+msg)
        self.canvas.update()

    def buttons(self):
        if self.page=="grid":
            return [
                ("back",(0.35,0.35,0.30,0.18),"Voltar","Retornar ao início"),
                ("measure",(0.35,0.58,0.30,0.18),"Medir distância","Use a pinça entre dois pontos")
            ]
        return [
            ("info",(0.08,0.34,0.25,0.20),"Informações","Conheça o JARVIS"),
            ("grid",(0.375,0.34,0.25,0.20),"Mesa em grade","Abrir ferramentas da mesa"),
            ("vision",(0.67,0.34,0.25,0.20),"Reconhecer objeto","Pergunte ao JARVIS por voz")
        ]

    def _activate(self,key):
        now=time.monotonic()
        if now-self._last_action<0.65:return
        self._last_action=now
        if key=="grid":
            self.page="grid";self.status="Grade selecionada. Use a pinça para medir ou voltar."
        elif key=="back":
            self.page="home";self.status="Tela inicial."
        elif key=="measure":
            self.status="Faça uma pinça: a distância entre polegar e indicador será exibida em centímetros."
        elif key=="info":
            self.status="JARVIS: assistente inteligente integrado à câmera, voz e ferramentas do computador."
        elif key=="vision":
            self.status="Diga: Jarvis, o que é este objeto? A análise depende da visão da câmera."
            if self.player is not None and hasattr(self.player,"request_say"):
                try:self.player.request_say("Estou pronto para analisar o objeto que está sobre a mesa. Pergunte o que é.")
                except Exception:pass
        self.canvas.update()

    def _tick(self):
        if self._closed:return
        try:
            r=self.tracker.poll()
            if r is not None:
                t,hands,aspect=r
                events=self.engine.update(hands,t,aspect)
                tracks=list(self.engine.tracks.values())
                tr=max(tracks,key=lambda x:x.last_seen) if tracks else None
                if tr is not None and not tr.lost:
                    self.pointer=tuple(map(float,tr.ptr))
                    self.thumb=tuple(map(float,tr.lm[4][:2]))
                    idx=tuple(map(float,tr.lm[8][:2]))
                    self.measure_line=(self.cal.map_point(self.thumb),self.cal.map_point(idx)) if self.cal.ready else None
                    if self.cal.ready and self.dimensions_confirmed and self.measure_line[0] is not None and self.measure_line[1] is not None:
                        d=self.cal.distance_cm(self.thumb,idx)
                        self.measure_text=f"Distância da pinça: {d:.1f} cm" if d is not None else ""
                    else:self.measure_text=""
                    started=any(e["type"]=="pinch_start" and e["hand"]==tr.slot for e in events)
                    if started:
                        if not self.cal.ready:
                            self.cal_points.append(tuple(map(float,tr.ptr)))
                            if len(self.cal_points)==4:
                                try:
                                    self.cal.fit(self.cal_points)
                                    self.status=("Mesa calibrada. Medidas em centímetros habilitadas." if self.dimensions_confirmed else "Mesa mapeada; informe as dimensões reais para habilitar centímetros.")
                                except Exception as exc:
                                    self.status=f"Calibração inválida: {exc}"
                                    self.cal_points=[]
                        else:
                            mapped=self.cal.map_point(tr.ptr)
                            if mapped:
                                key=self._hit(mapped)
                                if key:self._activate(key)
                    self.hovered=self._hit(self.cal.map_point(tr.ptr)) if self.cal.ready else None
                else:
                    self.pointer=None;self.measure_line=None;self.measure_text=""
        except Exception as exc:
            self.status=f"Falha no controle da mesa: {exc}"
        self.canvas.update()

    def _hit(self,point):
        if point is None:return None
        x,y=point
        for key,(bx,by,bw,bh),_,_ in self.buttons():
            if bx<=x<=bx+bw and by<=y<=by+bh:return key
        return None

    def closeEvent(self,event):
        self._closed=True
        self.timer.stop()
        try:self.tracker.stop()
        except Exception:pass
        super().closeEvent(event)
