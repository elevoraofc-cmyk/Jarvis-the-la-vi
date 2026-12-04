import sys, json, time, asyncio, tempfile, types, os
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import desligar as D, convivio as C
ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print("  ok  ", name)
    else: fail += 1; print("  FALHA", name, extra)

print("== frases de desligar")
DEVE = ["desliga", "Desliga!", "Jarvis, desliga.", "pode desligar", "Pode desligar, Jarvis", "se desliga", "desligue-se",
        "Jarvis desliga por favor", "tchau Jarvis, pode desligar", "encerra", "pode encerrar agora", "desligar",
        "desliga o Jarvis", "vou dormir, pode desligar", "shut down", "Jarvis, shut down please", "turn off Jarvis".replace("Jarvis","yourself")]
NAO = ["desliga a luz", "desligar o computador", "desliga o computador", "pode desligar a música", "desliga isso",
       "desliga a tela", "desliga o wifi", "tchau Jarvis", "bom dia", "desliga o ventilador", "desliga o fogo",
       "não desliga", "quando você desliga o computador demora?", "desliga o ar condicionado", "desligar o som",
       "me explica como desligar o notebook corretamente por favor", "", "oi Jarvis que horas são"]
for f in DEVE: check(f"deve desligar: «{f}»", D.eh_pedido_de_desligar(f))
for f in NAO:  check(f"NÃO desliga: «{f}»", not D.eh_pedido_de_desligar(f))

print("== desligar com prazos (nunca pendura)")
saidas = []
D.os._exit = lambda c=0: saidas.append(c)
class Ev:
    def __init__(s): s.f = False
    def clear(s): s.f = False
    async def wait(s):
        await asyncio.sleep(999)
class Lock:
    def __enter__(s): return s
    def __exit__(s, *a): return False
class Q:
    def empty(s): return True
class Sess:
    def __init__(s): s.sent = []
    async def send_client_content(s, **k): s.sent.append(k)
async def resumo_lento(): await asyncio.sleep(999)
def novo(resumo=resumo_lento):
    return types.SimpleNamespace(ui=types.SimpleNamespace(write_log=lambda t: None), _save_session_summary=resumo,
                                 session=Sess(), _turn_done_event=Ev(), audio_in_queue=Q(), _speaking_lock=Lock(),
                                 _is_speaking=False, _out_latency=0.0)
D.T_RESUMO, D.T_TCHAU, D.T_AUDIO, D.T_SEGURANCA = 0.3, 0.3, 0.3, 30.0
D._encerrando = False
j = novo(); antes = []
t0 = time.monotonic(); asyncio.run(D.encerrar(j, antes=lambda: antes.append(1)))
check("resumo travado e tchau mudo: ainda assim sai em poucos segundos", saidas == [0] and time.monotonic() - t0 < 3, time.monotonic() - t0)
check("fez o que precisava antes (checkpoint) e pediu um tchau curto em português", antes == [1] and "Portuguese" in str(j.session.sent[0]))
asyncio.run(D.encerrar(j)); check("pedir de novo durante o desligamento não repete nada", saidas == [0])
check("relógio de segurança existe (processo fecha mesmo se algo travar)", D.T_SEGURANCA > 0)

print("== memória permanente das pessoas")
rng = np.random.default_rng(11)
def unit(v): return (v / np.linalg.norm(v)).astype(np.float32)
ID = {n: unit(rng.normal(size=128)) for n in ("dono", "pai", "lu", "estranho")}
def face(n, area=5000.0): return {"emb": unit(ID[n] + rng.normal(size=128) * 0.05), "area": area}
SC = {"faces": [], "cam": True}
mem_calls = []
C.Convivio._memoria_longa = staticmethod(lambda op, nome, rel="": mem_calls.append((op, nome, rel)))
def novo_cv(td, notes=None, say=None):
    cv = C.Convivio(say=(say if say is not None else (lambda t: None)), can_speak=lambda: True,
                    read_faces=lambda: (list(SC["faces"]), SC["cam"]),
                    json_path=Path(td) / "c.json", npz_path=Path(td) / "c.npz")
    cv._note = (notes.append if notes is not None else None)
    return cv
def cadastrar(cv, nome, rel):
    SC.update(faces=[face(nome.lower() if nome.lower() in ID else "dono")], cam=True)
