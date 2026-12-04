import sys, json, time, tempfile
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import tela as T, autonomy
ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print("  ok  ", name)
    else: fail += 1; print("  FALHA", name, extra)
td = Path(tempfile.mkdtemp()); T._CFG = td / "tela_config.json"; autonomy.resume()
MON = {"left": 0, "top": 0, "width": 1920, "height": 1080}
CLIQUES, VISOES, PROMPTS = [], [], []
JAN = {"v": {"proc": "chrome.exe", "title": "Vídeo legal - YouTube - Google Chrome", "rect": (0, 0, 1920, 1080)}}
T.janela_ativa = lambda: JAN["v"]
T.capturar = lambda regiao="tudo", lado_max=2000, qualidade=85: (b"jpg", (1920, 1080), MON)
T._clicar = lambda x, y: CLIQUES.append((x, y))
T._tamanho_tela = lambda: (1920, 1080)
def vis(jpeg, prompt, rapido=False, timeout_ms=0):
    PROMPTS.append(prompt)
    return VISOES.pop(0) if VISOES else "{}"
T._vision = vis
sleep_orig = time.sleep; time.sleep = lambda s: None

print("== ler a tela")
VISOES[:] = ["Olá mundo\nLinha 2"]
r = T.ler("tudo")
check("lê o texto e informa o app", "Olá mundo" in r and "chrome" in r, r)
check("prompt de transcrição pede TODO o texto", "ALL the readable text" in PROMPTS[-1])
VISOES[:] = ["O erro é 404."]
r = T.ler("janela", "qual é o erro?")
check("com pergunta: usa a pergunta e só o que está visível", "qual é o erro?" in PROMPTS[-1] and "ONLY what is visible" in PROMPTS[-1] and "404" in r)
JAN["v"] = {"proc": "chrome.exe", "title": "Nubank - Minha conta", "rect": (0, 0, 10, 10)}
VISOES[:] = ["saldo 1000"]
r = T.ler()
check("janela de banco: RECUSA sem forçar", "banco, senha ou pagamento" in r and "saldo" not in r, r)
r = T.ler(forcar=True)
check("com 'pode ler mesmo assim': lê", "saldo 1000" in r)
JAN["v"] = {"proc": "code.exe", "title": "main.py - Visual Studio Code", "rect": (0, 0, 10, 10)}
VISOES[:] = ["x" * 5000]
check("texto enorme é cortado com aviso", "texto cortado" in T.ler() and len(T.ler()) < 3700)
VISOES[:] = [""]
check("visão vazia: mensagem honesta", "não consegui tirar nada" in T.ler())
autonomy.halt("t"); check("com 'para tudo': não olha a tela", "autonomia parada" in T.ler()); autonomy.resume()
check("contexto: app e título", "code" in T.contexto() and "main.py" in T.contexto())
JAN["v"] = {"proc": "chrome.exe", "title": "Senha do banco", "rect": (0, 0, 1, 1)}
check("contexto não vaza título sensível", "sensível" in T.contexto() and "Senha" not in T.contexto())

print("== pular anúncio")
YT = {"proc": "chrome.exe", "title": "Vídeo - YouTube - Google Chrome", "rect": (0, 0, 1920, 1080)}
JAN["v"] = {"proc": "explorer.exe", "title": "Downloads", "rect": (0, 0, 1, 1)}
check("fora do YouTube: não faz nada", "não parece ser o YouTube" in T.pular_anuncio() and not CLIQUES)
JAN["v"] = YT
BOTAO = {"anuncio": True, "botao_pular": True, "box": [820, 880, 880, 980], "segundos": 0}
VISOES[:] = [json.dumps(BOTAO), json.dumps({"anuncio": False, "botao_pular": False, "box": None})]
CLIQUES.clear(); r = T.pular_anuncio()
check("acha o botão, clica no centro certo e confirma", r == "Pronto, pulei o anúncio." and CLIQUES == [(int(0.93 * 1920), int(0.85 * 1080))], (r, CLIQUES))
check("o prompt exclui 'skip intro' (não clica em coisa errada)", "NOT 'skip intro'" in PROMPTS[-1])
VISOES[:] = [json.dumps({"anuncio": False, "botao_pular": False})]; CLIQUES.clear()
check("sem anúncio: avisa e NÃO clica", "Não vi nenhum anúncio" in T.pular_anuncio() and not CLIQUES)
VISOES[:] = [json.dumps({"anuncio": True, "botao_pular": False, "box": None, "segundos": 4}),
             json.dumps({"anuncio": True, "botao_pular": False, "box": None, "segundos": 2}), json.dumps(BOTAO),
             json.dumps({"anuncio": False, "botao_pular": False})]
