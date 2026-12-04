import sys, json, time, tempfile, os
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import convivio as C

rng = np.random.default_rng(7)
def unit(v): return (v / np.linalg.norm(v)).astype(np.float32)
ID = {n: unit(rng.normal(size=128)) for n in ("dono", "lu", "pedro", "estranho")}
def face(n, area=5000.0): return {"emb": unit(ID[n] + rng.normal(size=128) * 0.05), "area": area}
ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print("  ok  ", name)
    else: fail += 1; print("  FALHA", name, extra)

SCEN = {"faces": [], "cam": True}
def new(td, can=True):
    said = []
    cv = C.Convivio(say=said.append, can_speak=lambda: SCEN.get("can", True),
                    read_faces=lambda: (list(SCEN["faces"]), SCEN["cam"]),
                    json_path=Path(td) / "c.json", npz_path=Path(td) / "c.npz")
    cv.cfg["saudar_primeira_vez_do_dia"] = False          # estes testes são sobre o "voltou"; o do dia está em test_dia.py
    return cv, said
def enroll(cv):
    SCEN.update(faces=[face("dono")], cam=True)
    return cv.cadastrar_dono(segundos=0.6, pausa=0.01)
def run(cv, t0, secs, faces, wall0, cam=True):
    SCEN.update(faces=faces, cam=cam)
    for s in range(secs):
        SCEN["faces"] = faces if not callable(faces) else faces(s)
        cv.step(now=t0 + s, wall=wall0 + timedelta(seconds=s))
    return t0 + secs

W = datetime(2026, 11, 21, 15, 0, 0)

print("== cadastro do dono e privacidade")
with tempfile.TemporaryDirectory() as td:
    cv, said = new(td)
    SCEN.update(faces=[], cam=True)
    check("sem rosto: pede de novo", "Só consegui 0" in cv.cadastrar_dono(0.3, 0.01))
    SCEN.update(faces=[face("dono"), face("lu")], cam=True)
    check("dono precisa estar sozinho no quadro", "Só consegui 0" in cv.cadastrar_dono(0.3, 0.01))
    r = enroll(cv); check("cadastra o dono", "guardei o seu rosto" in r and "dono" in cv.emb, r)
    z = np.load(Path(td) / "c.npz"); a = z["dono"]
    check("só vetores 128-d float32 (sem foto)", a.dtype == np.float32 and a.shape[1] == 128 and Path(td, "c.npz").stat().st_size < 60_000)
    check("json sem imagens", "jpg" not in Path(td, "c.json").read_text().lower())

print("== saiu AVISANDO, voltou")
with tempfile.TemporaryDirectory() as td:
    cv, said = new(td); enroll(cv); cv._ultimo_dono = 1000
    t = run(cv, 1000, 6, [face("dono")], W)
    check("começou presente, silêncio ao abrir", cv._st["estado"] == "presente" and said == [])
    check("aviso anotado", "academia" in cv.avisar_saida("na academia"))
    t = run(cv, t, 30, [], W + timedelta(seconds=6))
    check("30 s sem rosto ainda não é saída", cv._st["estado"] == "presente")
    t = run(cv, t, 30, [], W + timedelta(seconds=36))
    check("depois de ~40 s = ausente", cv._st["estado"] == "ausente")
    check("aviso ligado à saída", cv.meta["aviso"]["vinculado"] is True)
    t = run(cv, t, 300, [], W + timedelta(seconds=126))
    t = run(cv, t, 1, [face("dono")], W + timedelta(seconds=430))
    check("rosto de passagem (1 leitura) não dispara", said == [])
    t = run(cv, t, 5, [face("dono")], W + timedelta(seconds=432))
    check("voltou e sentou: puxa conversa ANTES de você falar", len(said) == 1 and "na academia" in said[0] and "how that went" in said[0], said)
    check("aviso consumido", cv.meta["aviso"]["usado"] is True)
    t = run(cv, t, 5, [face("dono")], W + timedelta(seconds=440))
    check("não repete", len(said) == 1)

