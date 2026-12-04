"""Local face verification for JARVIS using OpenCV Zoo YuNet + SFace.

Only a normalized face embedding is stored. Camera frames and face crops are
kept in memory and are never written to disk.
"""
from __future__ import annotations

import time
import urllib.request
from pathlib import Path

import numpy as np

_BASE = Path(__file__).resolve().parent.parent
_MODEL_DIR = _BASE / "config" / "face_models"
_DETECTOR_PATH = _MODEL_DIR / "face_detection_yunet_2023mar.onnx"
_RECOGNIZER_PATH = _MODEL_DIR / "face_recognition_sface_2021dec.onnx"
_PROFILE_PATH = _BASE / "config" / "face_profile.npz"
_DETECTOR_URL = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
_RECOGNIZER_URL = "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx"
# OpenCV's documented cosine threshold is about 0.363. A slightly stricter
# value reduces accidental matches; real-world lighting still needs testing.
FACE_THRESHOLD = 0.42


def _download(url: str, target: Path, min_bytes: int) -> None:
    if target.exists() and target.stat().st_size >= min_bytes:
        return
    _MODEL_DIR.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    try:
        urllib.request.urlretrieve(url, tmp)
        if tmp.stat().st_size < min_bytes:
            raise RuntimeError(f"download incompleto: {target.name}")
        tmp.replace(target)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass


