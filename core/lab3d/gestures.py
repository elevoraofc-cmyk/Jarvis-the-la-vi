"""Reconhecimento de gestos a partir de pontos de referência das mãos (21 pontos MediaPipe).

Independente de câmera e de interface: recebe landmarks normalizados (x,y em 0..1) e
devolve eventos de pinça. Pensado para ser FLUIDO e ESTÁVEL:
  • razão de pinça normalizada pelo tamanho da mão (não depende da distância à câmera)
  • histerese (liga em 'pinch_on', desliga só acima de 'pinch_off') + confirmação por quadros
  • filtro One Euro no ponteiro (sem tremor parado, sem atraso em movimento rápido)
  • compensação de perdas curtas de rastreamento (mantém a pinça por 'hold_s')
"""
from __future__ import annotations

import math

import numpy as np

WRIST, THUMB_TIP, INDEX_TIP, MIDDLE_MCP, INDEX_MCP, PINKY_MCP = 0, 4, 8, 9, 5, 17

DEFAULTS = {
    "pinch_on": 0.30,        # razão polegar–indicador / tamanho da mão para fechar a pinça
    "pinch_off": 0.52,       # acima disso a pinça abre (histerese: off > on)
    "confirm_frames": 2,     # quadros seguidos abaixo de 'on' para confirmar
    "release_frames": 3,     # quadros seguidos acima de 'off' para soltar
    "release_min_s": 0.08,   # ...e pelo menos este tempo
    "hold_s": 0.40,          # perda de rastreamento tolerada com a pinça ativa
    "min_cutoff": 1.6,       # One Euro: menor = mais suave parado
    "beta": 10.0,            # One Euro: maior = menos atraso em movimento (coords 0..1 por s)
    "d_cutoff": 1.0,
    "deadband": 0.0010,      # ignora micro-movimentos do ponteiro (coords 0..1)
    "still_speed": 0.12,     # só aplica a zona morta quando a mão está quase parada (0..1 por s)
}


class OneEuro:
    """Filtro One Euro (Casiez et al., 2012) para um vetor."""

    def __init__(self, min_cutoff=1.6, beta=10.0, d_cutoff=1.0):
        self.mc, self.beta, self.dc = min_cutoff, beta, d_cutoff
        self.x = None
        self.dx = None
        self.t = None

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / max(dt, 1e-4))

    def reset(self):
        self.x = self.dx = self.t = None

    def __call__(self, v, t):
        v = np.asarray(v, float)
        if self.x is None:
            self.x, self.dx, self.t = v.copy(), np.zeros_like(v), t
            return v
        dt = max(1e-3, t - self.t)
        self.t = t
        d = (v - self.x) / dt
        self.dx = self.dx + self._alpha(self.dc, dt) * (d - self.dx)
        speed = float(np.linalg.norm(self.dx))
        a = self._alpha(self.mc + self.beta * speed, dt)
        self.x = self.x + a * (v - self.x)
        return self.x.copy()


def _d(a, b, aspect):
    return math.hypot((a[0] - b[0]) * aspect, a[1] - b[1])


def hand_size(lm, aspect: float = 1.0) -> float:
    """Tamanho da mão (média de comprimento e largura da palma) — isotrópico."""
    h = _d(lm[WRIST], lm[MIDDLE_MCP], aspect)
    w = _d(lm[INDEX_MCP], lm[PINKY_MCP], aspect) * 1.15
    return max(1e-4, 0.5 * (h + w))


def pinch_ratio(lm, aspect: float = 1.0) -> float:
    return _d(lm[THUMB_TIP], lm[INDEX_TIP], aspect) / hand_size(lm, aspect)


