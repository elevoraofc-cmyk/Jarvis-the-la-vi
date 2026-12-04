import sys, json, tempfile, types
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import convivio as C
ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print("  ok  ", name)
    else: fail += 1; print("  FALHA", name, extra)
rng = np.random.default_rng(21)
def unit(v): return (v / np.linalg.norm(v)).astype(np.float32)
ID = {n: unit(rng.normal(size=128)) for n in ("dono", "mae", "pai")}
def face(n): return {"emb": unit(ID[n] + rng.normal(size=128) * 0.05), "area": 5000.0}
SC = {"faces": [], "mudo": False}
C.Convivio._memoria_longa = staticmethod(lambda *a, **k: None)
def novo(td):
    said = []
    cv = C.Convivio(say=said.append, can_speak=lambda: True, read_faces=lambda: (list(SC["faces"]), True),
                    json_path=Path(td) / "c.json", npz_path=Path(td) / "c.npz")
    cv.is_muted = lambda: SC["mudo"]
    return cv, said
def cadastra(cv):
    SC["faces"] = [face("dono")]; cv.cadastrar_dono(0.5, 0.01)
    SC["faces"] = [face("mae")]; cv.apresentar("Lu", "mãe", 0.6, 0.01)
    SC["faces"] = [face("pai")]; cv.apresentar("Carlos", "pai", 0.6, 0.01)
    cv.meta["saudacoes"] = {}; cv.meta["dia_dono"] = ""
T = [10_000.0]
def passos(cv, n, faces, wall):
    for s in range(n):
        SC["faces"] = faces; T[0] += 1
        cv.step(now=T[0], wall=wall + timedelta(seconds=s))
def dt(d, h, m=0): return datetime(2026, 11, d, h, m, 0)
def tag(t): return t.split("]")[0].lstrip("[")

print("== 1ª vez do dia (dono)")
with tempfile.TemporaryDirectory() as td:
    cv, said = novo(td); cadastra(cv); cv._ultimo_dono = T[0]
    passos(cv, 5, [face("dono")], dt(27, 8, 0))
    check("1ª vez do dia (manhã): cumprimenta ANTES de você falar", len(said) == 1 and tag(said[0]) == "CONVIVIO_DIA", said)
    check("é manhã: manda perguntar como dormiu e se está tudo bem", "(it is morning)" in said[0] and "how he slept" in said[0] and "alright" in said[0])
    check("manda falar como amigo, em português, curto, sem ferramenta", "close friend" in said[0] and "Brazilian Portuguese" in said[0] and "TWO short sentences" in said[0] and "Do not call any tool" in said[0])
    passos(cv, 30, [face("dono")], dt(27, 8, 1))
    check("ficou na frente: não repete", len(said) == 1)
    passos(cv, 100, [], dt(27, 9, 0)); passos(cv, 5, [face("dono")], dt(27, 9, 10))
    check("saiu SEM avisar e voltou no mesmo dia: SILÊNCIO (só falava a da 1ª vez)", len(said) == 1, said)
    cv.avisar_saida(""); passos(cv, 100, [], dt(27, 10, 0)); passos(cv, 5, [face("dono")], dt(27, 10, 10))
    check("'já volto' (sem destino): ao voltar ele fala 'e aí, voltou?'", len(said) == 2 and tag(said[1]) == "CONVIVIO_VOLTA" and "right back" in said[1] and "Tudo certo" in said[1], said)
    check("'já volto' não pergunta 'como foi o quê' (não tinha destino)", "how that went" not in said[1])
    cv.avisar_saida("mercado"); passos(cv, 100, [], dt(27, 15, 0)); passos(cv, 5, [face("dono")], dt(27, 15, 30))
    check("'vou no mercado': ao voltar pergunta como foi", len(said) == 3 and "mercado" in said[2] and "how that went" in said[2], said)
    passos(cv, 100, [], dt(27, 19, 0)); passos(cv, 5, [face("dono")], dt(27, 19, 20))
    check("de novo sem avisar: silêncio", len(said) == 3)