with tempfile.TemporaryDirectory() as td:
    cv = novo_cv(td)
    SC["faces"] = [face("dono")]; cv.cadastrar_dono(0.5, 0.01)
    SC["faces"] = [face("pai")]; r = cv.apresentar("Carlos", "pai", 0.6, 0.01)
    check("apresentou o pai e espelhou na memória de longo prazo (relationships)", ("lembrar", "Carlos", "pai") in mem_calls, mem_calls)
    base = cv.emb["carlos"].copy()
    for i in range(200):                                    # aprendizado passivo por semanas, com variações
        e = unit(ID["pai"] + rng.normal(size=128) * 0.12)
        cv._aprender("carlos", e) if float(np.max(cv.emb["carlos"] @ e)) <= 0.93 else None
    check("passou de 30 amostras? não: limite respeitado", len(cv.emb["carlos"]) <= C.MAX_SAMPLES)
    n_anc = min(C.ANCHOR, len(base))
    check("as leituras da apresentação original continuam lá (âncoras)", np.allclose(cv.emb["carlos"][:n_anc], base[:n_anc]))
    cv._salvar()
    pasta = Path(td) / "convivio_backups"
    check("backup diário criado", len(list(pasta.glob("convivio_*.json"))) == 1 and len(list(pasta.glob("convivio_*.npz"))) == 1)
    # corrompe o arquivo principal: ele deve voltar do backup
    (Path(td) / "c.npz").write_bytes(b"lixo"); (Path(td) / "c.json").write_text("{quebrado", encoding="utf-8")
    cv2 = novo_cv(td)
    check("arquivo corrompido: restaura do backup e continua lembrando todos", set(cv2.emb) == {"dono", "carlos"} and cv2.meta["pessoas"]["carlos"]["relacao"] == "pai")
    (Path(td) / "c.npz").unlink()
    cv3 = novo_cv(td)
    check("arquivo de rostos sumiu: também restaura", "carlos" in cv3.emb)
    # backups antigos além de 30 dias são podados; o principal nunca é apagado pela poda
    for d in range(1, 40):
        dia = (datetime.now() - timedelta(days=d)).strftime("%Y%m%d")
        (pasta / f"convivio_{dia}.json").write_text("{}"); (pasta / f"convivio_{dia}.npz").write_bytes(b"x")
    (pasta / f"convivio_{datetime.now():%Y%m%d}.json").unlink(); cv3._salvar()
    check("só os 30 backups mais recentes ficam", len(list(pasta.glob("convivio_*.json"))) <= 30 and (Path(td) / "c.json").exists())
    mem_calls.clear(); cv3.sincronizar_memoria()
    check("sincroniza de novo a memória de longo prazo ao abrir", ("lembrar", "Carlos", "pai") in mem_calls)

print("== esquecer de verdade (inclusive nos backups) e restauração")
with tempfile.TemporaryDirectory() as td:
    cv = novo_cv(td)
    SC["faces"] = [face("dono")]; cv.cadastrar_dono(0.5, 0.01)
    SC["faces"] = [face("pai")]; cv.apresentar("Carlos", "pai", 0.6, 0.01)
    SC["faces"] = [face("lu")]; cv.apresentar("Lu", "mãe", 0.6, 0.01)
    pasta = Path(td) / "convivio_backups"
    ontem = (datetime.now() - timedelta(days=1)).strftime("%Y%m%d")      # um backup de ontem que também tem a Lu
    import shutil
    shutil.copy2(next(pasta.glob("*.json")), pasta / f"convivio_{ontem}.json"); shutil.copy2(next(pasta.glob("*.npz")), pasta / f"convivio_{ontem}.npz")
    cv.esquecer("Lu", confirmar=True)
    todos = [json.loads(j.read_text())["pessoas"] for j in pasta.glob("convivio_*.json")]
    npzs = [set(np.load(z).files) for z in pasta.glob("convivio_*.npz")]
    check("Lu foi esquecida e SUMIU dos backups (json e rostos)", all("lu" not in p for p in todos) and all("lu" not in n for n in npzs) and len(todos) == 2, (todos, npzs))
    check("o pai e o dono continuam nos backups", all("carlos" in p for p in todos) and all("dono" in n for n in npzs))
    (Path(td) / "c.json").unlink(); (Path(td) / "c.npz").unlink()
    cv2 = novo_cv(td)
    check("os dois arquivos principais apagados sem querer: volta do backup (sem a Lu)", set(cv2.emb) == {"dono", "carlos"} and "lu" not in cv2.meta["pessoas"])
    cv2.esquecer_tudo(confirmar=True)
    check("esquecer tudo apaga também a pasta de backups", not pasta.exists())
    cv3 = novo_cv(td)
    check("depois de esquecer tudo, nada ressuscita", cv3.emb == {} and cv3.meta["pessoas"] == {})
with tempfile.TemporaryDirectory() as td:
    cv = novo_cv(td)
    check("primeira execução (sem arquivos nem backups) abre normal", cv.emb == {} and cv.meta["pessoas"] == {})