class HandTrack:
    def __init__(self, slot: int, cfg: dict):
        self.slot = slot
        self.cfg = cfg
        self.f = OneEuro(cfg["min_cutoff"], cfg["beta"], cfg["d_cutoff"])
        self.pinched = False
        self.ratio = 1.0
        self.ptr = np.zeros(2)          # ponteiro filtrado (câmera normalizada)
        self.raw = np.zeros(2)
        self.scale = 0.1                # tamanho da mão (proxy de profundidade), suavizado
        self.wrist = np.zeros(2)
        self.lm = None
        self.cnt_on = 0
        self.cnt_off = 0
        self.off_since = None
        self.missing_since = None
        self.last_seen = 0.0
        self.pinch_t0 = 0.0
        self.lost = False
        self._out = None

    def update(self, lm, t, aspect, ev: list) -> None:
        c = self.cfg
        lm = np.asarray(lm, float)
        self.lm = lm
        was_lost_long = self.missing_since is not None and (t - self.missing_since) > 0.15
        if self.missing_since is not None:
            if self.pinched:
                ev.append({"type": "reacquired", "hand": self.slot, "t": t})
            self.missing_since = None
            self.lost = False
        if was_lost_long:
            self.f.reset()
            self._out = None
        self.last_seen = t
        self.wrist = lm[WRIST][:2].copy()
        mid = (lm[THUMB_TIP][:2] + lm[INDEX_TIP][:2]) / 2.0
        # O cursor acompanha a ponta do indicador (posição natural de apontar).
        # A pinça continua sendo reconhecida pela distância polegar/indicador.
        pointer = lm[INDEX_TIP][:2]
        self.raw = pointer
        self.ptr = self.f(pointer, t)
        spd = float(np.linalg.norm(self.f.dx)) if self.f.dx is not None else 0.0
        if self._out is not None and spd < c["still_speed"] and float(np.linalg.norm(self.ptr - self._out)) < c["deadband"]:
            self.ptr = self._out.copy()
        else:
            self._out = self.ptr.copy()
        hs = hand_size(lm, aspect)
        self.scale = hs if self.scale <= 0.1 and not self.pinched else math.exp(0.7 * math.log(self.scale) + 0.3 * math.log(hs))
        self.ratio = pinch_ratio(lm, aspect)
        if not self.pinched:
            self.cnt_on = self.cnt_on + 1 if self.ratio < c["pinch_on"] else 0
            if self.cnt_on >= c["confirm_frames"]:
                self.pinched = True
                self.cnt_on = self.cnt_off = 0
                self.off_since = None
                self.pinch_t0 = t
                ev.append({"type": "pinch_start", "hand": self.slot, "t": t, "ptr": self.ptr.copy(), "scale": self.scale})
        else:
            if self.ratio > c["pinch_off"]:
                self.cnt_off += 1
                if self.off_since is None:
                    self.off_since = t
                if self.cnt_off >= c["release_frames"] and (t - self.off_since) >= c["release_min_s"]:
                    self.pinched = False
                    self.cnt_off = 0
                    self.off_since = None
                    ev.append({"type": "pinch_end", "hand": self.slot, "t": t, "ptr": self.ptr.copy(), "reason": "open"})
            else:
                self.cnt_off = 0
                self.off_since = None

    def miss(self, t, ev: list) -> bool:
        """Chamado quando a mão não foi detectada. True = remover a mão."""
        if self.missing_since is None:
            self.missing_since = t
        gone = t - self.missing_since
        if self.pinched and gone > self.cfg["hold_s"]:
            self.pinched = False
            ev.append({"type": "pinch_end", "hand": self.slot, "t": t, "ptr": self.ptr.copy(), "reason": "lost"})
        self.lost = True
        return gone > max(0.8, self.cfg["hold_s"] + 0.3)


class GestureEngine:
    def __init__(self, cfg: dict | None = None):
        self.cfg = {**DEFAULTS, **(cfg or {})}
        self.tracks: dict[int, HandTrack] = {}

    def reset(self):
        self.tracks.clear()

    def update(self, hands: list, t: float, aspect: float = 16 / 9) -> list:
        """hands: lista de arrays (21,2|3). Devolve lista de eventos."""
        ev: list = []
        free = dict(self.tracks)
        assigned: dict[int, np.ndarray] = {}
        # associa cada mão detectada à trilha mais próxima (pelo pulso)
        pairs = []
        for hi, lm in enumerate(hands):
            w = np.asarray(lm, float)[WRIST][:2]
            for s, tr in self.tracks.items():
                pairs.append((float(np.linalg.norm(w - tr.wrist)), hi, s))
        pairs.sort()
        used_h, used_s = set(), set()
        for dist, hi, s in pairs:
            if hi in used_h or s in used_s or dist > 0.30:
                continue
            used_h.add(hi)
            used_s.add(s)
            assigned[s] = np.asarray(hands[hi], float)
        for hi, lm in enumerate(hands):
            if hi in used_h:
                continue
            s = next(i for i in range(8) if i not in self.tracks)
            self.tracks[s] = HandTrack(s, self.cfg)
            assigned[s] = np.asarray(lm, float)
            ev.append({"type": "hand_found", "hand": s, "t": t})
        for s, tr in list(self.tracks.items()):
            if s in assigned:
                tr.update(assigned[s], t, aspect, ev)
            elif tr.miss(t, ev):
                del self.tracks[s]
                ev.append({"type": "hand_gone", "hand": s, "t": t})
        return ev

    def pinched(self) -> list[HandTrack]:
        return [tr for tr in self.tracks.values() if tr.pinched]