print("== virada do dia e 24 h ligado")
with tempfile.TemporaryDirectory() as td:
    cv, said = novo(td); cadastra(cv); cv._ultimo_dono = T[0]
    passos(cv, 5, [face("dono")], dt(27, 21, 0))
    check("1ª vez que ele te vê, à noite: cumprimenta ('evening', pergunta como foi o dia, não 'dormiu bem')",
          len(said) == 1 and "(it is evening)" in said[0] and "how his day was" in said[0] and "slept" not in said[0], said)
    passos(cv, 100, [], dt(27, 23, 30)); passos(cv, 5, [face("dono")], dt(28, 0, 40))
    check("meia-noite NÃO é dia novo: não repete às 00:40", len(said) == 1, said)
    passos(cv, 100, [], dt(28, 1, 30)); passos(cv, 5, [face("dono")], dt(28, 3, 50))
    check("03:50 ainda é o mesmo 'dia' (virada é às 4h)", len(said) == 1)
    passos(cv, 100, [], dt(28, 4, 10)); passos(cv, 5, [face("dono")], dt(28, 4, 30))
    check("depois das 4h já é dia novo, mas antes das 5h30 ele espera (você pode estar dormindo à vista da câmera)", len(said) == 1, said)
    passos(cv, 5, [face("dono")], dt(28, 5, 31))
    check("5h31 e você ainda aí: cumprimenta de manhã", len(said) == 2 and "(it is morning)" in said[1], said)
    passos(cv, 100, [], dt(28, 14, 0)); passos(cv, 5, [face("dono")], dt(28, 14, 20))
    check("tarde do mesmo dia: não repete", len(said) == 2)
    passos(cv, 100, [], dt(28, 23, 0)); passos(cv, 5, [face("dono")], dt(29, 7, 30))
    check("dia seguinte: cumprimenta de novo (1 por dia)", len(said) == 3 and "(it is morning)" in said[2])

print("== não perde a saudação do dia")
with tempfile.TemporaryDirectory() as td:
    cv, said = novo(td); cadastra(cv); cv._ultimo_dono = T[0]
    SC["mudo"] = True; passos(cv, 5, [face("dono")], dt(27, 8, 0)); SC["mudo"] = False
    check("MUDO na 1ª vez do dia: não fala", said == [])
    passos(cv, 100, [], dt(27, 8, 30)); passos(cv, 5, [face("dono")], dt(27, 9, 0))
    check("desmutou depois no mesmo dia: não cumprimenta atrasado (a do dia foi consumida)", said == [], said)
    cv2 = C.Convivio(say=said.append, can_speak=lambda: True, read_faces=lambda: (list(SC["faces"]), True), json_path=Path(td) / "c.json", npz_path=Path(td) / "c.npz")
    cv2._ultimo_dono = T[0]; passos(cv2, 5, [face("dono")], dt(27, 11, 0))
    check("reiniciou o Jarvis no mesmo dia: lembra que já cumprimentou (não repete)", said == [])
    cv2.is_muted = lambda: False
    passos(cv2, 5, [face("dono")], dt(28, 8, 0))
    check("e no dia seguinte, depois de reiniciar, cumprimenta", len(said) == 1 and tag(said[0]) == "CONVIVIO_DIA")
with tempfile.TemporaryDirectory() as td:
    cv, said = novo(td); cadastra(cv); cv._ultimo_dono = T[0]
    cv._can_speak = lambda: False                          # Jarvis ocupado: a fala fica esperando
    passos(cv, 5, [face("dono")], dt(27, 8, 0)); check("ocupado: ficou na fila", said == [] and len(cv._pend) == 1)
    import time as _t; cv._pend[0]["ate"] = _t.monotonic() - 1      # expirou sem ninguém conseguir falar
    passos(cv, 3, [face("dono")], dt(27, 8, 10))
    cv._can_speak = lambda: True; passos(cv, 3, [face("dono")], dt(27, 8, 12))
    check("se a fala expirou sem sair, ele tenta de novo enquanto você está lá (não perde o dia)", len(said) == 1 and tag(said[0]) == "CONVIVIO_DIA", said)
with tempfile.TemporaryDirectory() as td:
    cv, said = novo(td); cadastra(cv); cv._ultimo_dono = T[0]
    cv.avisar_saida("dormir")                              # ontem à noite: "vou dormir"
    cv.meta["aviso"]["em"] = dt(26, 23, 30).isoformat(); cv.meta["aviso"]["vinculado"] = True
    passos(cv, 5, [face("dono")], dt(27, 7, 10))
    check("aviso de ontem à noite ('dormir') entra na saudação da manhã", len(said) == 1 and "dormir" in said[0] and "how that went" in said[0], said)
    check("e o aviso é consumido (não pergunta de novo depois)", cv.meta["aviso"]["usado"] is True)

