"""Sessão do JARVIS 3D LAB: une cena, câmera 3D, controlador, rastreador e janelas.

A interface (Qt) é opcional: sem ela a sessão funciona "headless" (testes, uso remoto).
Todos os comandos que mexem na cena passam por _gui() para rodar na thread da interface.
"""
from __future__ import annotations

import threading
import time

from .generators import create as create_scene
from .interaction import LabController
from .math3d import Camera
from .scene import Scene
from .tracker import HandTracker


def log_error(where: str, exc: BaseException) -> str:
    """Grava o erro completo em config/lab3d_erro.log e devolve o caminho."""
    import time
    import traceback
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "config" / "lab3d_erro.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} · {where}\n")
            f.write("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
    except Exception:
        pass
    return str(path)


class LabSession:
    def __init__(self, view_factory=None, tracker_factory=None):
        self.scene: Scene | None = None
        self.cam = Camera()
        self.ctl: LabController | None = None
        self.view = None
        self.host = None            # janela principal do JARVIS (a simulação abre dentro dela)
        self._view_factory = view_factory
        self._tracker_factory = tracker_factory or HandTracker
        self.tracker = None
        self.cfg = {}
        self.lock = threading.RLock()
        self.last_error = ""

    # ── infra ───────────────────────────────────────────────────────────────
    def _gui(self, fn):
        v = self.view
        return v.call(fn) if v is not None and hasattr(v, "call") else fn()

    def open(self) -> bool:
        return self.scene is not None

    # ── criar / encerrar ────────────────────────────────────────────────────
    def create(self, tipo, params, spec) -> str:
        sc = create_scene(tipo, params, spec)
        return self.load_scene(sc)

    def load_scene(self, sc: Scene) -> str:
        def work():
            self.scene = sc
            is_solar = "solar" in sc.nome.casefold()
            if is_solar:
                for body in sc.objs.values():
                    if body.kind == "mesh" and body.forma.get("contornos"):
                        body._monochrome_contours = True
            h = sc.camera_hint or {"target": [0, 0, 0], "dist": 20, "yaw": 30, "pitch": 30}
            self.cam.set_state({"target": h["target"], "dist": h["dist"], "yaw": h["yaw"], "pitch": h["pitch"], "fov": 50.0})
            was_on = self.ctl.gestures_on if self.ctl else False
            mode = self.ctl.mode if self.ctl else "3d"
            self.ctl = LabController(sc, self.cam, self.cfg.get("gestos"))
            self.ctl.mode = mode
            self.ctl.gestures_on = was_on
            if self._view_factory and self.view is None:
                self.view = self._view_factory(self)
            if self.view is not None:
                if hasattr(self.view, "canvas") and hasattr(self.view.canvas, "show_labels"):
                    self.view.canvas.show_labels = is_solar
                elif hasattr(self.view, "show_labels"):
                    self.view.show_labels = is_solar
                if hasattr(self.view, "scene_changed"):
                    self.view.scene_changed()
        if self.view is not None and hasattr(self.view, "call"):
            self.view.call(work)
        else:
            work()
            if self._view_factory and self.view is None:
                self.view = self._view_factory(self)
        aprox = " Representação aproximada." if sc.aproximada and "aproximada" not in (sc.nota or "").lower() else ""
        return (f"Simulação '{sc.nome}' aberta com {len([o for o in sc.objs.values() if not o.fixo])} objetos "
                f"selecionáveis.{aprox}" + (f" {sc.nota}" if sc.nota else ""))

    def close(self) -> str:
        self.gestures(False)
        v, self.view = self.view, None
        if v is not None and hasattr(v, "close_view"):
            try:
                # fechar a janela precisa acontecer na thread da interface (timers/widgets do Qt)
                if hasattr(v, "call"):
                    v.call(v.close_view)
                else:
                    v.close_view()
            except Exception:
                pass
        self.scene = None
        self.ctl = None
        return "Laboratório 3D encerrado."

    # ── gestos ──────────────────────────────────────────────────────────────
    def gestures(self, on: bool) -> str:
        if self.ctl is None:
            return "Abra uma simulação antes de ativar o controle por gestos."
        if on:
            if self.tracker is not None and self.tracker.running:
                self.ctl.gestures_on = True
                return "O controle por gestos já está ativo."
            self.ctl.cfg["margin"] = 0.0
            self.ctl.cfg["mirror"] = False
            self.ctl.cfg["ptr_smooth"] = 120.0
            self.ctl.cfg["slowmo"] = 1.0
            tr = self._tracker_factory()
            ok, msg = tr.start()
            if not ok:
                self.ctl.gestures_on = False
                return f"Não consegui ativar os gestos: {msg}"
            self.tracker = tr
            self.ctl.gestures_on = True
            return ("Controle por gestos ativado. Faça a pinça (polegar e indicador) sobre um objeto para pegá-lo, "
                    "arraste e abra os dedos para soltar.")
        if self.ctl is not None:
            self.ctl.gestures_on = False
            self.ctl.engine.reset()
            self.ctl.drag = self.ctl.two = None
            self.ctl.skel.clear()
            self.ctl.ptr_s.clear()
        if self.tracker is not None:
            self.tracker.stop()
            self.tracker = None
        return "Controle por gestos desativado."

    # ── quadro (chamado pela thread da interface) ───────────────────────────
    def tick(self, dt: float) -> None:
        if self.ctl is None:
            return
        if self.tracker is not None and self.ctl.gestures_on:
            r = self.tracker.poll()
            if r is not None:
                t, hands, aspect = r
                self.ctl.feed(hands, t, aspect)
            if not self.tracker.running and self.tracker.error:
                self.last_error = self.tracker.error
        self.ctl.update(dt)

    def close_if_idle(self) -> None:
        pass
