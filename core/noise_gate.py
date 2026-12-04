"""
Filtro de ruído do microfone do JARVIS.

O problema: o Gemini decide sozinho (no servidor) quando você parou de falar.
Se o microfone continua mandando barulho — ventilador do PC, moto na rua,
cadeira arrastando — ele acha que você ainda está falando, não fecha o seu
turno, e a resposta demora.

A solução: antes de mandar o áudio, o JARVIS olha o que está entrando e decide
se aquilo parece FALA ou só RUÍDO. O que não parece fala vira silêncio
digital (zeros). Para o Gemini, ruído = silêncio, então ele fecha o turno
assim que você termina de falar.

Como decide "parece fala" (bloco de ~64 ms):
  * Motor principal: Silero VAD, uma rede neural minúscula (2 MB, ~0,2 ms por
    bloco, roda na CPU) treinada justamente para separar fala de barulho.
    Precisa de `onnxruntime` (pip install onnxruntime); o modelo é baixado
    sozinho na primeira vez para config/voice_models/.
  * Reserva (sem dependência nenhuma): análise simples de energia na faixa da
    voz + presença de tom. Menos precisa — moto muito alta pode passar.
  * Nos dois casos: precisa de alguns blocos seguidos para abrir (estalo
    isolado não abre) e fica aberto um instante depois do último bloco com
    voz (consoantes como "s" e "t" não podem ser cortadas).

Ajuste em config/api_keys.json (opcional):
    "noise_gate": {"enabled": false, "sensitivity": "low"}
    sensitivity: "low"    -> mais tolerante, deixa passar mais coisa
                 "normal" -> padrão
                 "high"   -> mais rígido, ignora até ruído parecido com voz
"""
from __future__ import annotations

import threading
import time
import urllib.request
from collections import deque
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000

_BASE = Path(__file__).resolve().parent.parent
_MODEL_DIR = _BASE / "config" / "voice_models"
_SILERO_PATH = _MODEL_DIR / "silero_vad.onnx"
_SILERO_URL = ("https://raw.githubusercontent.com/snakers4/silero-vad/"
               "master/src/silero_vad/data/silero_vad.onnx")
# Probabilidade mínima de fala (Silero) para o bloco contar como voz.
_SILERO_MIN = {"low": 0.35, "normal": 0.50, "high": 0.65}

# Faixa onde mora a voz.
_BAND_LO = 300.0
_BAND_HI = 3400.0
# Tom da voz humana (período em amostras a 16 kHz).
_PITCH_MIN_HZ = 80.0
_PITCH_MAX_HZ = 400.0

# Quanto o bloco precisa "parecer voz" (correlação do tom, 0..1).
_VOICED_MIN = {"low": 0.22, "normal": 0.30, "high": 0.40}
# Energia da faixa da voz acima do piso da sala (razão de amplitude).
_SNR_MULT = {"low": 2.0, "normal": 2.6, "high": 3.4}
# Energia mínima absoluta na faixa da voz (unidades int16).
_ABS_MIN = {"low": 70.0, "normal": 110.0, "high": 160.0}

_OPEN_NEEDED = 2            # blocos com voz...
_OPEN_WINDOW = 5            # ...dentro dos últimos blocos, para abrir
_HANG_BLOCKS = 6            # ~400 ms aberto depois do último bloco com voz
_PREROLL_BLOCKS = 4         # ~250 ms de áudio guardado antes da abertura
_ZERO_TAIL_S = 3.0          # depois de fechar, manda silêncio por este tempo
_GAP_RESET_S = 0.6          # sem blocos por tanto tempo (JARVIS falando) = reinicia


def load_settings() -> dict:
    """Lê "noise_gate" de config/api_keys.json. Nunca levanta exceção."""
    out = {"enabled": False, "sensitivity": "low"}
    try:
        from memory.config_manager import load_api_keys
        cfg = load_api_keys().get("noise_gate")
        if isinstance(cfg, dict):
            out["enabled"] = bool(cfg.get("enabled", True))
            sens = str(cfg.get("sensitivity", "normal")).lower()
            out["sensitivity"] = sens if sens in _VOICED_MIN else "normal"
    except Exception:
        pass
    return out


