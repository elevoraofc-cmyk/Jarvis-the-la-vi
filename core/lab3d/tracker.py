"""Rastreador de mãos (MediaPipe) alimentado pela câmera QUE O JARVIS JÁ MANTÉM ABERTA.

Não abre câmera, não pede permissão, não cria janela de vídeo: lê o último quadro cru de
actions.screen_processor (modo 'boost', ligado só enquanto o controle gestual está ativo).
Desativado = nenhuma thread, nenhum modelo carregado, nenhum processamento.
"""
from __future__ import annotations

import threading
import time
import urllib.request
from pathlib import Path

import numpy as np

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/"
             "hand_landmarker.task")
MODEL_PATH = Path(__file__).resolve().parents[2] / "config" / "models" / "hand_landmarker.task"


def ensure_model(path: Path = MODEL_PATH, url: str = MODEL_URL, timeout: int = 90) -> Path:
    if path.exists() and path.stat().st_size > 1_000_000:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r, open(tmp, "wb") as f:
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
        if tmp.stat().st_size < 1_000_000:
            raise RuntimeError("arquivo baixado incompleto")
        tmp.replace(path)
        return path
    except Exception as e:
        try:
            tmp.unlink()
        except Exception:
            pass
        raise RuntimeError(f"não consegui baixar o modelo de mãos ({e}). Baixe manualmente {url} e salve em {path}")


class MediaPipeHands:
    """Detector de mãos. Usa a API clássica se existir; senão a API Tasks (baixa o modelo uma vez)."""

    def __init__(self, num_hands: int = 2, conf: float = 0.30):
        try:
            import mediapipe as mp
        except ImportError:
            raise RuntimeError("O MediaPipe não está instalado. Rode: pip install mediapipe")
        self._mp = mp
        self._legacy = None
        self._task = None
        if hasattr(mp, "solutions") and hasattr(mp.solutions, "hands"):
            self._legacy = mp.solutions.hands.Hands(static_image_mode=False, max_num_hands=num_hands, model_complexity=0,
                                                    min_detection_confidence=conf, min_tracking_confidence=0.38)
        else:
            from mediapipe.tasks import python as mpp
            from mediapipe.tasks.python import vision
            path = ensure_model()
            opts = vision.HandLandmarkerOptions(
                base_options=mpp.BaseOptions(model_asset_path=str(path)), running_mode=vision.RunningMode.VIDEO,
                num_hands=num_hands, min_hand_detection_confidence=conf, min_hand_presence_confidence=0.38,
                min_tracking_confidence=0.38)
            self._task = vision.HandLandmarker.create_from_options(opts)
        self._last_ms = 0

    def detect(self, bgr: np.ndarray) -> list[np.ndarray]:
        import cv2
        rgb = np.ascontiguousarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        if self._legacy is not None:
            res = self._legacy.process(rgb)
            hands = []
            for h in (res.multi_hand_landmarks or []):
                pts = np.array([[p.x, p.y, p.z] for p in h.landmark], dtype=np.float32)
                if pts.shape == (21, 3) and np.isfinite(pts).all() and np.all((pts[:, :2] >= -0.08) & (pts[:, :2] <= 1.08)):
                    # Rejeita detecções minúsculas/espúrias muito longe da câmera.
                    span = np.ptp(pts[:, :2], axis=0)
                    if float(span[0] * span[1]) >= 0.0010:
                        hands.append(pts)
            return hands
        ms = max(self._last_ms + 1, int(time.monotonic() * 1000))
        self._last_ms = ms
        img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        res = self._task.detect_for_video(img, ms)
        hands = []
        for h in (res.hand_landmarks or []):
            pts = np.array([[p.x, p.y, p.z] for p in h], dtype=np.float32)
            if pts.shape == (21, 3) and np.isfinite(pts).all() and np.all((pts[:, :2] >= -0.08) & (pts[:, :2] <= 1.08)):
                span = np.ptp(pts[:, :2], axis=0)
                if float(span[0] * span[1]) >= 0.0010:
                    hands.append(pts)
        return hands

    def close(self) -> None:
        for o in (self._legacy, self._task):
            try:
                if o is not None:
                    o.close()
            except Exception:
                pass


class HandTracker:
    """Thread que lê quadros da câmera existente e publica as mãos detectadas."""

    def __init__(self, detector_factory=None, frame_source=None, camera_boost=None, camera_start=None):
        self._det_factory = detector_factory or MediaPipeHands
        self._source = frame_source
        self._boost = camera_boost
        self._cam_start = camera_start
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._latest = None
        self._seen = 0
        self.fps = 0.0
        self.error = ""
        self.frames = 0

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _hooks(self):
        if self._source is None:
            # Reutiliza a câmera frontal já gerenciada pelo JARVIS; não existe
            # uma segunda câmera dedicada à sistema de câmera secundária.
            from actions.screen_processor import (
                latest_bgr_frame, camera_boost, start_background_camera
            )
            self._source = latest_bgr_frame
            self._boost = camera_boost
            self._cam_start = lambda: start_background_camera()[0]
        return self._source, self._boost, self._cam_start

    def start(self) -> tuple[bool, str]:
        if self.running:
            return True, "Reconhecimento de gestos já está ativo."
        self.error = ""
        try:
            source, boost, cam_start = self._hooks()
            det = self._det_factory()                       # falha cedo (sem MediaPipe/modelo)
        except Exception as e:
            return False, str(e)
        try:
            if cam_start:
                camera_result = cam_start()
                if isinstance(camera_result, tuple):
                    camera_ok, camera_msg = camera_result
                else:
                    camera_ok, camera_msg = bool(camera_result), "A câmera do JARVIS está desligada e não consegui ligá-la."
                if not camera_ok:
                    det.close()
                    return False, str(camera_msg)
        except Exception as e:
            det.close()
            return False, f"Erro ao acessar a câmera do JARVIS: {e}"
        self._stop.clear()
        self._latest = None
        self._seen = 0
        self.frames = 0
        if boost:
            boost(True)
        self._thread = threading.Thread(target=self._loop, args=(det, source), daemon=True, name="lab3d-hands")
        self._thread.start()
        return True, "Reconhecimento de gestos ativado."

    def _loop(self, det, source) -> None:
        last_seq, t_fps, n_fps = -1, time.monotonic(), 0
        try:
            while not self._stop.is_set():
                item = source()
                if item is None or item[0] == last_seq:
                    self._stop.wait(0.004)
                    continue
                last_seq, frame = item
                try:
                    hands = det.detect(frame)
                except Exception as e:
                    self.error = f"falha no rastreamento: {e}"
                    hands = []
                now = time.monotonic()
                h, w = frame.shape[:2]
                with self._lock:
                    self._latest = (last_seq, now, hands, w / max(1, h))
                self.frames += 1
                n_fps += 1
                if now - t_fps >= 1.0:
                    self.fps, t_fps, n_fps = n_fps / (now - t_fps), now, 0
        finally:
            try:
                det.close()
            except Exception:
                pass

    def poll(self):
        """Resultado mais novo ainda não consumido: (t, [landmarks], aspecto) ou None."""
        with self._lock:
            it = self._latest
        if it is None or it[0] == self._seen:
            return None
        self._seen = it[0]
        return it[1], it[2], it[3]

    def stop(self) -> None:
        self._stop.set()
        th = self._thread
        if th is not None and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=2.0)
        self._thread = None
        self._source = None
        try:
            if self._boost:
                self._boost(False)
        except Exception:
            pass
        self._latest = None
        self.fps = 0.0