print("== saiu SEM avisar")
with tempfile.TemporaryDirectory() as td:
    cv, said = new(td); enroll(cv); cv._ultimo_dono = 1000
    t = run(cv, 1000, 6, [face("dono")], W)
    t = run(cv, t, 400, [], W + timedelta(seconds=6))
    t = run(cv, t, 6, [face("dono")], W + timedelta(seconds=410))
    check("voltou SEM ter avisado 'já volto': silêncio (é o padrão pedido)", said == [], said)
    cv.configurar("saudar_volta_sem_aviso", "sim")
    t = run(cv, t, 400, [], W + timedelta(seconds=420)); t = run(cv, t, 6, [face("dono")], W + timedelta(seconds=830))
    check("se você LIGAR a opção, dá boas-vindas simples, sem perguntar nada", len(said) == 1 and "WITHOUT asking" in said[0] and "Que bom" in said[0], said)
    cv.configurar("saudar_volta_sem_aviso", "não")
    t = run(cv, t, 400, [], W + timedelta(seconds=1250)); t = run(cv, t, 6, [face("dono")], W + timedelta(seconds=1660))
    check("e desligando de novo, volta ao silêncio", len(said) == 1)

print("== casos de borda do 'voltou'")
with tempfile.TemporaryDirectory() as td:
    cv, said = new(td); enroll(cv); cv._ultimo_dono = 1000
    t = run(cv, 1000, 6, [face("dono")], W)
    cv.avisar_saida("banheiro"); cv.cfg["min_ausencia_s"] = 300
    t = run(cv, t, 100, [], W + timedelta(seconds=6)); t = run(cv, t, 6, [face("dono")], W + timedelta(seconds=110))
    check("saída mais curta que o mínimo configurado não vira conversa", said == [])
    cv2, said2 = new(td); cv2._ultimo_dono = 1000
    cv2.meta["aviso"] = {"destino": "escola", "em": (W - timedelta(hours=30)).isoformat(), "usado": False, "vinculado": True}
    run(cv2, 1000, 6, [face("dono")], W)
    check("aviso de 30 h atrás expirou", said2 == [])
    cv3, said3 = new(td); cv3._ultimo_dono = 1000
    cv3.meta["aviso"] = {"destino": "escola", "em": (W - timedelta(hours=5)).isoformat(), "usado": False, "vinculado": False}
    run(cv3, 1000, 6, [face("dono")], W)
    check("reabriu o Jarvis e há aviso de 5 h: pergunta da escola", len(said3) == 1 and "escola" in said3[0])
    cv4, said4 = new(td); cv4._ultimo_dono = 1000
    cv4.meta["aviso"] = None
    run(cv4, 1000, 6, [face("dono")], W); run(cv4, 1006, 600, [], W, cam=False)
    check("câmera sem imagem: nunca conclui que saiu", cv4._st["estado"] == "presente")

print("== apresentar pessoas")
with tempfile.TemporaryDirectory() as td:
    cv, said = new(td); enroll(cv)
    SCEN.update(faces=[face("dono", 9000), face("lu", 4000)], cam=True)
    r = cv.apresentar("Lu", "mãe", segundos=0.6, pausa=0.01)
    check("apresentou a mãe (ignora o dono no quadro)", "Guardei o rosto de Lu" in r and "lu" in cv.emb and "esquecer" in r, r)
    check("não confundiu a mãe com o dono", cv._match(face("lu")["emb"])[0] == "lu" and cv._match(face("dono")["emb"])[0] == "dono")
    SCEN.update(faces=[face("lu")], cam=True)
    r = cv.apresentar("Maria", "tia", segundos=0.5, pausa=0.01)
    check("mesmo rosto com outro nome: recusa e avisa", "já conheço como Lu" in r, r)
    SCEN["faces"] = [face("lu"), face("pedro")]
    flip = {"i": 0}
    def alt(): flip["i"] += 1; return ([face("lu") if flip["i"] % 2 else face("pedro", 9999)], True)
    cv.read_faces = alt
    r = cv.apresentar("Pedro", "irmão", segundos=0.5, pausa=0.01)
    check("duas pessoas alternando = leituras inconsistentes, recusa", "inconsistentes" in r or "já conheço" in r, r)
    cv.read_faces = lambda: (list(SCEN["faces"]), SCEN["cam"])
    SCEN.update(faces=[face("pedro")], cam=True)
    r = cv.apresentar("Pedro", "irmão", segundos=0.6, pausa=0.01)
    check("apresentou o irmão", "Guardei o rosto de Pedro" in r, r)
    cv2 = C.Convivio(say=said.append, json_path=Path(td) / "c.json", npz_path=Path(td) / "c.npz", read_faces=lambda: ([], True))
    check("lembra depois de reabrir (persistência)", set(cv2.emb) == {"dono", "lu", "pedro"} and cv2.meta["pessoas"]["lu"]["relacao"] == "mãe")