# ── Motor neural (Silero VAD via onnxruntime) ────────────────────────────────

_silero_lock = threading.Lock()
_silero_session = None          # sessão compartilhada (run() é thread-safe)
_silero_state = "idle"          # idle | downloading | ready | unavailable
_silero_note_printed = False


def _silero_log(msg: str) -> None:
    print(f"[Ruído] {msg}")


def _download_silero() -> None:
    global _silero_state
    try:
        _MODEL_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _SILERO_PATH.with_suffix(".part")
        with urllib.request.urlopen(_SILERO_URL, timeout=30) as r, open(tmp, "wb") as f:
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
        if tmp.stat().st_size < 1_000_000:
            raise RuntimeError("download incompleto")
        tmp.replace(_SILERO_PATH)
        _silero_log("modelo de voz baixado; filtro neural ativado.")
        _load_silero_session()
    except Exception as e:
        with _silero_lock:
            _silero_state = "unavailable"
        _silero_log(f"não consegui baixar o modelo de voz ({str(e)[:80]}); usando o filtro simples.")


def _load_silero_session() -> None:
    global _silero_session, _silero_state
    try:
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        sess = ort.InferenceSession(str(_SILERO_PATH), sess_options=opts,
                                    providers=["CPUExecutionProvider"])
        with _silero_lock:
            _silero_session, _silero_state = sess, "ready"
    except Exception as e:
        with _silero_lock:
            _silero_state = "unavailable"
        _silero_log(f"filtro neural indisponível ({str(e)[:80]}); usando o filtro simples. "
                    f"Para o filtro bom: py -m pip install onnxruntime")


def _ensure_silero() -> object | None:
    """Devolve a sessão se já está pronta. Se ainda não começou, dispara o
    carregamento em segundo plano (nunca bloqueia o áudio)."""
    global _silero_state
    if _silero_state == "ready":
        return _silero_session
    if _silero_state != "idle":
        return None
    with _silero_lock:
        if _silero_state != "idle":
            return _silero_session if _silero_state == "ready" else None
        _silero_state = "downloading"
    if _SILERO_PATH.exists():
        threading.Thread(target=_load_silero_session, name="silero-load", daemon=True).start()
    else:
        try:
            import onnxruntime  # noqa: F401  (sem ele não adianta baixar o modelo)
        except Exception:
            with _silero_lock:
                _silero_state = "unavailable"
            _silero_log("onnxruntime não instalado; usando o filtro simples. "
                        "Para o filtro bom: py -m pip install onnxruntime")
            return None
        threading.Thread(target=_download_silero, name="silero-dl", daemon=True).start()
    return None


