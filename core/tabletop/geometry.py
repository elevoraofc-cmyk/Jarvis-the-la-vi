"""Geometria da mesa projetada: homografia câmera -> superfície e medidas planares em cm."""
from __future__ import annotations

import numpy as np


class TableCalibration:
    """Mapeia pontos normalizados da câmera para a área retangular projetada."""

    def __init__(self):
        self.matrix = None
        self.width_cm = 60.0
        self.height_cm = 40.0

    @property
    def ready(self) -> bool:
        return self.matrix is not None

    def reset(self) -> None:
        self.matrix = None

    def set_dimensions(self, width_cm: float, height_cm: float) -> None:
        width_cm, height_cm = float(width_cm), float(height_cm)
        if not (10 <= width_cm <= 300 and 10 <= height_cm <= 200):
            raise ValueError("Dimensões fora do intervalo permitido (largura 10–300 cm; altura 10–200 cm).")
        self.width_cm, self.height_cm = width_cm, height_cm

    def fit(self, camera_points) -> bool:
        """Quatro toques físicos na ordem: superior esquerdo, superior direito,
        inferior direito, inferior esquerdo.
        """
        src = np.asarray(camera_points, dtype=np.float64)
        if src.shape != (4, 2) or not np.isfinite(src).all():
            raise ValueError("A calibração exige exatamente quatro pontos válidos.")
        if np.any(src < -0.08) or np.any(src > 1.08):
            raise ValueError("Um ponto ficou fora da área visível da câmera.")
        if min(np.linalg.norm(src[i] - src[j]) for i in range(4) for j in range(i)) < 0.025:
            raise ValueError("Dois pontos ficaram próximos demais. Refaça os quatro toques.")
        crosses = []
        for i in range(4):
            a, b, c = src[i], src[(i + 1) % 4], src[(i + 2) % 4]
            crosses.append(float(np.cross(b - a, c - b)))
        if not (all(v > 1e-5 for v in crosses) or all(v < -1e-5 for v in crosses)):
            raise ValueError("Os cantos precisam formar um quadrilátero sem cruzamentos. Refaça na ordem indicada.")

        dst = np.asarray([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float64)
        try:
            import cv2
            matrix = cv2.getPerspectiveTransform(src.astype(np.float32), dst.astype(np.float32))
        except ImportError:
            matrix = self._dlt(src, dst)
        if not np.isfinite(matrix).all() or abs(float(np.linalg.det(matrix))) < 1e-12:
            raise ValueError("Não foi possível calcular a calibração. Confira os quatro pontos.")
        self.matrix = matrix
        return True

    @staticmethod
    def _dlt(src, dst):
        rows = []
        for (x, y), (u, v) in zip(src, dst):
            rows.extend([[-x, -y, -1, 0, 0, 0, u*x, u*y, u],
                         [0, 0, 0, -x, -y, -1, v*x, v*y, v]])
        _, _, vt = np.linalg.svd(np.asarray(rows, dtype=np.float64))
        h = vt[-1].reshape(3, 3)
        scale = h[2, 2] if abs(h[2, 2]) > 1e-12 else np.linalg.norm(h)
        return h / scale

    def map_point(self, point):
        if not self.ready:
            return None
        x, y = map(float, point)
        q = self.matrix @ np.asarray([x, y, 1.0])
        if abs(q[2]) < 1e-9:
            return None
        return float(q[0] / q[2]), float(q[1] / q[2])

    def distance_cm(self, a, b):
        pa, pb = self.map_point(a), self.map_point(b)
        if pa is None or pb is None:
            return None
        dx = (pa[0] - pb[0]) * self.width_cm
        dy = (pa[1] - pb[1]) * self.height_cm
        return float(np.hypot(dx, dy))
