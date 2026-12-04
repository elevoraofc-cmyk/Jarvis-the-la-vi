"""
Screen & webcam capture for JARVIS vision.

Provides the two capture entry points main.py uses — `_capture_screen()` and
`_capture_camera()` — plus their helpers (compression, camera auto-detection,
config access). main.py grabs a frame here on demand, then injects it into the
main Gemini Live session; there is no separate vision session here.
"""
from __future__ import annotations

import io
import json
import sys
import threading
import time
from pathlib import Path

import numpy as np

try:
    import cv2
    _CV2 = True
except ImportError:
    _CV2 = False

try:
    import mss
    import mss.tools
    _MSS = True
except ImportError:
    _MSS = False

try:
    import PIL.Image
    _PIL = True
except ImportError:
    _PIL = False


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


_BASE        = _base_dir()
_CONFIG_PATH = _BASE / "config" / "api_keys.json"


def _load_config() -> dict:
    try:
        return json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_config_key(key: str, value) -> None:
    try:
        cfg = _load_config()
        cfg[key] = value
        _CONFIG_PATH.write_text(json.dumps(cfg, indent=4), encoding="utf-8")
    except Exception as e:
        print(f"[Vision] ⚠️  Could not save config key '{key}': {e}")


def _get_os() -> str:
    return _load_config().get("os_system", "windows").lower()


_IMG_MAX_W = 1280
_IMG_MAX_H = 720
_JPEG_Q    = 82


def _compress(img_bytes: bytes, source_format: str = "PNG") -> tuple[bytes, str]:
    if not _PIL:
        return img_bytes, f"image/{source_format.lower()}"

    try:
        img = PIL.Image.open(io.BytesIO(img_bytes)).convert("RGB")
        img.thumbnail((_IMG_MAX_W, _IMG_MAX_H), PIL.Image.BILINEAR)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=_JPEG_Q, optimize=False)
        return buf.getvalue(), "image/jpeg"
    except Exception as e:
        print(f"[Vision] ⚠️  Image compress failed: {e}")
        return img_bytes, f"image/{source_format.lower()}"


def _capture_screen() -> tuple[bytes, str]:

    if not _MSS:
        raise RuntimeError("mss is not installed. Run: pip install mss")

    with mss.mss() as sct:
        monitors = sct.monitors          # [0] = all combined, [1..n] = real screens
        target   = monitors[1] if len(monitors) > 1 else monitors[0]
        shot     = sct.grab(target)
        png      = mss.tools.to_png(shot.rgb, shot.size)

    return _compress(png, "PNG")


def _cv2_backend() -> int:
    """Return the best OpenCV camera backend for the current OS."""
    if not _CV2:
        return 0
    os_name = _get_os()
    if os_name == "windows":
        return cv2.CAP_DSHOW
    if os_name == "mac":
        return cv2.CAP_AVFOUNDATION
    return cv2.CAP_ANY


def _probe_camera(index: int, backend: int, warmup: int = 5) -> bool:

    if not _CV2:
        return False
    cap = cv2.VideoCapture(index, backend)
    if not cap.isOpened():
        cap.release()
        return False
    for _ in range(warmup):
        cap.read()
    ret, frame = cap.read()
    cap.release()
    if not ret or frame is None:
        return False
    return bool(np.mean(frame) > 8)


def _detect_camera_index() -> int:

    backend = _cv2_backend()
    print("[Vision] 🔍 Auto-detecting camera...")
    for idx in range(6):
        if _probe_camera(idx, backend):
            print(f"[Vision] ✅ Camera found at index {idx}")
            _save_config_key("camera_index", idx)
            return idx
        print(f"[Vision] ⚠️  Camera index {idx}: no usable frame")

    print("[Vision] ⚠️  No camera found — defaulting to index 0")
    _save_config_key("camera_index", 0)
    return 0


def _get_camera_index() -> int:
    cfg = _load_config()
    if "camera_index" in cfg:
        return int(cfg["camera_index"])
    return _detect_camera_index()