class SpeechDetector:
    """Decide, bloco a bloco, se o áudio parece fala humana."""

    def __init__(self, sample_rate: int = SAMPLE_RATE, sensitivity: str = "normal") -> None:
        self.sr = sample_rate
        s = sensitivity if sensitivity in _VOICED_MIN else "normal"
        self.voiced_min = _VOICED_MIN[s]
        self.snr_mult = _SNR_MULT[s]
        self.abs_min = _ABS_MIN[s]
        self.floor = 40.0                  # piso de ruído NA faixa da voz
        self._n = 0
        self._win = None
        self._win_rms = 1.0
        self._mask = None
        self._win_ac = None
        self._lag_lo = int(sample_rate / _PITCH_MAX_HZ)
        self._lag_hi = int(sample_rate / _PITCH_MIN_HZ)
        # Últimas medidas, para diagnóstico.
        self.last_band = 0.0
        self.last_voiced = 0.0
        self.last_prob = 0.0
        self.engine = "simples"
        self._silero_min = _SILERO_MIN[s]
        self._lstm = np.zeros((2, 1, 128), dtype=np.float32)
        self._ctx = np.zeros((1, 64), dtype=np.float32)

    def reset(self) -> None:
        self._lstm[:] = 0.0
        self._ctx[:] = 0.0

    def _neural(self, sess, x: np.ndarray) -> float:
        """Maior probabilidade de fala entre os pedaços de 512 amostras do bloco."""
        f = x.astype(np.float32) / 32768.0
        best = 0.0
        sr = np.array(16000, dtype=np.int64)
        for i in range(0, f.size - 511, 512):
            inp = np.concatenate([self._ctx, f[None, i:i + 512]], axis=1)
            out, self._lstm = sess.run(None, {"input": inp, "state": self._lstm, "sr": sr})
            self._ctx = inp[:, -64:]
            best = max(best, float(out[0, 0]))
        return best

    def _prepare(self, n: int) -> None:
        self._n = n
        self._win = np.hanning(n).astype(np.float32)
        self._win_rms = float(np.sqrt(np.mean(self._win ** 2)))
        freqs = np.fft.rfftfreq(n, 1.0 / self.sr)
        self._mask = ((freqs >= _BAND_LO) & (freqs <= _BAND_HI)).astype(np.float32)
        # Autocorrelação da janela, para compensar o efeito dela em lags longos.
        w = np.concatenate([self._win, np.zeros(n, dtype=np.float32)])
        wa = np.fft.irfft(np.abs(np.fft.rfft(w)) ** 2)[: self._lag_hi + 2]
        self._win_ac = (wa / max(wa[0], 1e-9)).astype(np.float32)

    def analyze(self, block) -> bool:
        """True se ESTE bloco parece fala. Atualiza o piso de ruído sozinho."""
        x = np.asarray(block, dtype=np.float32).ravel()
        n = x.size
        if n < 256:
            return False
        if self.sr == 16000 and n >= 512:
            sess = _ensure_silero()
            if sess is not None:
                try:
                    self.engine = "neural"
                    self.last_prob = self._neural(sess, x)
                    return self.last_prob >= self._silero_min
                except Exception as e:
                    # Qualquer falha do modelo: cai para o filtro simples, sem derrubar o áudio.
                    global _silero_state
                    _silero_state = "unavailable"
                    _silero_log(f"erro no filtro neural ({str(e)[:80]}); usando o filtro simples.")
        self.engine = "simples"
        if n != self._n:
            self._prepare(n)
        x = x - float(np.mean(x))
        spec = np.fft.rfft(x * self._win)
        xb = np.fft.irfft(spec * self._mask, n)
        band = float(np.sqrt(np.mean(xb * xb))) / self._win_rms
        self.last_band = band

        # Tom: autocorrelação normalizada do sinal na faixa da voz.
        voiced = 0.0
        if band > 1e-3:
            ac = np.fft.irfft(np.abs(np.fft.rfft(xb, 2 * n)) ** 2)
            r0 = float(ac[0])
            if r0 > 1e-6:
                lo, hi = self._lag_lo, min(self._lag_hi, n - 2)
                seg = ac[lo:hi + 1] / r0
                comp = np.maximum(self._win_ac[lo:hi + 1], 0.2)
                voiced = float(np.max(seg / comp))
        self.last_voiced = voiced

        thr = max(self.abs_min, self.floor * self.snr_mult)
        speechlike = band > thr and voiced >= self.voiced_min

        # Piso: só aprende com o que NÃO é fala. Cai rápido, sobe devagar
        # (assim um ruído constante novo vira "o normal" em alguns segundos,
        # mas uma fala longa não vira piso).
        if not speechlike:
            if band < self.floor:
                self.floor = 0.85 * self.floor + 0.15 * band
            else:
                self.floor = 0.985 * self.floor + 0.015 * band
            self.floor = max(20.0, self.floor)
        return speechlike


