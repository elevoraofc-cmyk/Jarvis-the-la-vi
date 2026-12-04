"""Privacy-conscious room presence monitor for JARVIS.

Detects only whether a face is present in the webcam frame. It does not identify,
classify, or store anyone's face, embeddings, or images. The camera frame is read
from the existing background camera pipeline and processed locally.
"""
from __future__ import annotations

import random
import threading
import time
from pathlib import Path



class PresenceMonitor:
    def __init__(self, frame_provider, on_return, logger=None, can_speak=None,
                 short_absence_seconds=300, long_absence_seconds=1200,
                 cooldown_seconds=900, poll_seconds=1.2):
        self.frame_provider = frame_provider
        self.on_return = on_return
        self.logger = logger or (lambda _msg: None)
        self.can_speak = can_speak or (lambda: True)
        self.short_absence = max(60, int(short_absence_seconds))
        self.long_absence = max(self.short_absence, int(long_absence_seconds))
        self.cooldown = max(60, int(cooldown_seconds))
        self.poll_seconds = max(0.5, float(poll_seconds))
        self._stop = threading.Event()
        self._thread = None
        self._last_seen = None
        self._was_present = False
        self._last_greet = 0.0
        self._enabled = True
        self._cascade = None
        self._last_error = 0.0
        self._pending_greet = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="jarvis-presence-monitor", daemon=True)
        self._thread.start()
        self.logger("SYS: Detecção local de presença iniciada (sem identificação ou gravação de rostos).")

    def stop(self):
        self._stop.set()
        t = self._thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)

    def _load_detector(self):
        import cv2
        cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        detector = cv2.CascadeClassifier(str(cascade_path))
        if detector.empty():
            raise RuntimeError("OpenCV face-presence cascade failed to load")
        self._cascade = detector

    def _face_present(self, jpeg_bytes):
        import cv2
        import numpy as np
        buf = np.frombuffer(jpeg_bytes, dtype=np.uint8)
        frame = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
        if frame is None or frame.size == 0:
            return None
        # Small local frame keeps CPU usage low. Presence only; no face data retained.
        frame = cv2.resize(frame, (320, 180), interpolation=cv2.INTER_AREA)
        faces = self._cascade.detectMultiScale(frame, scaleFactor=1.15, minNeighbors=5,
                                              minSize=(28, 28))
        return len(faces) > 0



    def _run(self):
        try:
            self._load_detector()
        except Exception as exc:
            self.logger(f"SYS: Detecção de presença indisponível: {exc}")
            return
        while not self._stop.wait(self.poll_seconds):
            try:
                frame = self.frame_provider()
                if not frame:
                    continue
                present = self._face_present(frame[0])
                if present is None:
                    continue
                now = time.monotonic()
                if present:
                    self._misses = 0
                    if self._last_seen is None:
                        self._last_seen = now
                        self._was_present = True
                        continue
                    # Return event only after a confirmed prior presence and absence.
                    absent = now - self._last_seen
                    self._last_seen = now
                    if self._was_present and absent >= self.short_absence and self._pending_greet is None:
                        self._pending_greet = ("long" if absent >= self.long_absence else "short", int(absent), now)
                    if self._pending_greet is not None:
                        tier, elapsed, created = self._pending_greet
                        if now - created > 60:
                            self._pending_greet = None
                        elif now - self._last_greet >= self.cooldown and self.can_speak():
                            self._last_greet = now
                            self._pending_greet = None
                            try:
                                self.on_return(tier, elapsed)
                            except Exception as exc:
                                self.logger(f"SYS: Falha ao cumprimentar retorno: {exc}")
                    self._was_present = True
                else:
                    if self._last_seen is not None:
                        # Mark absence only after 2 consecutive missed detections to
                        # reduce greetings from brief face-detection drops.
                        if not hasattr(self, "_misses"):
                            self._misses = 0
                        self._misses += 1
                        if self._misses >= 2:
                            self._was_present = True
                    else:
                        self._misses = 0
            except Exception as exc:
                now = time.monotonic()
                if now - self._last_error > 60:
                    self._last_error = now
                    self.logger(f"SYS: Monitor de presença: {exc}")