print("== cumprimentar")
with tempfile.TemporaryDirectory() as td:
    cv, said = new(td); enroll(cv)
    SCEN.update(faces=[face("lu")], cam=True); cv.apresentar("Lu", "mãe", 0.6, 0.01)
    cv.meta["saudacoes"] = {}                                   # como se fosse outro dia
    t = run(cv, 1000, 6, [face("lu")], W)
    check("mãe entra: cumprimenta pelo nome", len(said) == 1 and "Lu" in said[0] and "mãe" in said[0] and "BY NAME" in said[0], said)
    t = run(cv, t, 20, [face("lu")], W + timedelta(seconds=6))
    check("não repete enquanto ela está lá", len(said) == 1)
    t = run(cv, t, 6, [face("lu")], W + timedelta(hours=2))
    check("2 h depois (mesmo dia) não repete", len(said) == 1)
    t = run(cv, t, 6, [face("lu")], W + timedelta(hours=5))
    check("5 h depois (mesmo dia) também não: é 1 vez por dia", len(said) == 1)
    t = run(cv, t, 6, [face("lu")], W + timedelta(days=1))
    check("no dia seguinte cumprimenta de novo", len(said) == 2)
    cv.meta["saudacoes"] = {}; n = len(said)
    run(cv, t, 6, [face("lu")], datetime(2026, 11, 21, 23, 40))
    check("de madrugada/noite (23h–7h) não cumprimenta visita", len(said) == n)
    run(cv, t + 10, 6, [face("estranho")], W)
    check("estranho: não fala nada e não guarda nada", len(said) == n and "estranho" not in cv.emb and cv._desconhecidos == 1)
    SCEN["can"] = False; cv.meta["saudacoes"] = {}
    t2 = run(cv, t + 100, 6, [face("lu")], W + timedelta(days=1))
    check("enquanto você fala/ele fala: adia, não interrompe", len(said) == n)
    SCEN["can"] = True; run(cv, t2, 2, [face("lu")], W + timedelta(days=1, seconds=7))
    check("quando fica livre, cumprimenta", len(said) == n + 1)
    SCEN.pop("can")

print("== esquecer / config")
with tempfile.TemporaryDirectory() as td:
    cv, said = new(td); enroll(cv); SCEN.update(faces=[face("lu")]); cv.apresentar("Lu", "mãe", 0.6, 0.01)
    check("esquecer sem confirmação NÃO apaga (memória permanente)", "Ainda NÃO apaguei" in cv.esquecer("Lu") and "lu" in cv.emb)
    check("esquece a Lu (com confirmação)", "Esqueci" in cv.esquecer("Lu", confirmar=True) and "lu" not in cv.emb and "lu" not in np.load(Path(td) / "c.npz").files)
    check("esquecer quem não conhece", "Não conheço" in cv.esquecer("Zé"))
    check("config silêncio inválido", "HH:MM" in cv.configurar("silencio", "tarde"))
    check("config silêncio ok", cv.configurar("silencio", "22:00-08:00") == "Ajustado." and cv.cfg["silencio"] == "22:00-08:00")
    check("esquecer tudo pede confirmação", "Ainda NÃO apaguei" in cv.esquecer_tudo() and "dono" in cv.emb)
    check("esquecer tudo apaga inclusive o dono (confirmado)", "Apaguei" in cv.esquecer_tudo(confirmar=True) and cv.emb == {})
    cv.configurar("ativo", "não"); SCEN.update(faces=[face("dono")]); cv.step(now=1, wall=W)
    check("desligado: não observa", cv._hist.get("dono") is None or len(cv._hist["dono"]) == 0)

print("== novidades desta versão")
def face_cos(base, c, area=5000.0):          # rosto com cosseno ~c em relação a `base`
    o = rng.normal(size=128); o -= o.dot(ID[base]) * ID[base]; o /= np.linalg.norm(o)
    return {"emb": unit(c * ID[base] + np.sqrt(1 - c * c) * o), "area": area}
with tempfile.TemporaryDirectory() as td:
    cv, said = new(td); enroll(cv); cv._ultimo_dono = 1000
    check("seu rosto com luz ruim (parecido ~0,6) ainda é você", cv._match(face_cos("dono", 0.62)["emb"])[0] == "dono")
    check("cos 0,30 NÃO é você", cv._match(face_cos("dono", 0.30)["emb"])[0] is None)
    t = run(cv, 1000, 6, [face("dono")], W)
    cv.avisar_saida("mercado")
    t = run(cv, t, 120, [face_cos("dono", 0.2)], W + timedelta(seconds=6))
    check("rosto não reconhecido na câmera (você de lado?) NÃO conta como saída", cv._st["estado"] == "presente")
    t = run(cv, t, 120, [], W + timedelta(seconds=130))
    check("câmera vazia = saiu", cv._st["estado"] == "ausente")
    log = (Path(td) / "convivio_log.txt").read_text(encoding="utf-8")
    check("registro em arquivo (SAIU)", "SAIU" in log and "olhos ok" in log, log)
    t = run(cv, t, 5, [face("dono")], W + timedelta(seconds=300))
    log = (Path(td) / "convivio_log.txt").read_text(encoding="utf-8")
    check("registro: VOLTOU e FALEI", "VOLTOU" in log and "FALEI" in log, log)
    check("diagnóstico mostra estado e registros", "Últimos registros" in cv.diagnostico() and "FALEI" in cv.diagnostico())