class NoiseGate:
    """Entra áudio do microfone, sai áudio já com o ruído transformado em silêncio.

    process(block) devolve uma lista de blocos int16 (bytes) para enviar ao
    Gemini — pode ser vazia (idle, nada a mandar), 1 (normal) ou vários (quando
    a fala começa, os blocos guardados antes dela vão junto).
    """

    def __init__(self, sample_rate: int = SAMPLE_RATE, sensitivity: str = "normal",
                 log=print) -> None:
        self._det = SpeechDetector(sample_rate, sensitivity)
        self._log = log
        self._flags: deque = deque(maxlen=_OPEN_WINDOW)
        self._pre: deque = deque(maxlen=_PREROLL_BLOCKS)
        self._active = False
        self._since_voice = 0
        self._zero_until = 0.0
        self._last_t = 0.0
        self._noise_run = 0
        self._last_noise_log = 0.0
        self._opened_at = 0.0
        # Stateful one-pole high-pass (no extra dependency). It attenuates
        # low motor/room rumble below ~115 Hz without resetting at block edges.
        dt = 1.0 / float(sample_rate)
        rc = 1.0 / (2.0 * np.pi * 115.0)
        self._hp_alpha = rc / (rc + dt)
        self._hp_x_prev = 0.0
        self._hp_y_prev = 0.0

    @property
    def active(self) -> bool:
        return self._active

    def reset(self) -> None:
        self._flags.clear()
        self._pre.clear()
        self._active = False
        self._since_voice = 0
        self._noise_run = 0
        self._det.reset()

    def process(self, block) -> list[bytes]:
        now = time.monotonic()
        if self._last_t and now - self._last_t > _GAP_RESET_S:
            self.reset()                      # ficamos um tempo sem ouvir (JARVIS falando)
        self._last_t = now

        pcm = np.asarray(block).astype(np.int16).reshape(-1)
        try:
            x = pcm.astype(np.float64)
            y = np.empty_like(x)
            xp, yp, a = self._hp_x_prev, self._hp_y_prev, self._hp_alpha
            for i, sample in enumerate(x):
                yp = a * (yp + sample - xp)
                xp = sample
                y[i] = yp
            self._hp_x_prev, self._hp_y_prev = xp, yp
            pcm = np.clip(y, -32768, 32767).astype(np.int16)
        except Exception:
            pass
        raw = pcm.tobytes()
        speechlike = self._det.analyze(pcm)
        self._flags.append(1 if speechlike else 0)

        # Diagnóstico: barulho alto que foi ignorado (no máximo 1 aviso a cada 3 s).
        loud = float(np.sqrt(np.mean(pcm.astype(np.float32) ** 2))) > 400.0
        if not speechlike and loud and not self._active:
            self._noise_run += 1
            if self._noise_run == 5 and now - self._last_noise_log > 3.0:
                self._last_noise_log = now
                self._log(f"[Ruído] barulho ignorado — não parece fala "
                          f"(filtro {self._det.engine})")
        else:
            self._noise_run = 0

        if not self._active:
            self._pre.append(raw)
            if sum(self._flags) >= _OPEN_NEEDED:
                self._active = True
                self._since_voice = 0 if speechlike else 1
                self._opened_at = now
                out = list(self._pre)         # inclui o bloco atual
                self._pre.clear()
                self._zero_until = 0.0
                return out
            # Fechado: silêncio digital por um tempo (para o servidor fechar o
            # turno), depois nada — igual a não ter microfone aberto.
            if now < self._zero_until:
                return [bytes(len(raw))]
            return []

        # Aberto.
        if speechlike:
            self._since_voice = 0
        else:
            self._since_voice += 1
        if self._since_voice > _HANG_BLOCKS:
            self._active = False
            self._flags.clear()
            self._pre.clear()
            self._zero_until = now + _ZERO_TAIL_S
            return [bytes(len(raw))]
        return [raw]