print("== pessoas que você apresentou: 1 vez por dia")
with tempfile.TemporaryDirectory() as td:
    cv, said = novo(td); cadastra(cv); cv._ultimo_dono = T[0]
    passos(cv, 8, [face("mae")], dt(27, 9, 0))
    check("mãe entra pela 1ª vez no dia: cumprimenta pelo nome e pergunta como dormiu (manhã)", len(said) == 1 and "Lu" in said[0] and "BY NAME" in said[0] and "how they slept" in said[0], said)
    check("diz que é a mãe do dono", "mãe of your owner" in said[0])
    passos(cv, 100, [], dt(27, 9, 30)); passos(cv, 8, [face("mae")], dt(27, 16, 0))
    check("volta a aparecer à tarde: NÃO cumprimenta de novo (só 1 vez por dia)", len(said) == 1)
    passos(cv, 8, [face("pai")], dt(27, 18, 0))
    check("o pai, 1ª vez dele hoje: cumprimenta ('Carlos'), sem 'dormiu bem' (já é tarde)", len(said) == 2 and "Carlos" in said[1] and "slept" not in said[1], said)
    passos(cv, 8, [face("mae")], dt(28, 8, 0))
    check("dia seguinte: a mãe é cumprimentada de novo", len(said) == 3 and "Lu" in said[2])
    cv.cfg["silencio"] = "23:00-07:00"; passos(cv, 8, [face("pai")], dt(29, 23, 40))
    check("visita à noite (23h–7h): silêncio, como antes", len(said) == 3)
    cv.configurar("uma_vez_por_dia", "não"); cv.meta["saudacoes"]["carlos"] = dt(30, 9, 0).isoformat()
    passos(cv, 8, [face("pai")], dt(30, 15, 0))
    check("(opção) desligando 'uma vez por dia' volta a regra por horas", len(said) == 4, said)

print("== configuração")
with tempfile.TemporaryDirectory() as td:
    cv, said = novo(td)
    check("padrões: dia às 4h, não cumprimenta antes das 5h30, boas-vindas sem aviso desligadas",
          cv.cfg["virada_do_dia"] == "04:00" and cv.cfg["dono_cedo"] == "05:30" and cv.cfg["saudar_volta_sem_aviso"] is False and cv.cfg["saudar_primeira_vez_do_dia"] is True)
    check("config inválida é rejeitada", "HH:MM" in cv.configurar("virada_do_dia", "tarde") and "HH:MM" in cv.configurar("dono_cedo", "25h"))
    cv.configurar("saudar_primeira_vez_do_dia", "não"); cadastra(cv); cv._ultimo_dono = T[0]
    passos(cv, 5, [face("dono")], dt(27, 8, 0))
    check("dá para desligar a saudação do dia", said == [])
    cv.configurar("saudar_primeira_vez_do_dia", "sim"); cv.configurar("virada_do_dia", "05:00"); cv.meta["dia_dono"] = ""
    check("a virada do dia é configurável", cv._dia(dt(27, 4, 59)) == "2026-11-26" and cv._dia(dt(27, 5, 0)) == "2026-11-27")
print("== a ferramenta 'avisar_saida' aceita 'já volto'")
import importlib.util
sp = importlib.util.spec_from_file_location("pl", Path(__file__).resolve().parent.parent / "plugins" / "convivio_saida.py"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
check("destino é opcional e a descrição cita 'já volto'", m.PLUGIN["parameters"]["required"] == [] and "já volto" in m.PLUGIN["description"] and "destino empty" in m.PLUGIN["description"])
with tempfile.TemporaryDirectory() as td:
    cv, said = novo(td); C._inst = cv
    check("sem destino: grava o aviso (antes recusava)", m.run({"destino": ""}) == "ok" and cv.meta["aviso"] is not None and cv.meta["aviso"]["destino"] == "")
    C._inst = None
print(f"\n{ok} ok, {fail} falhas"); sys.exit(1 if fail else 0)