with tempfile.TemporaryDirectory() as td:
    cv, said = new(td); enroll(cv); cv._ultimo_dono = 1000
    SCEN["can"] = False; cv.why_not = lambda: "ele está falando"
    t = run(cv, 1000, 6, [face("dono")], W); cv.avisar_saida("mercado"); t = run(cv, t, 60, [], W + timedelta(seconds=6))
    t = run(cv, t, 4, [face("dono")], W + timedelta(seconds=70))
    log = (Path(td) / "convivio_log.txt").read_text(encoding="utf-8")
    check("quando não pode falar, o registro diz o motivo", "ele está falando" in log, log)
    SCEN["can"] = True; run(cv, t, 2, [face("dono")], W + timedelta(seconds=80))
    check("e fala assim que puder (dentro de 5 min)", len(said) == 1 and "mercado" in said[0])
    SCEN.pop("can")

print("== migração de quem já usava a versão anterior")
with tempfile.TemporaryDirectory() as td:
    old = {"pessoas": {}, "aviso": None, "saudacoes": {},
           "cfg": {"ativo": True, "ausente_apos_s": 90, "min_ausencia_s": 180, "silencio": "22:00-08:00",
                   "horas_entre_saudacoes": 6, "saudar_volta_sem_aviso": False, "aviso_valido_horas": 12}}
    (Path(td) / "c.json").write_text(json.dumps(old), encoding="utf-8")
    cv = C.Convivio(json_path=Path(td) / "c.json", npz_path=Path(td) / "c.npz", read_faces=lambda: ([], True))
    check("regras antigas (90 s / 3 min / mudo) viram as novas", cv.cfg["ausente_apos_s"] == 40 and cv.cfg["min_ausencia_s"] == 45
          and cv.cfg["saudar_volta_sem_aviso"] is False and cv.cfg["saudar_primeira_vez_do_dia"] is True)
    check("mas o que você personalizou fica (silêncio, horas)", cv.cfg["silencio"] == "22:00-08:00" and cv.cfg["horas_entre_saudacoes"] == 6)
    cv._salvar(); cv2 = C.Convivio(json_path=Path(td) / "c.json", npz_path=Path(td) / "c.npz", read_faces=lambda: ([], True))
    cv2.configurar("saudar_volta_sem_aviso", "não"); cv3 = C.Convivio(json_path=Path(td) / "c.json", npz_path=Path(td) / "c.npz", read_faces=lambda: ([], True))
    check("depois de migrado, sua escolha futura é respeitada", cv3.cfg["saudar_volta_sem_aviso"] is False)

print("== ferramenta silenciosa 'avisar_saida'")
import importlib.util
def carregar(nome):
    sp = importlib.util.spec_from_file_location("pl_" + nome, Path(__file__).resolve().parent.parent / "plugins" / f"{nome}.py")
    m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
ps = carregar("convivio_saida")
check("declarada NON_BLOCKING + SILENT (o modelo não comenta)", ps.PLUGIN["behavior"] == "NON_BLOCKING" and ps.PLUGIN["scheduling"] == "SILENT")
check("a descrição proíbe dizer 'anotando'", "Never say that you are noting" in ps.PLUGIN["description"])
with tempfile.TemporaryDirectory() as td:
    cv, said = new(td); C._inst = cv
    check("grava o aviso e devolve só 'ok'", ps.run({"destino": "academia"}) == "ok" and cv.meta["aviso"]["destino"] == "academia")
    C._inst = None
    check("sem módulo ativo: não quebra", ps.run({"destino": "x"}) == "ok")
pc = carregar("convivio")
check("convivio não manda mais o modelo narrar a saída", "Leaving the room is handled by the separate tool" in pc.PLUGIN["description"])
print(f"\n{ok} ok, {fail} falhas"); sys.exit(1 if fail else 0)
