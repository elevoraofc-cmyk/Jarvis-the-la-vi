import sys, types, time, tempfile, threading
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import convivio as C, mind as M, autonomy
ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print("  ok  ", name)
    else: fail += 1; print("  FALHA", name, extra)
autonomy.resume()
rng = np.random.default_rng(5)
def unit(v): return (v / np.linalg.norm(v)).astype(np.float32)
ID = {n: unit(rng.normal(size=128)) for n in ("dono", "lu")}
def face(n): return {"emb": unit(ID[n] + rng.normal(size=128) * 0.05), "area": 5000.0}
SC = {"faces": []}
C.Convivio._memoria_longa = staticmethod(lambda *a, **k: None)
ESTADO = {"mudo": False, "livre": True}
def novo(td):
    said = []
    cv = C.Convivio(say=said.append, can_speak=lambda: ESTADO["livre"], read_faces=lambda: (list(SC["faces"]), True),
                    json_path=Path(td) / "c.json", npz_path=Path(td) / "c.npz")
    cv.is_muted = lambda: ESTADO["mudo"]
    SC["faces"] = [face("dono")]; cv.cadastrar_dono(0.5, 0.01)
    cv.cfg["saudar_primeira_vez_do_dia"] = False          # aqui o foco é a volta/pessoas; a saudação do dia: test_dia.py
    return cv, said
W = datetime(2026, 11, 26, 15, 0, 0)
def passos(cv, t0, n, faces, wall=W):
    for s in range(n):
        SC["faces"] = faces; cv.step(now=t0 + s, wall=wall + timedelta(seconds=s))
    return t0 + n
def ciclo_volta(cv, avisar=True):
    cv._ultimo_dono = 1000
    t = passos(cv, 1000, 6, [face("dono")])
    if avisar: cv.avisar_saida("academia")
    t = passos(cv, t, 70, [], W + timedelta(seconds=6))
    return passos(cv, t, 6, [face("dono")], W + timedelta(seconds=200))
def log(td): return (Path(td) / "convivio_log.txt").read_text(encoding="utf-8")

print("== você volta")
with tempfile.TemporaryDirectory() as td:
    ESTADO.update(mudo=False, livre=True); cv, said = novo(td); ciclo_volta(cv)
    check("DESMUTADO: ao voltar ele pergunta como foi (comportamento normal)", len(said) == 1 and "academia" in said[0], said)
with tempfile.TemporaryDirectory() as td:
    ESTADO.update(mudo=True, livre=True); cv, said = novo(td); t = ciclo_volta(cv)
    check("MUDO: voltou avisando e ele NÃO fala nada", said == [] and cv._pend == [], said)
    check("o registro explica que foi por causa do mudo", "no mudo: não falei" in log(td), log(td))
    ESTADO["mudo"] = False; passos(cv, t, 30, [face("dono")], W + timedelta(seconds=300))
    check("desmutou depois: NÃO cumprimenta atrasado", said == [])
with tempfile.TemporaryDirectory() as td:
    ESTADO.update(mudo=True, livre=True); cv, said = novo(td); cv.cfg["saudar_volta_sem_aviso"] = True
    ciclo_volta(cv, avisar=False)
    check("MUDO + volta sem avisar (boas-vindas ligadas): também em silêncio", said == [])

print("== outras pessoas")
with tempfile.TemporaryDirectory() as td:
    ESTADO.update(mudo=False, livre=True); cv, said = novo(td)
    SC["faces"] = [face("lu")]; cv.apresentar("Lu", "mãe", 0.6, 0.01); cv.meta["saudacoes"] = {}
    ESTADO["mudo"] = True
    t = passos(cv, 5000, 8, [face("lu")])
    check("MUDO: a mãe entra e ele NÃO cumprimenta", said == [], said)
    ESTADO["mudo"] = False; t = passos(cv, t, 8, [face("lu")], W + timedelta(minutes=10))
    check("desmutou com ela ainda lá: NÃO cumprimenta atrasado (já contou como cumprimentada)", said == [], said)
    t = passos(cv, t, 8, [face("lu")], W + timedelta(days=1))
    check("no dia seguinte, desmutado: cumprimenta normalmente", len(said) == 1 and "Lu" in said[0], said)

print("== mutou com fala na fila")
with tempfile.TemporaryDirectory() as td:
    ESTADO.update(mudo=False, livre=False); cv, said = novo(td)         # ocupado: a fala fica na fila
    t = ciclo_volta(cv)
    check("fala ficou esperando na fila (ele estava ocupado)", said == [] and len(cv._pend) == 1)
    ESTADO["mudo"] = True; passos(cv, t, 2, [face("dono")], W + timedelta(seconds=300))
    check("mutou: a fala da fila foi descartada", cv._pend == [] and "descartei 1 fala" in log(td))
    ESTADO.update(mudo=False, livre=True); passos(cv, t + 3, 4, [face("dono")], W + timedelta(seconds=310))
    check("desmutou e ficou livre: não fala o que ficou para trás", said == [])

print("== ligação com o Jarvis de verdade (ui.muted)")
class UI: muted = False
J = types.SimpleNamespace(ui=UI(), session=True, _awake=True, _is_speaking=False, _last_user_speech=0.0,
                          plugin_say=lambda s: None, _loop=None)
C._inst = None
inst = C.start(J)
check("desmutado: pode falar", inst.why_not() == "ok" and inst.is_muted() is False, inst.why_not())
J.ui.muted = True
check("F4 (ui.muted) ligado: Convívio sabe que está no mudo", inst.is_muted() is True and "mudo" in inst.why_not(), inst.why_not())
J.ui.muted = False
check("desmutou: volta ao normal", inst.is_muted() is False)
C._inst = None

print("== a Mente (hábitos) também respeita o mudo")
J2 = types.SimpleNamespace(ui=UI(), session=True, _awake=True, _is_speaking=False, _last_user_speech=0.0, plugin_say=lambda s: said2.append(s))
said2 = []
m = M.Mind(J2)
check("Mente desmutada pode falar", m._can_speak() is True)
J2.ui.muted = True
check("Mente no mudo NÃO fala por iniciativa própria", m._can_speak() is False and m.say("x") is False and said2 == [])
abertos, tratados = [], []
H = types.SimpleNamespace(due=lambda: [{"id": "site:youtube|todos", "target": "site:youtube", "name": "YouTube", "status": "auto", "minute": 1140, "group": "todos os dias", "days": 8}],
                          mark_handled=lambda i: tratados.append(i), open_target=lambda h: (abertos.append(h["name"]) or "aberto"))
M.habits = H
m._habits_tick()
check("hábito 'sempre' no mudo: abre o site em silêncio (sem falar)", abertos == ["YouTube"] and said2 == [])
H.due = lambda: [{"id": "app:x|todos", "target": "app:x", "name": "X", "status": "ask", "minute": 1140, "group": "todos os dias", "days": 8}]
abertos.clear(); tratados.clear(); m._habits_tick()
check("hábito a perguntar no mudo: NÃO pergunta e NÃO marca como tratado (pode perguntar depois, desmutado)", tratados == [] and said2 == [])
J2.ui.muted = False; m._habits_tick()
check("desmutou dentro da janela do horário: aí sim pergunta", len(said2) == 1 and "HABIT_CHECK" in said2[0] and tratados == ["app:x|todos"], said2)
print(f"\n{ok} ok, {fail} falhas"); sys.exit(1 if fail else 0)
