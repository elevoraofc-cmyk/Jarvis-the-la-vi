"""Geometria da mesa projetada: calibração câmera -> superfície e medidas em cm."""
from __future__ import annotations
import numpy as np


class TableCalibration:
    """Homografia de quatro pontos da webcam para coordenadas normalizadas da mesa."""

    def __init__(self):
        self.matrix = None
        self.width_cm = 60.0
        self.height_cm = 40.0

    @property
    def ready(self):
        return self.matrix is not None

    def set_dimensions(self, width_cm: float, height_cm: float):
        width_cm, height_cm = float(width_cm), float(height_cm)
        if not (10 <= width_cm <= 300 and 10 <= height_cm <= 200):
            raise ValueError("Dimensões fora do intervalo permitido (largura 10–300 cm; altura 10–200 cm).")
        self.width_cm, self.height_cm = width_cm, height_cm

    def fit(self, camera_points):
        """camera_points: quatro pontos (x,y) normalizados, na ordem TL, TR, BR, BL."""
        src = np.asarray(camera_points, dtype=np.float64)
        if src.shape != (4, 2) or not np.isfinite(src).all():
            raise ValueError("A calibração exige exatamente quatro pontos válidos.")
        if np.linalg.matrix_rank(np.column_stack((src, np.ones(4)))) < 3:
            raise ValueError("Os pontos de calibração são coincidentes ou colineares.")
        dst = np.asarray([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float64)
        try:
            import cv2
            self.matrix = cv2.getPerspectiveTransform(src.astype(np.float32), dst.astype(np.float32))
        except ImportError:
            self.matrix = self._dlt(src, dst)
        if not np.isfinite(self.matrix).all():
            self.matrix = None
            raise ValueError("Não foi possível calcular a calibração.")
        return True

    @staticmethod
    def _dlt(src, dst):
        rows = []
        for (x, y), (u, v) in zip(src, dst):
            rows.extend([[-x, -y, -1, 0, 0, 0, u*x, u*y, u],
                         [0, 0, 0, -x, -y, -1, v*x, v*y, v]])
        _, _, vt = np.linalg.svd(np.asarray(rows, dtype=np.float64))
        h = vt[-1].reshape(3, 3)
        return h / (h[2, 2] or 1.0)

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
        return float((dx*dx + dy*dy) ** 0.5)