class _BackgroundCamera:
    """Keeps the webcam open and retains only the newest compressed frame.

    Frames stay in local memory. They are sent to Gemini only when JARVIS
    explicitly requests a camera analysis for the current user turn.
    """
    def __init__(self):
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._latest = None
        self._running = False
        self._error = ""
        # Modo "gestos" (JARVIS 3D LAB): guarda também o quadro cru, para o rastreador de mãos
        # ler da MESMA câmera, sem abrir outra. Desligado por padrão: custo zero quando inativo.
        self._boost = False
        self._raw = None
        self._raw_seq = 0
        self._fps_boosted = False
        self._n = 0

    def start(self, timeout: float = 12.0) -> tuple[bool, str]:
        """Abre a webcam e só confirma sucesso depois de receber um quadro real."""
        if not _CV2:
            return False, "OpenCV não está instalado. Execute: pip install opencv-python"
        with self._lock:
            # _running sozinho não prova que a câmera está transmitindo.
            if self._running and self._latest is not None:
                return True, "Câmera ativa e transmitindo imagem."
            if self._thread is not None and self._thread.is_alive():
                thread_alive = True
            else:
                thread_alive = False
                self._stop.clear()
                self._latest = None
                self._raw = None
                self._error = ""
                self._running = False
                self._thread = threading.Thread(
                    target=self._worker, daemon=True, name="jarvis-background-camera"
                )
                self._thread.start()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                if self._running and self._latest is not None:
                    return True, "Câmera ativada e imagem recebida."
                error = self._error
                alive = self._thread is not None and self._thread.is_alive()
            if error and not alive:
                return False, error
            time.sleep(0.1)
        return False, "A câmera não entregou nenhuma imagem dentro do prazo. Confira a permissão de câmera do Windows e feche outros aplicativos que possam estar usando-a."

    def _worker(self):
        cap = None
        last_error = "Nenhum dispositivo de câmera entregou imagem."
        try:
            # Prefer the notebook built-in webcam (normally index 0). Do not
            # trust a persisted index: it may point to a USB/table camera.
            # Scan in order and only persist after a real frame is received.
            indices = [0, 1, 2, 3]
            if _get_os() == "windows":
                backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY]
            else:
                backends = [_cv2_backend(), cv2.CAP_ANY]
            # Tenta a câmera integrada por diferentes drivers do Windows.
            # Cada tentativa é liberada antes da próxima para não deixar o dispositivo preso.
            for backend in backends:
                for index in indices:
                    if self._stop.is_set():
                        return
                    candidate = None
                    try:
                        candidate = cv2.VideoCapture(index, backend)
                        if not candidate.isOpened():
                            last_error = f"Não abriu índice {index} (backend {backend})."
                            continue
                        candidate.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                        candidate.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                        candidate.set(cv2.CAP_PROP_FPS, 15)
                        frame = None
                        # Exige quadros válidos; abrir o handle não é suficiente.
                        for _ in range(18):
                            if self._stop.is_set():
                                return
                            ok, test_frame = candidate.read()
                            if ok and test_frame is not None and getattr(test_frame, "size", 0):
                                frame = test_frame
                                break
                            time.sleep(0.12)
                        if frame is not None:
                            cap = candidate
                            candidate = None
                            _save_config_key("camera_index", index)
                            with self._lock:
                                self._running = True
                                self._error = ""
                            # Publica o primeiro quadro imediatamente: status ativo significa imagem real.
                            self._publish_frame(frame)
                            break
                        last_error = f"Índice {index} abriu, mas não forneceu imagem."
                    except Exception as exc:
                        last_error = f"Falha no índice {index}: {exc}"
                    finally:
                        if candidate is not None:
                            try:
                                candidate.release()
                            except Exception:
                                pass
                if cap is not None:
                    break
            if cap is None:
                with self._lock:
                    self._error = last_error + " Verifique Configurações do Windows > Privacidade e segurança > Câmera e permita acesso a aplicativos da área de trabalho."
                return

            failed_reads = 0
            while not self._stop.is_set():
                ok, frame = cap.read()
                if not ok or frame is None:
                    failed_reads += 1
                    if failed_reads >= 45:
                        with self._lock:
                            self._error = "A câmera parou de fornecer imagens. Tente desligar e ligar a câmera novamente."
                        break
                    self._stop.wait(0.08)
                    continue
                failed_reads = 0
                self._publish_frame(frame)
                self._stop.wait(0.003 if self._boost else 0.04)
        except Exception as exc:
            with self._lock:
                self._error = f"Erro ao iniciar a webcam: {exc}"
        finally:
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
            with self._lock:
                self._running = False
                self._latest = None
                self._raw = None

    def _publish_frame(self, frame):
        """Atualiza os buffers a partir de um quadro válido da câmera."""
        boost = self._boost
        if boost:
            if not self._fps_boosted:
                self._fps_boosted = True
            bh, bw = frame.shape[:2]
            small = frame if bw <= 640 else cv2.resize(
                frame, (640, max(1, int(bh * 640 / bw))), interpolation=cv2.INTER_AREA)
            with self._lock:
                self._raw = small
                self._raw_seq += 1
        elif self._fps_boosted:
            self._fps_boosted = False
        self._n += 1
        if not boost or self._n % 6 == 0 or self._latest is None:
            h, w = frame.shape[:2]
            if w > 960:
                nh = max(1, int(h * 960 / w))
                frame = cv2.resize(frame, (960, nh), interpolation=cv2.INTER_AREA)
            ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 72])
            if ok:
                with self._lock:
                    self._latest = (encoded.tobytes(), "image/jpeg")

    def latest(self):
        with self._lock:
            return self._latest

    def set_boost(self, on: bool) -> None:
        self._boost = bool(on)
        if not on:
            with self._lock:
                self._raw = None

    def latest_raw(self):
        """(número do quadro, imagem BGR) mais recente, ou None. Só existe com o modo gestos ligado."""
        with self._lock:
            return (self._raw_seq, self._raw) if self._raw is not None else None

    def stop(self):
        self._stop.set()
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        with self._lock:
            self._running = False
            self._latest = None
            self._raw = None
        self._boost = False
        return "Câmera desligada."

    def is_running(self):
        with self._lock:
            return self._running


_BACKGROUND_CAMERA = _BackgroundCamera()


def start_background_camera() -> tuple[bool, str]:
    return _BACKGROUND_CAMERA.start()


def stop_background_camera() -> str:
    return _BACKGROUND_CAMERA.stop()


def background_camera_is_running() -> bool:
    return _BACKGROUND_CAMERA.is_running()


def camera_boost(on: bool) -> None:
    """Liga/desliga o fluxo rápido de quadros crus para o controle por gestos (mesma câmera)."""
    _BACKGROUND_CAMERA.set_boost(on)


def latest_bgr_frame():
    """(seq, quadro BGR) da câmera já aberta, ou None. Não abre nem reinicia a câmera."""
    return _BACKGROUND_CAMERA.latest_raw()


def _capture_camera() -> tuple[bytes, str]:
    """Return the latest frame from the persistent webcam."""
    latest = _BACKGROUND_CAMERA.latest()
    if latest:
        return latest
    if _BACKGROUND_CAMERA.is_running():
        raise RuntimeError("A webcam está iniciando; tente novamente em instantes.")
    raise RuntimeError("A câmera está desligada. Peça ao JARVIS para ativar a câmera primeiro.")
