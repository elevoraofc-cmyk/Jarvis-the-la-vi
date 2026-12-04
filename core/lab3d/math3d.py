"""Câmera orbital e projeção em perspectiva (numpy). Y para cima."""
from __future__ import annotations

import math

import numpy as np


def rot_matrix(rx: float, ry: float, rz: float) -> np.ndarray:
    """Graus. R = Ry @ Rx @ Rz  (Z primeiro, depois X, por último Y)."""
    a, b, c = math.radians(rx), math.radians(ry), math.radians(rz)
    ca, sa, cb, sb, cc, sc = math.cos(a), math.sin(a), math.cos(b), math.sin(b), math.cos(c), math.sin(c)
    Rx = np.array([[1, 0, 0], [0, ca, -sa], [0, sa, ca]])
    Ry = np.array([[cb, 0, sb], [0, 1, 0], [-sb, 0, cb]])
    Rz = np.array([[cc, -sc, 0], [sc, cc, 0], [0, 0, 1]])
    return Ry @ Rx @ Rz


def euler_for_direction(d) -> tuple[float, float, float]:
    """Euler (graus) que leva o eixo Y local para a direção d."""
    d = np.asarray(d, float)
    n = np.linalg.norm(d)
    if n < 1e-9:
        return 0.0, 0.0, 0.0
    d = d / n
    rx = math.degrees(math.acos(max(-1.0, min(1.0, d[1]))))
    ry = math.degrees(math.atan2(d[0], d[2]))
    return rx, ry, 0.0


class Camera:
    NEAR = 0.05

    def __init__(self, target=(0, 0, 0), dist=14.0, yaw=35.0, pitch=26.0, fov=50.0):
        self.target = np.array(target, float)
        self.dist = float(dist)
        self.yaw = float(yaw)
        self.pitch = float(pitch)
        self.fov = float(fov)

    def state(self) -> dict:
        return {"target": self.target.tolist(), "dist": self.dist, "yaw": self.yaw,
                "pitch": self.pitch, "fov": self.fov}

    def set_state(self, s: dict) -> None:
        self.target = np.array(s["target"], float)
        self.dist, self.yaw, self.pitch, self.fov = s["dist"], s["yaw"], s["pitch"], s["fov"]

    def basis(self):
        y, p = math.radians(self.yaw), math.radians(max(-85, min(85, self.pitch)))
        eye = self.target + self.dist * np.array([math.cos(p) * math.sin(y), math.sin(p), math.cos(p) * math.cos(y)])
        fwd = self.target - eye
        fwd /= np.linalg.norm(fwd)
        right = np.cross(fwd, [0, 1, 0])
        right /= np.linalg.norm(right)
        up = np.cross(right, fwd)
        return eye, right, up, fwd

    def focal(self, H: float) -> float:
        return (H / 2.0) / math.tan(math.radians(self.fov) / 2.0)

    def project(self, P: np.ndarray, W: float, H: float):
        """P (N,3) -> (sx, sy, z) arrays. z = profundidade ao longo da câmera."""
        eye, right, up, fwd = self.basis()
        rel = P - eye
        x, y, z = rel @ right, rel @ up, rel @ fwd
        zc = np.maximum(z, 1e-6)
        f = self.focal(H)
        return W / 2.0 + f * x / zc, H / 2.0 - f * y / zc, z

    def ray(self, sx: float, sy: float, W: float, H: float):
        eye, right, up, fwd = self.basis()
        f = self.focal(H)
        d = fwd + right * ((sx - W / 2.0) / f) + up * (-(sy - H / 2.0) / f)
        return eye, d / np.linalg.norm(d)

    def orbit(self, dyaw: float, dpitch: float) -> None:
        self.yaw = (self.yaw + dyaw) % 360.0
        self.pitch = max(-80.0, min(85.0, self.pitch + dpitch))

    def zoom(self, factor: float) -> None:
        self.dist = max(1.0, min(2000.0, self.dist / max(1e-3, factor)))


def ray_plane(o, d, p0, n):
    """Interseção raio-plano; None se quase paralelo ou atrás."""
    den = float(np.dot(d, n))
    if abs(den) < 0.04:
        return None
    t = float(np.dot(p0 - o, n)) / den
    if t < 0:
        return None
    return o + d * t