class FaceGate:
    def __init__(self):
        self._detector = None
        self._recognizer = None
        self._profile: np.ndarray | None = None
        self._last_check = 0.0
        self._last_result = (False, 0.0)
        self._prev_mouth_crop = None
        self._mouth_motion_until = 0.0
        self._mouth_motion_score = 0.0
        self._load_profile_only()

    @property
    def has_profile(self) -> bool:
        return self._profile is not None

    def _load_profile_only(self):
        if not _PROFILE_PATH.exists():
            return
        try:
            data = np.load(_PROFILE_PATH, allow_pickle=False)
            vector = np.asarray(data["embedding"], dtype=np.float32).reshape(-1)
            norm = float(np.linalg.norm(vector))
            if norm > 0.1 and vector.size > 0:
                self._profile = vector / norm
        except Exception as exc:
            print(f"[FaceID] Perfil facial ilegível: {exc}")

    def _load_models(self):
        if self._detector is not None and self._recognizer is not None:
            return
        import cv2
        _download(_DETECTOR_URL, _DETECTOR_PATH, 100_000)
        _download(_RECOGNIZER_URL, _RECOGNIZER_PATH, 5_000_000)
        self._detector = cv2.FaceDetectorYN.create(
            str(_DETECTOR_PATH), "", (320, 320), 0.85, 0.3, 5000
        )
        self._recognizer = cv2.FaceRecognizerSF.create(
            str(_RECOGNIZER_PATH), ""
        )

    def embedding_from_jpeg(self, image_bytes: bytes) -> np.ndarray | None:
        import cv2
        self._load_models()
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None or frame.size == 0:
            return None
        h, w = frame.shape[:2]
        self._detector.setInputSize((w, h))
        _ok, faces = self._detector.detect(frame)
        if faces is None or len(faces) != 1:
            return None
        face = faces[0]
        # Reject tiny/low-confidence detections; the enrollment/verification
        # must contain one clearly visible face, not a crowd or background.
        if float(face[-1]) < 0.85 or float(face[2] * face[3]) < (w * h * 0.025):
            return None
        aligned = self._recognizer.alignCrop(frame, face)
        feature = np.asarray(self._recognizer.feature(aligned), dtype=np.float32).reshape(-1)
        norm = float(np.linalg.norm(feature))
        if norm < 1e-8:
            return None
        return feature / norm

    def enroll_from_camera(self, seconds: float = 9.0) -> tuple[bool, str]:
        """Collect multiple fresh frames; save only the averaged embedding."""
        from actions.screen_processor import _BACKGROUND_CAMERA
        self._load_models()
        samples: list[np.ndarray] = []
        started = time.monotonic()
        last_sample = 0.0
        while time.monotonic() - started < seconds:
            latest = _BACKGROUND_CAMERA.latest()
            now = time.monotonic()
            if latest and now - last_sample >= 0.30:
                try:
                    emb = self.embedding_from_jpeg(latest[0])
                    if emb is not None:
                        samples.append(emb)
                        last_sample = now
                except Exception as exc:
                    return False, f"Não consegui analisar a câmera: {str(exc)[:100]}"
            time.sleep(0.06)
        if len(samples) < 8:
            return False, (f"Consegui capturar apenas {len(samples)} amostras válidas. "
                           "Olhe para a câmera, aproxime-se e tente novamente com boa iluminação.")
        matrix = np.stack(samples)
        centroid = matrix.mean(axis=0)
        norm = float(np.linalg.norm(centroid))
        if norm < 1e-8:
            return False, "O cadastro facial não ficou consistente. Tente novamente."
        centroid = centroid / norm
        _PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(_PROFILE_PATH, embedding=centroid.astype(np.float32))
        self._profile = centroid.astype(np.float32)
        return True, f"Rosto cadastrado com {len(samples)} amostras. O modelo guardou apenas a representação matemática do rosto, não as fotos."

    @property
    def mouth_active_recent(self) -> bool:
        """Recent mouth movement in the recognized face; corroboration only."""
        return time.monotonic() < self._mouth_motion_until

    def _update_mouth_motion(self, image_bytes: bytes) -> None:
        """Measure motion in the aligned mouth area without saving camera frames."""
        try:
            import cv2
            arr = np.frombuffer(image_bytes, dtype=np.uint8)
            frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if frame is None or frame.size == 0:
                return
            h, w = frame.shape[:2]
            self._detector.setInputSize((w, h))
            _ok, faces = self._detector.detect(frame)
            if faces is None or len(faces) != 1 or float(faces[0][-1]) < 0.85:
                self._prev_mouth_crop = None
                return
            aligned = self._recognizer.alignCrop(frame, faces[0])
            # YuNet/SFace aligned crop is 112x112; lower central region contains lips.
            mouth = cv2.cvtColor(aligned[64:98, 22:90], cv2.COLOR_BGR2GRAY)
            mouth = cv2.resize(mouth, (68, 34), interpolation=cv2.INTER_AREA)
            mouth = cv2.GaussianBlur(mouth, (3, 3), 0)
            if self._prev_mouth_crop is not None:
                delta = float(np.mean(cv2.absdiff(mouth, self._prev_mouth_crop))) / 255.0
                self._mouth_motion_score = delta
                # A brief hold smooths over camera frame cadence; this never authenticates alone.
                if delta >= 0.026:
                    self._mouth_motion_until = time.monotonic() + 0.9
            self._prev_mouth_crop = mouth
        except Exception:
            # Camera motion analysis is optional; voice and face verification remain available.
            self._prev_mouth_crop = None

    def verify_latest(self, min_interval: float = 0.45) -> tuple[bool, float]:
        """Verify the latest camera frame. Cache very briefly to reduce CPU use."""
        if self._profile is None:
            return False, 0.0
        now = time.monotonic()
        if now - self._last_check < min_interval:
            return self._last_result
        self._last_check = now
        try:
            from actions.screen_processor import _BACKGROUND_CAMERA
            latest = _BACKGROUND_CAMERA.latest()
            if not latest:
                self._last_result = (False, 0.0)
                return self._last_result
            self._update_mouth_motion(latest[0])
            emb = self.embedding_from_jpeg(latest[0])
            if emb is None:
                self._last_result = (False, 0.0)
                return self._last_result
            score = float(np.dot(emb, self._profile))
            self._last_result = (score >= FACE_THRESHOLD, score)
            return self._last_result
        except Exception as exc:
            print(f"[FaceID] Verificação indisponível: {exc}")
            self._last_result = (False, 0.0)
            return self._last_result

    def delete_profile(self) -> str:
        self._profile = None
        self._last_result = (False, 0.0)
        self._prev_mouth_crop = None
        self._mouth_motion_until = 0.0
        try:
            _PROFILE_PATH.unlink(missing_ok=True)
        except Exception as exc:
            return f"Não consegui apagar o cadastro facial: {exc}"
        return "Cadastro facial apagado."


_GATE: FaceGate | None = None

def get_face_gate() -> FaceGate:
    global _GATE
    if _GATE is None:
        _GATE = FaceGate()
    return _GATE
