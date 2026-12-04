"""Controlador: gestos + voz -> seleção, arrasto, rotação, escala, lixeira e desfazer.

Tudo roda na thread da interface (sem travas). Os gestos entram por feed(); a cada
quadro de tela a janela chama update(dt) e depois entrega a Display recém-desenhada
em set_display() — é com ela que se faz a seleção por pinça e a detecção da lixeira.
"""
from __future__ import annotations

import math
import time

import numpy as np

from . import render
from .gestures import DEFAULTS as G_DEFAULTS, GestureEngine
from .math3d import Camera, ray_plane
from .scene import Scene, norm

DEFAULT_CFG = {
    **G_DEFAULTS,
    "margin": 0.10,            # região útil da câmera (cada lado) mapeada para a tela inteira
    "mirror": True,            # imagem espelhada: mão à direita -> ponteiro à direita
    "depth_gain": 5.0,         # profundidade (modo 3D) por mudança de tamanho da mão
    "depth_deadzone": 0.06,
    "obj_smooth": 28.0,        # suavização do objeto arrastado (1/s)
    "ptr_smooth": 40.0,        # suavização do ponteiro na taxa de tela (1/s)
    "pick_tol": 48.0,          # tolerância ampliada para seleção por pinça
    "trash_dwell": 0.28,       # tempo dentro da lixeira antes de soltar valer como exclusão
    "min_grab_s": 0.22,        # pinça muito curta não exclui
    "rot_gain": 300.0,         # graus por largura de tela (modo rotação)
    "scale_min": 0.05, "scale_max": 20.0,
    "som": True,
    "slowmo": 0.25,            # velocidade da simulação enquanto há mãos na tela (facilita pegar objetos em movimento)
}

MODES = {"2d": "2D (plano horizontal)", "3d": "3D (profundidade pela mão)", "rot": "ROTAÇÃO", "esc": "ESCALA"}


class Trash:
    def __init__(self):
        self.prox = 0.0
        self.lid = 0.0
        self.inside = False
        self.t_inside = 0.0
        self.flash = 0.0
        self.rect = (0, 0, 100, 100)

    def layout(self, W, H):
        s = max(90.0, min(150.0, min(W, H) * 0.17))
        self.rect = (W - s - 18, H - s * 1.15 - 14, s, s * 1.15)

    @property
    def center(self):
        x, y, w, h = self.rect
        return x + w / 2, y + h / 2


