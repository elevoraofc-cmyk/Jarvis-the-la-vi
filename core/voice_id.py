"""
Identificação de voz do JARVIS.

Só a voz do dono (Vinícius) chega até o assistente. O microfone passa por
este "portão" antes de seguir para o Gemini / Groq:

  1. Detecta quando alguém começou a falar (energia do sinal).
  2. Segura o áudio daquela fala por um instante (até ~1,5 s) e calcula a
     "impressão digital" da voz (embedding).
  3. Compara com a voz cadastrada.
       - igual   -> libera o áudio guardado e tudo que vier até o silêncio;
       - diferente -> descarta tudo e avisa (uma vez) "não te conheço".

Dois motores, em ordem de preferência:
  * sherpa-onnx + modelo WeSpeaker (preciso, ~26 MB, baixado sozinho na
    primeira vez que o JARVIS abre com a internet ligada);
  * MFCC em numpy puro (sem dependência extra; menos preciso).

O perfil fica em config/voice_profile.npz. Sem perfil, o portão fica
DESLIGADO e o JARVIS responde a qualquer voz (até você cadastrar a sua).
"""
from __future__ import annotations

import json
import queue
import threading
import time
import urllib.request
from collections import deque
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000

_BASE = Path(__file__).resolve().parent.parent
PROFILE_PATH = _BASE / "config" / "voice_profile.npz"
SETTINGS_PATH = _BASE / "config" / "voice_id_settings.json"
MODEL_DIR = _BASE / "config" / "voice_models"
MODEL_PATH = MODEL_DIR / "wespeaker_en_voxceleb_resnet34_LM.onnx"
MODEL_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/"
             "speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx")

# Tempos (segundos)
_PREROLL_S = 0.40          # áudio guardado antes de a fala ser detectada
_MIN_SPEECH_S = 0.45       # menos que isso é estalo/ruído: ignora em silêncio
_DECIDE_AT_S = 1.75        # com tanta fala já dá para decidir sem esperar o fim
_END_SILENCE_S = 0.50      # silêncio que encerra uma fala (decisão / rejeição)
_ALLOWED_TAIL_S = 1.20     # depois da fala, manda silêncio (zeros) por este tempo
_ALLOWED_HANG_S = 0.40     # logo após a voz, o áudio real ainda passa (consoantes finais)
_REJECT_COOLDOWN_S = 12.0  # não repete o "não te conheço" a cada frase
_ENROLL_TARGET_S = 24.0    # fala total pedida no cadastro
_ENROLL_TIMEOUT_S = 90.0


# ── Configurações simples ────────────────────────────────────────────────────

def _load_settings() -> dict:
    try:
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_settings(d: dict) -> None:
    try:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_PATH.write_text(json.dumps(d, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[VoiceID] não consegui salvar configurações: {e}")


# ── Motores de embedding ─────────────────────────────────────────────────────

class _SherpaBackend:
    name = "sherpa"

    def __init__(self):
        import sherpa_onnx  # noqa: WPS433 (import tardio de propósito)
        cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(MODEL_PATH), num_threads=1, debug=False, provider="cpu")
        self._ex = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)

    def embed(self, pcm16: np.ndarray) -> np.ndarray:
        x = pcm16.astype(np.float32) / 32768.0
        s = self._ex.create_stream()
        s.accept_waveform(SAMPLE_RATE, x)
        s.input_finished()
        e = np.asarray(self._ex.compute(s), dtype=np.float32)
        n = np.linalg.norm(e)
        return e / n if n > 0 else e