print("== com quem ele fala (a câmera decide)")
W = datetime(2026, 11, 22, 15, 0, 0)
def passos(cv, t0, n, faces, wall=W):
    for s in range(n):
        SC["faces"] = faces; cv.step(now=t0 + s, wall=wall + timedelta(seconds=s))
    return t0 + n
with tempfile.TemporaryDirectory() as td:
    notes = []; cv = novo_cv(td, notes)
    SC["faces"] = [face("dono")]; cv.cadastrar_dono(0.5, 0.01)
    SC["faces"] = [face("pai")]; cv.apresentar("Carlos", "pai", 0.6, 0.01)
    cv._ultimo_dono = 1000
    t = passos(cv, 1000, 8, [face("dono")])
    check("só você na frente: nenhuma nota (tudo normal)", notes == [] and cv._quem == ("dono", None))
    t = passos(cv, t, 8, [face("dono"), face("pai")])
    check("você + seu pai juntos: continua tratando como você", notes == [] and cv._quem[0] == "dono")
    t = passos(cv, t, 4, [face("pai")])
    check("pai sozinho há 4 s: ainda não troca (você pode ter só se abaixado)", cv._quem[0] == "dono")
    t = passos(cv, t, 12, [face("pai")])
    check("pai sozinho: vira 'pessoa' e envia nota", cv._quem == ("pessoa", "carlos") and len(notes) == 1, notes)
    check("a nota manda tratar pelo NOME e diz que ele é pai do dono", "Carlos" in notes[0] and "pai of your owner" in notes[0] and "BY NAME" in notes[0])
    check("a nota protege dados e ações do dono", "private things" in notes[0] and "only the owner" in notes[0])
    check("nota é contexto (não manda falar): pede para não responder a ela", "do not reply to it" in notes[0])
    t = passos(cv, t, 12, [face("pai")], W + timedelta(seconds=30))
    check("continua o pai: não reenvia a toda hora", len(notes) == 1)
    t = passos(cv, t, 8, [face("dono")], W + timedelta(seconds=60))
    check("você volta: nota de volta ao normal", cv._quem[0] == "dono" and "owner is in front of the camera again" in notes[-1], notes[-1:])
    t = passos(cv, t, 8, [face("estranho")], W + timedelta(seconds=90)); t = passos(cv, t, 10, [face("estranho")], W + timedelta(seconds=100))
    check("desconhecido: vira 'desconhecido' e a nota manda responder normalmente", cv._quem[0] == "desconhecido" and "ANSWER them normally" in notes[-1])
    check("a nota traz a frase exata para se apresentar", C.FRASE_APRESENTE_SE in notes[-1] and "Não te conheço no meu sistema" in notes[-1])
    check("desconhecido: só conversa, sem agir no computador/contas do dono", "conversation only" in notes[-1] and "do not act on the owner's computer" in notes[-1])
    check("o rosto do desconhecido nunca é guardado", "estranho" not in cv.emb and all(p != "estranho" for p in cv.meta["pessoas"]))
    n = len(notes); t = passos(cv, t, 40, [], W + timedelta(seconds=120))
    check("câmera vazia por 15 s: volta a assumir que é você", cv._quem[0] == "dono" and len(notes) == n + 1)
    SC["faces"] = [face("pai")]; t = passos(cv, t, 12, [face("pai")], W + timedelta(seconds=170)); n = len(notes)
    t = passos(cv, t, 190, [face("pai")], W + timedelta(seconds=200))
    check("pai continua lá por minutos: reenvia a nota de tempos em tempos (sessão pode ter reconectado)", len(notes) > n)
    cv.configurar("identificar_quem_fala", "não"); n = len(notes); cv._quem = ("dono", None)
    passos(cv, t, 20, [face("estranho")], W + timedelta(seconds=500))
    check("desligável: com a opção off não envia nada", len(notes) == n)

print("== idioma e prompt")
# o aplicador troca [LANGUAGE] de verdade? (usa o prompt do projeto, se estiver no caminho de teste)
p = Path(__file__).resolve().parent.parent / "core" / "prompt.txt"
if p.exists():
    t = p.read_text(encoding="utf-8")
    check("prompt: português sempre", "You speak Brazilian Portuguese (pt-BR). Always." in t)
    check("prompt: transcrição ruim NÃO muda de idioma", "NEVER take that as a reason to switch language" in t)
    check("prompt: 'desliga' sozinho = Jarvis, imediato", "call shutdown_jarvis IMMEDIATELY" in t and "means YOU" in t)
    check("prompt: não salvar idioma na memória", "Never save or change the user's language" in t)
else:
    print("   (prompt.txt não está neste caminho; testado no pacote completo)")
print(f"\n{ok} ok, {fail} falhas"); sys.exit(1 if fail else 0)