CLIQUES.clear(); r = T.pular_anuncio(espera=10)
check("anúncio ainda não pulável: espera o botão aparecer e então clica", "pulei" in r and len(CLIQUES) == 1, (r, CLIQUES))
real = time.monotonic; t0 = [real()]
T.time.monotonic = lambda: t0[0]
def avancar(s): t0[0] += s
time.sleep = avancar
VISOES[:] = [json.dumps({"anuncio": True, "botao_pular": False, "segundos": 15})] * 20; CLIQUES.clear()
r = T.pular_anuncio(espera=3)
check("anúncio sem botão (não pulável): explica e oferece o modo automático", "não dá para pular" in r and "15" in r and "automático" in r and not CLIQUES, r)
time.sleep = lambda s: None; T.time.monotonic = real
VISOES[:] = ["isto não é json", "{}"]; CLIQUES.clear()
check("resposta ilegível da IA: não clica", "Não vi nenhum anúncio" in T.pular_anuncio(espera=0) and not CLIQUES)
VISOES[:] = [json.dumps({"anuncio": True, "botao_pular": True, "box": [0, 0, 1000, 1000]})]; CLIQUES.clear()
T.pular_anuncio(espera=0)
check("caixa gigante (não é botão): NÃO clica", not CLIQUES)
check("coordenadas num 2º monitor (offset)", T.alvo_do_clique([500, 500, 600, 700], {"left": 1920, "top": 0, "width": 1280, "height": 720}, (1920, 1080)) == (1920 + int(0.6 * 1280), int(0.55 * 720)))
check("caixa inválida é rejeitada", T.alvo_do_clique([900, 100, 100, 200], MON, (1920, 1080)) is None and T.alvo_do_clique("x", MON) is None)

JAN["v"] = {"proc": "pythonw.exe", "title": "JARVIS", "rect": (0, 0, 500, 500)}
check("HUD do Jarvis na frente: não vira 'não é YouTube' e 'janela' não captura o próprio Jarvis",
      T.e_jarvis(JAN["v"]) and not T.e_jarvis({"proc": "python.exe", "title": "script.py"}))
VISOES[:] = [json.dumps({"anuncio": False, "botao_pular": False})]
check("com o HUD na frente ainda procura o anúncio", "Não vi nenhum anúncio" in T.pular_anuncio(espera=0))

print("== modo automático")
img_amarela = np.zeros((360, 640, 3), np.uint8); img_amarela[340:344, 20:600] = (255, 204, 0)
img_vermelha = np.zeros((360, 640, 3), np.uint8); img_vermelha[340:344, 20:600] = (255, 0, 0)
img_pouco = np.zeros((360, 640, 3), np.uint8); img_pouco[100:104, 20:60] = (255, 204, 0)
check("barra amarela (anúncio) detectada sem IA", T.barra_amarela(img_amarela))
check("barra VERMELHA (vídeo normal) não dispara", not T.barra_amarela(img_vermelha))
check("pedacinho amarelo qualquer não dispara", not T.barra_amarela(img_pouco))
T.parado_ha = lambda: 5.0
T._pista_local = lambda: True
JAN["v"] = {"proc": "explorer.exe", "title": "Downloads", "rect": (0, 0, 1, 1)}
check("auto: fora do YouTube nem olha", T.passo_auto() == "fora do youtube")
JAN["v"] = YT; T.parado_ha = lambda: 0.3
check("auto: você está mexendo no mouse = não interfere", T.passo_auto() == "você está usando o mouse")
T.parado_ha = lambda: 5.0; VISOES[:] = [json.dumps(BOTAO)]; CLIQUES.clear()
check("auto: pista local + botão = pula", T.passo_auto() == "pulou" and len(CLIQUES) == 1)
T._pista_local = lambda: False; T._estado["ultima_visao"] = time.monotonic()
n = len(PROMPTS)
check("auto: sem pista e olhou há pouco = NÃO gasta chamada de IA", T.passo_auto() == "sem pista" and len(PROMPTS) == n)
T._estado["ultima_visao"] = time.monotonic() - 30; VISOES[:] = [json.dumps({"anuncio": False, "botao_pular": False})]
check("auto: a cada ~20 s confere mesmo sem pista", T.passo_auto() == "sem anúncio")
T._estado["visoes"] = [time.time()] * T.MAX_VISOES_POR_HORA; T._estado["ultima_visao"] = 0
check("auto: limite de chamadas por hora", T.passo_auto() == "limite por hora"); T._estado["visoes"] = []
JAN["v"] = {"proc": "chrome.exe", "title": "Banco - YouTube", "rect": (0, 0, 1, 1)}
check("auto: janela sensível nunca é capturada", T.passo_auto() == "fora do youtube")
JAN["v"] = YT; autonomy.halt("t"); check("auto: respeita o 'para tudo'", T.passo_auto() == "parado"); autonomy.resume()
check("status do modo automático", "desligado" in T.auto_anuncio("status"))
T._loop_auto = lambda: None
T.auto_anuncio("ligar"); check("ligar grava na config (sobrevive ao reiniciar)", json.loads(T._CFG.read_text())["auto_anuncio"] is True)
T.auto_anuncio("desligar"); check("desligar grava", json.loads(T._CFG.read_text())["auto_anuncio"] is False)
check("contador de anúncios pulados persiste", json.loads(T._CFG.read_text())["puladas"] >= 1)

print("== plugin")
import importlib.util
sp = importlib.util.spec_from_file_location("pl_tela", Path(__file__).resolve().parent.parent / "plugins" / "tela.py"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
check("descrição manda NUNCA dizer que não consegue ver a tela", "never say you cannot" in m.PLUGIN["description"])
JAN["v"] = {"proc": "code.exe", "title": "x", "rect": (0, 0, 1, 1)}; VISOES[:] = ["ok texto"]
check("plugin ler funciona", "ok texto" in m.run({"action": "ler", "regiao": "janela"}))
check("plugin ação desconhecida", "desconhecida" in m.run({"action": "xyz"}))
print(f"\n{ok} ok, {fail} falhas"); sys.exit(1 if fail else 0)
