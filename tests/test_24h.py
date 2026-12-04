import sys, tempfile, types
from datetime import datetime, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import convivio as C
ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print("  ok  ", name)
    else: fail += 1; print("  FALHA", name, extra)
C.Convivio._memoria_longa = staticmethod(lambda *a, **k: None)
CAM = {"ok": False}
W = datetime(2026, 11, 27, 3, 0, 0)
tentativas = []
def novo(td, resultado=(False, "sem imagem")):
    cv = C.Convivio(say=lambda t: None, can_speak=lambda: True, read_faces=lambda: ([], CAM["ok"]),
                    json_path=Path(td) / "c.json", npz_path=Path(td) / "c.npz")
    cv._executar = lambda fn: fn()                       # síncrono nos testes
    tentativas.clear()
    cv._religar = lambda: (tentativas.append(1), resultado)[1]
    return cv
print("== câmera que cai no modo 24 h")
with tempfile.TemporaryDirectory() as td:
    cv = novo(td); CAM["ok"] = False
    for s in range(0, 59): cv.step(now=1000 + s, wall=W)
    check("menos de 1 minuto sem imagem: ainda não mexe (pode ser um soluço)", tentativas == [])
    for s in range(59, 62): cv.step(now=1000 + s, wall=W)
    check("1 minuto sem imagem: tenta religar", len(tentativas) == 1)
    for s in range(62, 120): cv.step(now=1000 + s, wall=W)
    check("não fica tentando a cada segundo", len(tentativas) == 1)
    for s in range(120, 125): cv.step(now=1000 + s, wall=W)
    check("2ª tentativa 1 minuto depois", len(tentativas) == 2)
    t = 1125
    for _ in range(10):
        t += 61; cv.step(now=t, wall=W)
    check("depois de 5 tentativas, espaça para 1 a cada 5 minutos (não castiga a câmera)", len(tentativas) <= 2 + 5 + 1 and len(tentativas) < 12, len(tentativas))
    n = len(tentativas); t += 400; cv.step(now=t, wall=W)
    check("segue tentando indefinidamente, de 5 em 5 min", len(tentativas) == n + 1)
    CAM["ok"] = True; cv.step(now=t + 5, wall=W)
    check("câmera voltou: zera o contador e registra", cv._sem_camera_desde is None and cv._tent_religar == 0 and "câmera voltou" in (Path(td) / "convivio_log.txt").read_text(encoding="utf-8"))
    CAM["ok"] = False
    for s in range(0, 70): cv.step(now=t + 100 + s, wall=W)
    check("cai de novo: volta a tentar do começo (1 min)", len(tentativas) == n + 2)
    cv.configurar("religar_camera", "não"); n = len(tentativas)
    for s in range(0, 400): cv.step(now=t + 1000 + s, wall=W)
    check("opção desligada: não mexe na câmera", len(tentativas) == n)
with tempfile.TemporaryDirectory() as td:
    cv = novo(td, (True, "ligou")); CAM["ok"] = False
    for s in range(0, 70): cv.step(now=5000 + s, wall=W)
    check("registra no log a tentativa e o resultado", "tentativa 1 de religar: OK" in (Path(td) / "convivio_log.txt").read_text(encoding="utf-8"))
with tempfile.TemporaryDirectory() as td:
    cv = novo(td); cv._religar = lambda: (_ for _ in ()).throw(RuntimeError("driver travou"))
    for s in range(0, 70): cv.step(now=9000 + s, wall=W)
    check("erro ao religar não derruba o Jarvis (fica no log)", "religar a câmera falhou: driver travou" in (Path(td) / "convivio_log.txt").read_text(encoding="utf-8") and cv._religando is False)
print("== religar de verdade (start): respeita 'desligue a câmera'")
class Cam:
    def __init__(s, rodando, parou): s.r, s._stop = rodando, types.SimpleNamespace(is_set=lambda: parou)
    def is_running(s): return s.r
sp = types.ModuleType("actions.screen_processor"); chamadas = []
sp.start_background_camera = lambda: (chamadas.append(1), (True, "ok"))[1]
acts = types.ModuleType("actions"); acts.screen_processor = sp; sys.modules.update({"actions": acts, "actions.screen_processor": sp})
J = types.SimpleNamespace(ui=types.SimpleNamespace(muted=False), session=True, _awake=True, _is_speaking=False, _last_user_speech=0.0, plugin_say=lambda s: None)
C._inst = None; inst = C.start(J); C._inst = None
sp._BACKGROUND_CAMERA = Cam(False, True)
check("você mandou desligar: NÃO religa", inst._religar() == (False, "desligada por você; não religo") and not chamadas)
sp._BACKGROUND_CAMERA = Cam(True, False)
check("já está ligada: não faz nada", inst._religar() == (True, "já estava ligada") and not chamadas)
sp._BACKGROUND_CAMERA = Cam(False, False)
check("caiu sozinha: religa", inst._religar() == (True, "ok") and len(chamadas) == 1)
print(f"\n{ok} ok, {fail} falhas"); sys.exit(1 if fail else 0)