class _MfccBackend:
    """Plano B sem dependências: estatísticas de MFCC (média + desvio)."""
    name = "mfcc"
    _NFFT, _HOP, _NMEL, _NCEP = 512, 160, 26, 20

    def __init__(self):
        self._fb = self._mel_filterbank()
        n = np.arange(self._NMEL)
        k = np.arange(1, self._NCEP + 1)[:, None]
        self._dct = np.cos(np.pi * k * (n + 0.5) / self._NMEL) * np.sqrt(2.0 / self._NMEL)

    def _mel_filterbank(self):
        def hz2mel(h): return 2595 * np.log10(1 + h / 700)
        def mel2hz(m): return 700 * (10 ** (m / 2595) - 1)
        mels = np.linspace(hz2mel(80), hz2mel(SAMPLE_RATE / 2 - 100), self._NMEL + 2)
        bins = np.floor((self._NFFT + 1) * mel2hz(mels) / SAMPLE_RATE).astype(int)
        fb = np.zeros((self._NMEL, self._NFFT // 2 + 1))
        for m in range(1, self._NMEL + 1):
            l, c, r = bins[m - 1], bins[m], bins[m + 1]
            for i in range(l, c):
                fb[m - 1, i] = (i - l) / max(c - l, 1)
            for i in range(c, r):
                fb[m - 1, i] = (r - i) / max(r - c, 1)
        return fb

    def embed(self, pcm16: np.ndarray) -> np.ndarray:
        x = pcm16.astype(np.float64) / 32768.0
        x = np.append(x[0], x[1:] - 0.97 * x[:-1])
        if len(x) < self._NFFT * 2:
            x = np.pad(x, (0, self._NFFT * 2 - len(x)))
        win = np.hamming(400)
        frames = np.lib.stride_tricks.sliding_window_view(x, 400)[::self._HOP] * win
        # só quadros com energia (descarta pausas)
        en = (frames ** 2).sum(axis=1)
        frames = frames[en > np.percentile(en, 35)]
        if len(frames) < 10:
            return np.zeros(self._NCEP * 2, dtype=np.float32)
        spec = np.abs(np.fft.rfft(frames, self._NFFT)) ** 2
        logmel = np.log(spec @ self._fb.T + 1e-10)
        ceps = logmel @ self._dct.T
        e = np.concatenate([ceps.mean(axis=0), ceps.std(axis=0)]).astype(np.float32)
        return e


def _download_model(log) -> bool:
    try:
        if MODEL_PATH.exists() and MODEL_PATH.stat().st_size > 10_000_000:
            return True
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        tmp = MODEL_PATH.with_suffix(".part")
        log("VOZ: baixando o modelo de identificação de voz (26 MB)…")
        urllib.request.urlretrieve(MODEL_URL, tmp)
        tmp.replace(MODEL_PATH)
        log("VOZ: modelo de identificação de voz instalado.")
        return True
    except Exception as e:
        log(f"VOZ: não consegui baixar o modelo ({str(e)[:80]}). Usando o modo simples.")
        return False


# ── O portão ─────────────────────────────────────────────────────────────────

class VoiceGate:
    """Filtro de microfone: só deixa passar a fala do dono."""

    def __init__(self):
        self._log = lambda m: print(f"[VoiceID] {m}")
        self._emit = lambda block: None          # recebe os blocos liberados
        self._on_reject = lambda: None           # chamado ao barrar um estranho
        self._on_enroll_done = lambda ok, msg: None

        self._q: "queue.Queue[np.ndarray | None]" = queue.Queue(maxsize=400)
        self._backend = None
        self._profile: np.ndarray | None = None
        self._threshold = 0.42
        self._enabled = bool(_load_settings().get("enabled", True))
        self._enrolling = False
        self._enroll_buf: list[np.ndarray] = []
        self._enroll_speech_s = 0.0
        self._enroll_started = 0.0
        self._last_reject = -1e9
        self._thread: threading.Thread | None = None
        self._ready = False
        self.last_score: float | None = None
        self._mean = None
        self._scale = None

    # ---- ligação com o app ------------------------------------------------
    def bind(self, emit, on_reject, log=None, on_enroll_done=None) -> None:
        self._emit = emit
        self._on_reject = on_reject
        if log:
            self._log = log
        if on_enroll_done:
            self._on_enroll_done = on_enroll_done

    def start(self) -> None:
        """Carrega motor e perfil em segundo plano e liga o processamento."""
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="voice-gate", daemon=True)
        self._thread.start()

    # ---- estado público -----------------------------------------------------
    @property
    def has_profile(self) -> bool:
        return self._profile is not None

    @property
    def active(self) -> bool:
        """True = o microfone deve passar pelo portão de autenticação."""
        face_profile = False
        try:
            from core.face_id import get_face_gate
            face_profile = get_face_gate().has_profile
        except Exception:
            pass
        return self._ready and (
            self._enrolling or
            (self._enabled and (self._profile is not None or face_profile))
        )

    def status_text(self) -> str:
        if not self._ready:
            return "o sistema de identificação de voz ainda está carregando"
        if self._profile is None:
            return "nenhuma voz cadastrada ainda; qualquer voz é aceita"
        eng = "preciso" if (self._backend and self._backend.name == "sherpa") else "simples"
        return (f"identificação de voz {'ligada' if self._enabled else 'desligada'}, "
                f"modo {eng}; voz normal libera sem rosto; rosto reconhecido permite "
                f"uma variação moderada da voz")

    def set_enabled(self, value: bool) -> None:
        if not value:
            # Once facial enrollment is active, voice remains a mandatory factor.
            # The user must remove the face profile before disabling voice auth.
            try:
                from core.face_id import get_face_gate
                if get_face_gate().has_profile:
                    raise ValueError(
                        "A identificação de voz não pode ser desligada enquanto "
                        "o reconhecimento facial estiver cadastrado. Apague o "
                        "cadastro facial primeiro se quiser desativar a autenticação dupla."
                    )
            except ImportError:
                pass
        self._enabled = bool(value)
        s = _load_settings()
        s["enabled"] = self._enabled
        _save_settings(s)

    # ---- alimentação (thread de áudio: só enfileira) ---------------------------
    def feed(self, block: np.ndarray) -> None:
        try:
            self._q.put_nowait(np.asarray(block).reshape(-1).copy())
        except queue.Full:
            pass  # melhor perder um bloco do que travar o áudio

    # ---- cadastro -------------------------------------------------------------
    def start_enrollment(self) -> None:
        self._enroll_buf = []
        self._enroll_speech_s = 0.0
        self._enroll_started = time.monotonic()
        self._enrolling = True

    def cancel_enrollment(self) -> None:
        self._enrolling = False
        self._enroll_buf = []

    # ---- internos ---------------------------------------------------------------
    def _load_backend(self, prefer: str = "sherpa") -> None:
        """Carrega o motor. O sherpa-onnx só é importado quando realmente
        preciso (perfil já cadastrado ou cadastro em andamento): sem voz
        cadastrada, nada dele é carregado junto com o JARVIS."""
        if self._backend is not None:
            return
        backend = None
        if prefer == "sherpa":
            try:
                import sherpa_onnx  # noqa: F401
                if _download_model(self._log):
                    backend = _SherpaBackend()
            except ImportError:
                self._log("VOZ: sherpa-onnx não instalado — usando modo simples.")
            except Exception as e:
                self._log(f"VOZ: motor preciso indisponível ({str(e)[:80]}) — modo simples.")
        self._backend = backend or _MfccBackend()

    def _load_profile(self) -> None:
        if not PROFILE_PATH.exists():
            return
        try:
            d = np.load(PROFILE_PATH, allow_pickle=False)
            saved = str(d["backend"])
            self._load_backend(prefer=saved)
            if saved != self._backend.name:
                self._log("VOZ: o perfil salvo foi feito com outro motor — cadastre a voz de novo.")
                return
            self._profile = d["centroid"].astype(np.float32)
            self._threshold = float(d["threshold"])
            self._mean = d["mean"].astype(np.float32) if "mean" in d else None
            self._scale = d["scale"].astype(np.float32) if "scale" in d else None
        except Exception as e:
            self._log(f"VOZ: perfil ilegível ({e}).")

    def _score(self, pcm16: np.ndarray) -> float:
        """Quanto mais perto de 1, mais parecido com a voz cadastrada."""
        e = self._backend.embed(pcm16)
        if self._backend.name == "mfcc":
            z = (e - self._mean) / self._scale          # distância padronizada
            return float(1.0 / (1.0 + float(np.mean(z ** 2))))
        n = np.linalg.norm(e)
        e = e / n if n > 0 else e
        return float(np.dot(e, self._profile))

    def _run(self) -> None:
        try:
            self._load_profile()          # sem perfil, nenhum motor é carregado
        except Exception as e:
            self._log(f"VOZ: falha ao iniciar ({e}).")
            return
        self._ready = True
        self._log("VOZ: " + self.status_text() + ".")
        try:
            self._loop()
        except Exception as e:  # o portão nunca pode derrubar o app
            self._log(f"VOZ: erro interno ({e!r}); liberando o microfone.")
            self._ready = False

    def _loop(self) -> None:
        IDLE, PENDING, ALLOWED, REJECTED = range(4)
        state = IDLE
        preroll: deque = deque()
        preroll_max = int(_PREROLL_S * SAMPLE_RATE)
        pre_len = 0
        held: list[np.ndarray] = []
        speech_s = 0.0
        silence_s = 0.0
        noise = 150.0                 # piso de ruído (RMS int16), usado só se o filtro estiver desligado

        # Filtro de ruído: só conta como fala o que PARECE fala (ver core/noise_gate.py).
        # Barulho de moto, cadeira, ventilador etc. não abre o portão e, depois que
        # você termina de falar, vira silêncio digital — assim o Gemini fecha o seu
        # turno na hora em vez de achar que você continua falando.
        from core import noise_gate as _ng
        _ngs = _ng.load_settings()
        det = _ng.SpeechDetector(SAMPLE_RATE, _ngs["sensitivity"]) if _ngs["enabled"] else None
        prev_speech = False
        last_t = time.monotonic()

        while True:
            try:
                blk = self._q.get(timeout=0.5)
            except queue.Empty:
                continue
            if blk is None:
                return
            dur = len(blk) / SAMPLE_RATE
            rms = float(np.sqrt(np.mean(blk.astype(np.float32) ** 2)) + 1e-6)
            if det is not None:
                now_t = time.monotonic()
                if now_t - last_t > 0.6:          # ficou um tempo sem áudio (JARVIS falando)
                    det.reset()
                    prev_speech = False
                last_t = now_t
                try:
                    cur = det.analyze(blk)
                except Exception:
                    cur = rms > max(350.0, noise * 3.0)
                is_speech = cur or prev_speech    # 1 bloco de folga: não pica a fala
                prev_speech = cur
            else:
                thr = max(350.0, noise * 3.0)
                is_speech = rms > thr
            if not is_speech:
                noise = 0.98 * noise + 0.02 * rms

            # ---------------- cadastro ----------------
            if self._enrolling:
                if is_speech:
                    self._enroll_buf.append(blk)
                    self._enroll_speech_s += dur
                done = self._enroll_speech_s >= _ENROLL_TARGET_S
                timeout = time.monotonic() - self._enroll_started > _ENROLL_TIMEOUT_S
                if done or timeout:
                    self._enrolling = False
                    self._finish_enrollment()
                continue

            if not self._enabled:
                state, held, preroll, pre_len = IDLE, [], deque(), 0
                continue
            if self._profile is None:
                # A face profile without a voice profile is not sufficient:
                # require voice enrollment before accepting any microphone audio.
                face_registered = False
                try:
                    from core.face_id import get_face_gate
                    face_registered = get_face_gate().has_profile
                except Exception:
                    pass
                if face_registered:
                    if is_speech:
                        self._maybe_reject()
                    state, held, preroll, pre_len = IDLE, [], deque(), 0
                    continue
                # Backward-compatible first-run behavior when neither biometric
                # profile exists: the assistant remains usable for enrollment.
                state, held, preroll, pre_len = IDLE, [], deque(), 0
                continue

            # ---------------- verificação ----------------
            if state == IDLE:
                preroll.append(blk)
                pre_len += len(blk)
                while pre_len > preroll_max and len(preroll) > 1:
                    pre_len -= len(preroll.popleft())
                if is_speech:
                    state = PENDING
                    held = list(preroll)
                    preroll, pre_len = deque(), 0
                    speech_s, silence_s = dur, 0.0

            elif state == PENDING:
                held.append(blk)
                if is_speech:
                    speech_s += dur
                    silence_s = 0.0
                else:
                    silence_s += dur
                ended = silence_s >= _END_SILENCE_S
                if speech_s >= _DECIDE_AT_S or (ended and speech_s >= _MIN_SPEECH_S):
                    audio = np.concatenate(held)
                    try:
                        score = self._score(audio)
                    except Exception as e:
                        self._log(f"VOZ: erro ao comparar ({e}); liberando.")
                        score = 1.0
                    self.last_score = score
                    thr_v = self._threshold - (0.05 if speech_s < 1.2 else 0.0)
                    # Regra combinada:
                    # 1) Voz dentro do padrão normal libera mesmo sem rosto visível.
                    #    Isso permite conversar fora do campo de visão da webcam.
                    # 2) Rosto reconhecido pode compensar somente uma variação
                    #    moderada da voz (ex.: rouquidão/entonação).
                    # 3) Voz muito diferente continua bloqueada, mesmo com o rosto.
                    face_ok = False
                    face_score = None
                    mouth_active = False
                    try:
                        from core.face_id import get_face_gate
                        _face_gate = get_face_gate()
                        if _face_gate.has_profile:
                            face_ok, face_score = _face_gate.verify_latest()
                            mouth_active = bool(_face_gate.mouth_active_recent)
                    except Exception as _face_exc:
                        self._log(f"FACE: verificação indisponível ({str(_face_exc)[:90]}).")

                    voice_ok = score >= thr_v
                    # The enrolled voice remains mandatory. A matched face can
                    # accommodate natural pitch/timbre changes; visible lip motion
                    # provides extra corroboration, but can never unlock the mic alone.
                    allowance = 0.15 if (face_ok and mouth_active) else 0.10
                    voice_floor = max(0.0, thr_v - allowance)
                    voice_compatible = score >= voice_floor
                    ok = voice_ok or (face_ok and voice_compatible)
                    if face_score is not None:
                        self._log(f"FACE: similaridade {face_score:.2f} -> "
                                  f"{'reconhecido' if face_ok else 'não reconhecido'}")
                    self._log(
                        f"VOZ: pontuação {score:.2f} (normal {thr_v:.2f}, "
                        f"limite mínimo com rosto {voice_floor:.2f}) | "
                        f"FACE: {'OK' if face_ok else 'não detectado'}; boca: {'movimento' if mouth_active else 'sem movimento'} -> "
                        f"{'liberado' if ok else 'bloqueado'}"
                    )
                    if ok:
                        for b in held:
                            self._emit(b)
                        held = []
                        state = ALLOWED
                        silence_s = silence_s if not is_speech else 0.0
                        if ended:
                            state = IDLE
                    else:
                        held = []
                        state = IDLE if ended else REJECTED
                        self._maybe_reject()
                elif ended:
                    held, state = [], IDLE      # ruído curto: some sem alarde

            elif state == ALLOWED:
                silence_s = 0.0 if is_speech else silence_s + dur
                if det is not None and silence_s > _ALLOWED_HANG_S:
                    self._emit(np.zeros_like(blk))   # ruído vira silêncio para o Gemini
                else:
                    self._emit(blk)
                if silence_s >= _ALLOWED_TAIL_S:
                    state = IDLE

            elif state == REJECTED:
                silence_s = 0.0 if is_speech else silence_s + dur
                if silence_s >= _END_SILENCE_S:
                    state = IDLE

    def _maybe_reject(self) -> None:
        now = time.monotonic()
        if now - self._last_reject < _REJECT_COOLDOWN_S:
            return
        self._last_reject = now
        try:
            self._on_reject()
        except Exception as e:
            self._log(f"VOZ: falha ao avisar rejeição ({e})")

    def _finish_enrollment(self) -> None:
        try:
            audio = np.concatenate(self._enroll_buf) if self._enroll_buf else np.zeros(0, np.int16)
            self._enroll_buf = []
            if len(audio) < SAMPLE_RATE * 8:
                self._on_enroll_done(False, "captei pouca fala; tente de novo falando mais perto do microfone")
                return
            self._backend = None
            self._load_backend(prefer="sherpa")
            step = int(3.0 * SAMPLE_RATE)
            chunks = [audio[i:i + step] for i in range(0, len(audio) - step // 2, step)]
            raw = np.stack([self._backend.embed(c) for c in chunks])
            mean = scale = None
            if self._backend.name == "mfcc":
                mean = raw.mean(axis=0)
                scale = np.maximum(raw.std(axis=0) * 1.5, 0.15)
                z2 = np.mean(((raw - mean) / scale) ** 2, axis=1)
                avg = float(np.mean(1.0 / (1.0 + z2)))
                # aceita até ~4x a variação normal da própria voz
                threshold = float(1.0 / (1.0 + max(4.0, 4.0 * float(z2.mean()))))
                centroid = mean
            else:
                raw = raw / (np.linalg.norm(raw, axis=1, keepdims=True) + 1e-9)
                centroid = raw.mean(axis=0)
                centroid /= (np.linalg.norm(centroid) + 1e-9)
                avg = float((raw @ centroid).mean())
                threshold = float(np.clip(avg * 0.62, 0.34, 0.52))
            PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
            data = dict(centroid=centroid, threshold=threshold,
                        backend=self._backend.name)
            if mean is not None:
                data.update(mean=mean, scale=scale)
            np.savez(PROFILE_PATH, **data)
            self._profile = np.asarray(centroid, dtype=np.float32)
            self._threshold = threshold
            self._mean, self._scale = mean, scale
            self.set_enabled(True)
            self._log(f"VOZ: cadastro salvo (consistência {avg:.2f}, mínimo {threshold:.2f}).")
            self._on_enroll_done(True, "voz cadastrada")
        except Exception as e:
            self._on_enroll_done(False, f"erro ao cadastrar: {str(e)[:80]}")


_GATE: VoiceGate | None = None


def get_gate() -> VoiceGate:
    global _GATE
    if _GATE is None:
        _GATE = VoiceGate()
    return _GATE
