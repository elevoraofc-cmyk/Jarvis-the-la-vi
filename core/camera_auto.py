"""Liga a webcam sozinha quando o JARVIS abre (v22-camera).

Por que isto existe
    O main.py tenta abrir a câmera UMA vez, esperando só 12 s. Em notebook é comum a câmera
    demorar mais que isso para liberar logo depois do Windows/Jarvis abrirem, ou o índice da
    câmera mudar. Aí o Jarvis desiste e a câmera fica desligada.

O que o vigia faz (em segundo plano, sem travar nada)
    1. espera o Jarvis subir e a tentativa normal acabar;
    2. se a câmera não está transmitindo, TESTA índices 0–3 com DirectShow, Media Foundation e
       automático, e usa o primeiro que entrega imagem (grava o índice certo no config);
    3. se nada funcionar, ESPERA e tenta de novo (até ~2,5 min no total) — notebook que acabou
       de ligar costuma liberar a câmera depois;
    4. se você mandar "desligue a câmera", ele para de insistir.
    Relatório em config/camera_diagnostico.txt (e o motivo no log do Jarvis se falhar).
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

_CFG = Path(__file__).resolve().parent.parent / "config"
_REL = _CFG / "camera_diagnostico.txt"

# Tempos (segundos) — constantes para facilitar ajuste e teste.
ESPERA_INICIAL = 8
ESPERA_ABRINDO = 25
PAUSA_ENTRE_RODADAS = 20
RODADAS = 6


def _anota(linhas: list, t: str) -> None:
    linhas.append(f"{time.strftime('%H:%M:%S')}  {t}")
    try:
        _CFG.mkdir(parents=True, exist_ok=True)
        _REL.write_text("\n".join(linhas[-80:]) + "\n", encoding="utf-8")
    except Exception:
        pass


def _sondar(sp, linhas):
    """Devolve (indice, backend, nome) que entrega imagem, ou None."""
    cv2 = sp.cv2
    try:
        cfg = json.loads((_CFG / "api_keys.json").read_text(encoding="utf-8"))
        salvo = int(cfg.get("camera_index", 0))
    except Exception:
        salvo = 0
    indices = [salvo] + [i for i in (0, 1, 2, 3) if i != salvo]
    backends = [("DirectShow", getattr(cv2, "CAP_DSHOW", 0)),
                ("MediaFoundation", getattr(cv2, "CAP_MSMF", 0)),
                ("automático", getattr(cv2, "CAP_ANY", 0))]
    for nome, be in backends:
        for i in indices:
            cap = None
            try:
                cap = cv2.VideoCapture(i, be)
                if not cap.isOpened():
                    _anota(linhas, f"índice {i} / {nome}: não abriu")
                    continue
                ok = False
                for _ in range(15):
                    ok, frame = cap.read()
                    if ok and frame is not None:
                        break
                    time.sleep(0.12)
                _anota(linhas, f"índice {i} / {nome}: abriu, imagem {'OK' if ok else 'PRETA/sem quadro'}")
                if ok:
                    return i, be, nome
            except Exception as e:
                _anota(linhas, f"índice {i} / {nome}: erro {e}")
            finally:
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:
                        pass
    return None


def _ativa(cam) -> bool:
    try:
        return bool(cam.is_running() and cam.latest() is not None)
    except Exception:
        return False


def _abrindo(cam) -> bool:
    t = getattr(cam, "_thread", None)
    return t is not None and t.is_alive()


def _desligada_pelo_usuario(cam) -> bool:
    ev = getattr(cam, "_stop", None)
    return bool(ev is not None and ev.is_set())


def _vigia(ui, sp=None) -> None:
    def log(t):
        try:
            ui.write_log(t)
        except Exception:
            pass
    linhas: list = []
    try:
        if sp is None:
            from actions import screen_processor as sp
        cam = sp._BACKGROUND_CAMERA
    except Exception as e:
        print(f"[CameraAuto] indisponível: {e}")
        return
    _anota(linhas, "JARVIS iniciou; vigia da câmera aguardando")
    if not getattr(sp, "_CV2", False):
        _anota(linhas, "OpenCV (cv2) NÃO está instalado neste Python. Rode: pip install opencv-python")
        log("SYS: Câmera: o OpenCV não está instalado neste Python (pip install opencv-python).")
        return
    time.sleep(ESPERA_INICIAL)           # deixa a tentativa do próprio main.py acontecer primeiro
    ultimo = ""
    for rodada in range(1, RODADAS + 1):
        if _desligada_pelo_usuario(cam):
            _anota(linhas, "câmera desligada pelo usuário; vigia encerrado")
            return
        # 1) a tentativa do main.py ainda pode estar abrindo: dá tempo, sem abrir uma segunda
        fim = time.monotonic() + ESPERA_ABRINDO
        while _abrindo(cam) and not _ativa(cam) and time.monotonic() < fim:
            time.sleep(1)
        if _ativa(cam):
            _anota(linhas, "câmera ativa e entregando imagem" + (f" (rodada {rodada})" if rodada > 1 else ""))
            log("SYS: Câmera ligada e transmitindo imagem.")
            return
        # 2) procura o índice/método que funciona
        _anota(linhas, f"rodada {rodada}/{RODADAS}: câmera parada; testando índices e métodos")
        achou = _sondar(sp, linhas)
        if achou:
            idx, be, nome = achou
            sp._cv2_backend = lambda be=be: be
            sp._get_camera_index = lambda idx=idx: idx
            try:
                arq = _CFG / "api_keys.json"
                d = json.loads(arq.read_text(encoding="utf-8"))
                if d.get("camera_index") != idx:
                    d["camera_index"] = idx
                    arq.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
                    _anota(linhas, f"camera_index corrigido para {idx}")
            except Exception as e:
                _anota(linhas, f"não consegui gravar camera_index: {e}")
            ok, msg = cam.start(timeout=20.0)
            _anota(linhas, f"ligar câmera ({nome}, índice {idx}): {'OK' if ok else 'FALHOU'} — {msg}")
            if ok:
                log("SYS: Câmera ligada.")
                return
            ultimo = msg
        else:
            ultimo = "nenhum índice/método entregou imagem"
        # 3) espera e tenta de novo (câmera de notebook às vezes só libera depois)
        if rodada < RODADAS:
            for _ in range(PAUSA_ENTRE_RODADAS):
                if _desligada_pelo_usuario(cam):
                    return
                time.sleep(1)
    _anota(linhas, f"DESISTI depois de {RODADAS} rodadas ({ultimo}). Feche Zoom/Discord/Teams/app Câmera e confira: "
                   "Configurações do Windows → Privacidade e segurança → Câmera → permitir apps de área de trabalho "
                   "(e a chave física/tecla Fn de privacidade da câmera do notebook).")
    log("SYS: Não consegui ligar a câmera. Veja config/camera_diagnostico.txt")


_iniciado = False


def iniciar(ui) -> None:
    global _iniciado
    if _iniciado:                        # roda uma vez só por abertura do Jarvis
        return
    _iniciado = True
    threading.Thread(target=_vigia, args=(ui,), daemon=True, name="jarvis-camera-auto").start()