class LabController:
    def __init__(self, scene: Scene, cam: Camera, cfg: dict | None = None):
        self.scene, self.cam = scene, cam
        self.cfg = {**DEFAULT_CFG, **(cfg or {})}
        self.W, self.H = 1000, 650
        self.engine = GestureEngine(self.cfg)
        self.gestures_on = False
        self.mode = "3d"
        self.D = None
        self.ptr_s: dict[int, np.ndarray] = {}
        self.skel: dict[int, np.ndarray] = {}
        self.drag = None
        self.two = None
        self.block_until_open = False
        self.trash = Trash()
        self.trash.layout(self.W, self.H)
        self.ghosts: list[dict] = []
        self.click_pulses: list[dict] = []  # ondas visuais de toque
        self.hover_id = None
        self.warn_ids: set = set()
        self.log: list[str] = []
        self.on_sound = None
        self.on_deleted = None
        self.now = 0.0

    # ── utilidades ──────────────────────────────────────────────────────────
    def set_size(self, W: int, H: int) -> None:
        self.W, self.H = max(200, W), max(150, H)
        self.trash.layout(self.W, self.H)

    def set_display(self, D) -> None:
        self.D = D

    def _log(self, s: str) -> None:
        self.log.append(s)
        del self.log[:-60]

    def _sound(self, kind: str) -> None:
        if self.cfg.get("som") and self.on_sound:
            try:
                self.on_sound(kind)
            except Exception:
                pass

    def to_canvas(self, p) -> np.ndarray:
        m = self.cfg["margin"]
        x = 1.0 - p[0] if self.cfg["mirror"] else p[0]
        u = (x - m) / (1 - 2 * m)
        v = (p[1] - m) / (1 - 2 * m)
        return np.array([max(-0.05, min(1.05, u)) * self.W, max(-0.05, min(1.05, v)) * self.H])

    # ── entrada de gestos ───────────────────────────────────────────────────
    def feed(self, hands: list, t: float, aspect: float = 16 / 9) -> None:
        """hands: lista de landmarks (21,2|3) normalizados. Só chamar com gestos ativos."""
        if not self.gestures_on:
            return
        self.now = t
        events = self.engine.update(hands, t, aspect)
        for slot, tr in self.engine.tracks.items():
            if tr.lm is not None:
                self.skel[slot] = np.array([self.to_canvas(p[:2]) for p in tr.lm])
        for e in events:
            self._on_event(e, t)
        for s in [s for s in self.skel if s not in self.engine.tracks]:
            self.skel.pop(s, None)
            self.ptr_s.pop(s, None)

    def _ptr_target(self, slot: int) -> np.ndarray:
        return self.to_canvas(self.engine.tracks[slot].ptr)

    def _on_event(self, e: dict, t: float) -> None:
        typ, s = e["type"], e.get("hand")
        tr = self.engine.tracks.get(s)
        if typ == "pinch_start" and tr is not None:
            # Atualiza a posição no mesmo quadro do gesto para que o clique não use
            # a coordenada atrasada do quadro anterior.
            self.ptr_s[s] = self._ptr_target(s)
            q = self.ptr_s[s]
            hit = render.pick(self.D, q[0], q[1], self.cfg["pick_tol"]) if self.D is not None else None
            self.click_pulses.append({"x": float(q[0]), "y": float(q[1]), "t": t, "hit": hit})
            self.click_pulses = self.click_pulses[-8:]
        if typ == "hand_found" and tr is not None:
            self.ptr_s[s] = self._ptr_target(s) if tr.lm is not None else np.zeros(2)
        elif typ == "pinch_start":
            if self.block_until_open:
                return
            pinched = self.engine.pinched()
            if self.drag is not None and len(pinched) >= 2:
                self._begin_two(t)
            elif self.drag is None and self.two is None:
                self.ptr_s[s] = self._ptr_target(s)
                self._begin_drag(s, t)
        elif typ == "pinch_end":
            if self.two is not None and s in self.two["slots"]:
                self._end_two(t)
            elif self.drag is not None and self.drag["slot"] == s:
                self._end_drag(t, reason=e.get("reason", "open"))
            if not self.engine.pinched():
                self.block_until_open = False
        elif typ == "reacquired" and self.drag is not None and self.drag["slot"] == s and tr is not None:
            self.ptr_s[s] = self._ptr_target(s)
            self._rebase_drag()
        elif typ in ("hand_gone",):
            self.ptr_s.pop(s, None)

    # ── seleção / arrasto ───────────────────────────────────────────────────
    def _begin_drag(self, slot: int, t: float) -> None:
        p = self.ptr_s[slot].copy()
        hit = render.pick(self.D, p[0], p[1], self.cfg["pick_tol"]) if self.D is not None else None
        tr = self.engine.tracks[slot]
        if hit is None:
            self.drag = {"slot": slot, "kind": "orbit", "ptr0": p, "yaw0": self.cam.yaw, "pitch0": self.cam.pitch,
                         "t0": t, "ids": []}
            return
        ids = self.scene.unit_of(hit) or [hit]
        self.scene.select(ids)
        lead = self.scene.get(hit)
        self.drag = {"slot": slot, "kind": "obj", "mode": self.mode, "ids": ids, "lead": hit, "t0": t, "ptr0": p,
                     "hs0": tr.scale, "depth_off": 0.0, "rot0": {i: self.scene.get(i).rot.copy() for i in ids},
                     "sc0": {i: self.scene.get(i).escala.copy() for i in ids}, "moved": 0.0,
                     "pos0": {i: self.scene.get(i).pos.copy() for i in ids}}
        self._anchor(lead, p)
        self._log(f"selecionado:{lead.grupo}")
        self._sound("select")

    def _plane(self, lead_pos: np.ndarray, depth_off: float):
        if self.drag["mode"] == "2d":
            return np.array([0, lead_pos[1], 0.0]), np.array([0, 1.0, 0])
        fwd = self.cam.basis()[3]
        return self.drag["P0"] + fwd * depth_off, fwd

    def _anchor(self, lead, p) -> None:
        d = self.drag
        d["P0"] = lead.pos.copy()
        o, r = self.cam.ray(p[0], p[1], self.W, self.H)
        pp, n = self._plane(lead.pos, d["depth_off"])
        h = ray_plane(o, r, pp, n)
        d["offset"] = (lead.pos - h) if h is not None else np.zeros(3)

    def _rebase_drag(self) -> None:
        d = self.drag
        if d and d["kind"] == "obj":
            lead = self.scene.get(d["lead"])
            if lead:
                d["P0"] = lead.pos.copy() - self.cam.basis()[3] * d["depth_off"]
                self._anchor_keep_depth(lead)
        elif d and d["kind"] == "orbit":
            d["ptr0"] = self.ptr_s[d["slot"]].copy()
            d["yaw0"], d["pitch0"] = self.cam.yaw, self.cam.pitch

    def _anchor_keep_depth(self, lead) -> None:
        d = self.drag
        p = self.ptr_s[d["slot"]]
        o, r = self.cam.ray(p[0], p[1], self.W, self.H)
        pp, n = self._plane(lead.pos, d["depth_off"])
        h = ray_plane(o, r, pp, n)
        d["offset"] = (lead.pos - h) if h is not None else np.zeros(3)

    def _end_drag(self, t: float, reason: str = "open") -> None:
        d, self.drag = self.drag, None
        if d is None:
            return
        if d["kind"] == "orbit":
            if (t - d["t0"]) < 0.6 and float(np.linalg.norm(self.ptr_s.get(d["slot"], d["ptr0"]) - d["ptr0"])) < 14:
                self.scene.clear_selection()
                self._log("selecao:limpa")
            return
        held = t - d["t0"]
        if (self.trash.inside and self.trash.t_inside >= self.cfg["trash_dwell"] and held >= self.cfg["min_grab_s"]
                and d.get("mode") in ("2d", "3d") and reason == "open"):
            self._discard(d["ids"], "gesto", restore=d["pos0"])
        else:
            for i in d["ids"]:
                o = self.scene.get(i)
                if o is not None:
                    o.base_pos = o.pos.copy()
            self._log("solto")
            self._sound("drop")
        self.warn_ids = set()
        self.trash.inside = False
        self.trash.t_inside = 0.0

    def _discard(self, ids: list, via: str, restore: dict | None = None) -> int:
        objs = [self.scene.get(i) for i in ids if self.scene.get(i)]
        if not objs:
            return 0
        for o in objs:
            sc = self.D.screen.get(o.id) if self.D is not None else None
            cx, cy, r = (sc[0], sc[1], sc[2]) if sc else (self.W / 2, self.H / 2, 20.0)
            self.ghosts.append({"t0": self.now_clock(), "cx": cx, "cy": cy, "r": r, "cor": o.material["cor"]})
        names = sorted({o.grupo for o in objs})
        snaps = self.scene.remove_many([o.id for o in objs])
        for sn in snaps:                       # desfazer devolve cada objeto a onde estava antes de ser arrastado
            if restore and sn["id"] in restore:
                sn["pos"] = restore[sn["id"]].tolist()
                sn["_base_pos"] = restore[sn["id"]].tolist()
        self.trash.flash = 1.0
        self._log("excluido:" + ", ".join(names))
        self._sound("delete")
        if self.on_deleted:
            self.on_deleted(names)
        return len(objs)

    @staticmethod
    def now_clock() -> float:
        return time.monotonic()

    # ── duas mãos ───────────────────────────────────────────────────────────
    def _begin_two(self, t: float) -> None:
        pin = self.engine.pinched()
        a, b = pin[0].slot, pin[1].slot
        ids = list(self.drag["ids"]) if self.drag and self.drag["kind"] == "obj" else [o.id for o in self.scene.selected()]
        self.drag = None
        pa, pb = self.ptr_s[a], self.ptr_s[b]
        self.two = {"slots": (a, b), "ids": ids, "d0": max(30.0, float(np.linalg.norm(pa - pb))),
                    "ang0": math.atan2(pb[1] - pa[1], pb[0] - pa[0]), "ratio_s": 1.0, "ang_s": 0.0,
                    "sc0": {i: self.scene.get(i).escala.copy() for i in ids if self.scene.get(i)},
                    "rot0": {i: self.scene.get(i).rot.copy() for i in ids if self.scene.get(i)},
                    "cam0": (self.cam.dist, self.cam.yaw), "t0": t}
        self._log("duas_maos")
        self._sound("select")

    def _end_two(self, t: float) -> None:
        self.two = None
        self.block_until_open = True          # evita arrasto acidental ao soltar uma das mãos
        self._log("duas_maos:fim")

    # ── atualização por quadro de tela ──────────────────────────────────────
    def update(self, dt: float) -> None:
        dt = max(1e-4, min(dt, 0.1))
        self.scene.time_scale = self.cfg["slowmo"] if (self.gestures_on and self.engine.tracks) else 1.0
        self.scene.tick(dt)
        k = 1 - math.exp(-dt * self.cfg["ptr_smooth"])
        for s, tr in self.engine.tracks.items():
            tgt = self._ptr_target(s)
            cur = self.ptr_s.get(s)
            self.ptr_s[s] = tgt if cur is None else cur + (tgt - cur) * k
        if self.drag is not None:
            self._update_drag(dt)
        elif self.two is not None:
            self._update_two(dt)
        else:
            self._update_hover()
        self._update_trash(dt)
        now = self.now_clock()
        self.ghosts = [g for g in self.ghosts if now - g["t0"] < 0.6]
        self.click_pulses = [g for g in self.click_pulses if now - g["t"] < 0.55]

    def _update_hover(self) -> None:
        self.hover_id = None
        if not self.gestures_on or self.D is None:
            return
        for s, tr in self.engine.tracks.items():
            if not tr.pinched and s in self.ptr_s:
                p = self.ptr_s[s]
                h = render.pick(self.D, p[0], p[1], self.cfg["pick_tol"])
                if h:
                    self.hover_id = h
                    return

    def _update_drag(self, dt: float) -> None:
        d = self.drag
        tr = self.engine.tracks.get(d["slot"])
        if tr is None:
            return
        p = self.ptr_s[d["slot"]]
        if d["kind"] == "orbit":
            dx, dy = (p - d["ptr0"]) / np.array([self.W, self.H])
            self.cam.yaw = (d["yaw0"] - dx * 240.0) % 360.0
            self.cam.pitch = max(-80.0, min(85.0, d["pitch0"] + dy * 150.0))
            return
        lead = self.scene.get(d["lead"])
        if lead is None:
            self.drag = None
            return
        mode = d["mode"]
        if mode in ("2d", "3d"):
            if mode == "3d":
                lr = math.log(max(1e-4, tr.scale) / max(1e-4, d["hs0"]))
                dz = self.cfg["depth_deadzone"]
                eff = 0.0 if abs(lr) < dz else math.copysign(abs(lr) - dz, lr)
                lim = self.cam.dist * 0.6
                d["depth_off"] = max(-lim, min(lim, -eff * self.cfg["depth_gain"] * self.cam.dist * 0.12))
            o, r = self.cam.ray(p[0], p[1], self.W, self.H)
            pp, n = self._plane(lead.pos, d["depth_off"])
            h = ray_plane(o, r, pp, n)
            if h is None:
                return
            target = h + d["offset"]
            lim = self.scene.bounds_radius() * 4 + 60
            target = np.clip(target, -lim, lim)
            kk = 1 - math.exp(-dt * self.cfg["obj_smooth"])
            new = lead.pos + (target - lead.pos) * kk
            delta = new - lead.pos
            d["moved"] += float(np.linalg.norm(delta))
            for i in d["ids"]:
                ob = self.scene.get(i)
                if ob is not None:
                    ob.move_to(ob.pos + delta)
        elif mode == "rot":
            dx, dy = (p - d["ptr0"]) / np.array([self.W, self.H])
            for i in d["ids"]:
                ob = self.scene.get(i)
                if ob is not None:
                    ob.rot[1] = (d["rot0"][i][1] + dx * self.cfg["rot_gain"]) % 360
                    ob.rot[0] = (d["rot0"][i][0] + dy * self.cfg["rot_gain"]) % 360
        elif mode == "esc":
            dy = (p[1] - d["ptr0"][1]) / self.H
            f = math.exp(-dy * 2.6)
            for i in d["ids"]:
                ob = self.scene.get(i)
                if ob is not None:
                    ob.escala = np.clip(d["sc0"][i] * f, self.cfg["scale_min"], self.cfg["scale_max"])

    def _update_two(self, dt: float) -> None:
        w = self.two
        a, b = w["slots"]
        if a not in self.ptr_s or b not in self.ptr_s:
            return
        pa, pb = self.ptr_s[a], self.ptr_s[b]
        ratio = max(0.1, float(np.linalg.norm(pa - pb)) / w["d0"])
        ang = math.atan2(pb[1] - pa[1], pb[0] - pa[0])
        dang = math.degrees(math.atan2(math.sin(ang - w["ang0"]), math.cos(ang - w["ang0"])))
        kk = 1 - math.exp(-dt * 18)
        w["ratio_s"] += (ratio - w["ratio_s"]) * kk
        w["ang_s"] += (dang - w["ang_s"]) * kk
        r, g = w["ratio_s"], w["ang_s"]
        if not w["ids"]:                                  # sem objeto: controla a visão
            self.cam.dist = max(1.0, min(2000.0, w["cam0"][0] / r))
            self.cam.yaw = (w["cam0"][1] - g) % 360
            return
        for i in w["ids"]:
            ob = self.scene.get(i)
            if ob is None:
                continue
            if self.mode != "rot":
                ob.escala = np.clip(w["sc0"][i] * r, self.cfg["scale_min"], self.cfg["scale_max"])
            if self.mode != "esc":
                ob.rot[1] = (w["rot0"][i][1] - g) % 360

    def _update_trash(self, dt: float) -> None:
        tz = self.trash
        tz.flash = max(0.0, tz.flash - dt * 2.5)
        target, inside = 0.0, False
        if self.drag is not None and self.drag["kind"] == "obj" and self.drag["mode"] in ("2d", "3d") and self.D is not None:
            sc = self.D.screen.get(self.drag["lead"])
            if sc:
                cx, cy, r, _ = sc
                tcx, tcy = tz.center
                x, y, w, h = tz.rect
                m = r * 0.25 + 10
                inside = (x - m <= cx <= x + w + m) and (y - m <= cy <= y + h + m)
                dist = math.hypot(cx - tcx, cy - tcy)
                near, far = w * 0.55, w * 2.4 + r * 0.5
                target = max(0.0, min(1.0, 1 - (dist - near) / (far - near)))
                if inside:
                    target = 1.0
        tz.prox = target
        tz.lid += (target - tz.lid) * (1 - math.exp(-dt * 12))
        if inside:
            tz.t_inside += dt
        else:
            tz.t_inside = 0.0
        tz.inside = inside
        self.warn_ids = set(self.drag["ids"]) if (self.drag and inside and target > 0.55) else set()

    # ── comandos de voz ─────────────────────────────────────────────────────
    def _sel(self):
        return self.scene.selected()

    def cmd_select(self, nome: str | None = None) -> str:
        if nome:
            found = [o for o in self.scene.find(nome) if o.visivel and not o.fixo]
            if not found:
                return f"Não encontrei '{nome}' na simulação."
            o = found[0]
        elif self.hover_id and self.scene.get(self.hover_id):
            o = self.scene.get(self.hover_id)
        else:
            cands = self.scene.pickable()
            if not cands:
                return "Não há objetos selecionáveis."
            cx, cy = self.W / 2, self.H / 2
            sc = self.D.screen if self.D is not None else {}
            o = min(cands, key=lambda x: math.hypot(sc[x.id][0] - cx, sc[x.id][1] - cy) if x.id in sc else 1e9)
        ids = self.scene.unit_of(o.id) or [o.id]
        self.scene.select(ids)
        return f"Selecionado: {o.grupo}" + (f" ({len(ids)} partes)" if len(ids) > 1 else "") + "."

    def cmd_move(self, direcao: str, valor: float | None = None) -> str:
        sel = self._sel()
        if not sel:
            return "Nenhum objeto selecionado."
        eye, right, up, fwd = self.cam.basis()
        d = norm(direcao)
        vec = {"direita": right, "esquerda": -right, "cima": up, "subir": up, "baixo": -up, "descer": -up,
               "frente": -fwd, "perto": -fwd, "tras": fwd, "longe": fwd, "fundo": fwd}.get(d)
        if vec is None:
            return "Direção inválida (direita, esquerda, cima, baixo, perto, longe)."
        amt = float(valor) if valor else self.cam.dist * 0.12
        for o in sel:
            o.move_to(o.pos + vec * amt)
        return f"Movi {sel[0].grupo} para {d}."

    def cmd_scale(self, fator: float) -> str:
        sel = self._sel()
        if not sel:
            return "Nenhum objeto selecionado."
        f = max(0.05, min(20.0, float(fator)))
        for o in sel:
            o.escala = np.clip(o.escala * f, self.cfg["scale_min"], self.cfg["scale_max"])
        return f"{'Ampliei' if f > 1 else 'Reduzi'} {sel[0].grupo} para {f * 100:.0f}% do tamanho anterior."

    def cmd_rotate(self, graus: float, eixo: str = "y") -> str:
        sel = self._sel()
        if not sel:
            return "Nenhum objeto selecionado."
        ax = {"x": 0, "y": 1, "z": 2}.get(norm(eixo), 1)
        for o in sel:
            o.rot[ax] = (o.rot[ax] + float(graus)) % 360
        return f"Rotacionei {sel[0].grupo} em {float(graus):g} graus."

    def cmd_delete_selected(self) -> str:
        sel = self._sel()
        if not sel:
            return "Nenhum objeto selecionado para remover."
        names = sorted({o.grupo for o in sel})
        self._discard([o.id for o in sel], "voz")
        return f"Removi {', '.join(names)}. Posso desfazer se quiser."

    def cmd_undo(self) -> str:
        objs = self.scene.undo_delete()
        if not objs:
            return "Não há exclusões para desfazer."
        self.scene.select([o.id for o in objs])
        self._sound("select")
        return f"Restaurei {', '.join(sorted({o.grupo for o in objs}))} na posição anterior."

    def cmd_reset(self) -> str:
        self.drag = self.two = None
        self.scene.reset()
        h = self.scene.camera_hint
        if h:
            self.cam.set_state({"target": h["target"], "dist": h["dist"], "yaw": h["yaw"], "pitch": h["pitch"], "fov": self.cam.fov})
        return "Simulação reiniciada."

    def cmd_hide(self) -> str:
        sel = self._sel()
        if not sel:
            return "Nenhum objeto selecionado para ocultar."
        for o in sel:
            o.visivel = False
            o.selecionado = False
        self.scene.rev += 1
        return f"Ocultei {sel[0].grupo}."

    def cmd_show_all(self) -> str:
        n = 0
        for o in self.scene.objs.values():
            if not o.visivel and "erro" not in o.props:
                o.visivel = True
                n += 1
        self.scene.rev += 1
        return f"Restaurei {n} objeto(s) oculto(s)." if n else "Não há objetos ocultos."

    def cmd_mode(self, modo: str) -> str:
        m = {"2d": "2d", "plano": "2d", "3d": "3d", "rotacao": "rot", "rot": "rot", "girar": "rot",
             "escala": "esc", "esc": "esc", "tamanho": "esc"}.get(norm(modo))
        if not m:
            return "Modos: 2d, 3d, rotação, escala."
        self.mode = m
        return f"Modo {MODES[m]}."

    def cmd_select_mode(self, modo: str) -> str:
        m = {"unidade": "unidade", "objeto": "unidade", "inteiro": "unidade", "componente": "componente",
             "parte": "componente", "peca": "componente", "montagem": "montagem", "conjunto": "montagem"}.get(norm(modo))
        if not m:
            return "Seleção: unidade (objeto inteiro), componente (partes) ou montagem (conjunto)."
        self.scene.select_mode = m
        self.scene.clear_selection()
        return f"Seleção por {m}."

    def cmd_list(self) -> str:
        units: dict[str, int] = {}
        for o in self.scene.objs.values():
            if o.visivel and not o.fixo and o.kind in ("mesh", "particles"):
                units[o.grupo] = units.get(o.grupo, 0) + 1
        names = list(units)
        if not names:
            return "A simulação não tem objetos selecionáveis."
        extra = f" (e mais {len(names) - 40})" if len(names) > 40 else ""
        return f"{len(names)} objeto(s): " + ", ".join(names[:40]) + extra + "."

    def cmd_camera(self, acao: str, valor: float | None = None) -> str:
        a = norm(acao)
        if a in ("aproximar", "zoom_in", "mais_perto"):
            self.cam.zoom(1 + (float(valor) / 100 if valor else 0.3))
        elif a in ("afastar", "zoom_out", "mais_longe"):
            self.cam.zoom(1 / (1 + (float(valor) / 100 if valor else 0.3)))
        elif a in ("girar", "orbitar"):
            self.cam.orbit(float(valor or 30), 0)
        elif a in ("topo", "cima"):
            self.cam.pitch = 80
        elif a in ("lateral", "frente"):
            self.cam.pitch = 8
        elif a in ("resetar", "reset", "padrao"):
            h = self.scene.camera_hint
            if h:
                self.cam.set_state({"target": h["target"], "dist": h["dist"], "yaw": h["yaw"], "pitch": h["pitch"], "fov": self.cam.fov})
        elif a in ("focar", "foco"):
            sel = self._sel()
            if not sel:
                return "Selecione um objeto para focar."
            self.cam.target = sel[0].pos.copy()
            self.cam.dist = max(2.0, sel[0].radius() * 5)
        else:
            return "Câmera: aproximar, afastar, girar, topo, lateral, focar, resetar."
        return "Visão ajustada."

    def status(self) -> dict:
        sel = self._sel()
        return {"gestos": self.gestures_on, "modo": self.mode, "selecionados": sorted({o.grupo for o in sel}),
                "objetos": len([o for o in self.scene.objs.values() if o.visivel]),
                "maos": len(self.engine.tracks), "pinca": len(self.engine.pinched()),
                "lixeira": len(self.scene.lixeira)}
