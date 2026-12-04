"""Regressão do JARVIS 3D LAB. Exige PyQt6 (usa a plataforma 'offscreen': não abre janela de verdade)."""
import os, sys, json, subprocess, importlib.util
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print("  ok  ", name)
    else: fail += 1; print("  FALHA", name, extra)
try:
    from PyQt6.QtWidgets import QApplication
except Exception as e:
    print(f"(PyQt6 não instalado: teste do Lab 3D pulado — {e})\n\n0 ok, 0 falhas"); sys.exit(0)
app = QApplication.instance() or QApplication([])
from core.lab3d import window as W, generators as gen
from core.lab3d.session import LabSession
from core.lab3d.selftest import make_hand_idx, ASPECT

print("== a janela existe e tem tudo o que usa")
check("LabWindow definida (já faltou: NameError ao abrir a simulação)", hasattr(W, "LabWindow") and callable(W.view_factory))
s0 = LabSession(view_factory=W.view_factory); s0.create("molecula", {"molecula": "agua"}, None)
check("o canvas tem 'display' (já faltou: derrubava o programa no paintEvent)", hasattr(s0.view.canvas, "display") and s0.view.canvas.display is False)
s0.close()

print("== todas as simulações prontas abrem e desenham")
params = {"molecula": {"molecula": "agua"}, "monumento": {"monumento": "eiffel"}, "predio": {"andares": 12}}
for tipo in gen.BUILTIN:
    try:
        s = LabSession(view_factory=W.view_factory)
        s.create(tipo, params.get(tipo, {}), None)
        v = s.view
        for _ in range(2):
            v.canvas.render_frame(True); app.processEvents()
        img = v.canvas.grab(); v._tick()
        n = len(s.scene.objs); s.close(); app.processEvents()
        check(f"{tipo}: {n} objetos desenhados sem erro", img.width() > 10 and n > 0)
    except Exception as e:
        check(f"{tipo}", False, f"{type(e).__name__}: {e}")

print("== mãos na janela de verdade (retículo, esqueleto, pinça, lixeira)")
s = LabSession(view_factory=W.view_factory); s.create("cidade", {}, None)
v, ctl = s.view, s.ctl
v.canvas.render_frame(True); app.processEvents()
ctl.gestures_on = True
alvo = [o for o in s.scene.pickable() if o.nome.startswith("Prédio")][3]
sx, sy = ctl.D.screen[alvo.id][:2]; tx, ty = ctl.trash.center
m = ctl.cfg["margin"]
cam = lambda px, py: (1 - ((px / ctl.W) * (1 - 2 * m) + m), (py / ctl.H) * (1 - 2 * m) + m)
def interp(keys, t):
    for (t0, x0, y0, r0), (t1, x1, y1, r1) in zip(keys, keys[1:]):
        if t0 <= t <= t1:
            f = (t - t0) / max(t1 - t0, 1e-9); return x0 + f * (x1 - x0), y0 + f * (y1 - y0), r0 + f * (r1 - r0)
    return keys[-1][1:]
KEYS = [(0, sx, sy, .95), (.5, sx, sy, .95), (.7, sx, sy, .12), (1.0, sx, sy, .12), (2.3, tx, ty - 8, .12),
        (3.0, tx, ty - 8, .12), (3.2, tx, ty - 8, .95), (4.0, tx, ty - 8, .95)]
t, vistos_esqueleto, erro = 0.0, 0, None
try:
    for k in range(int(4.4 * 30)):
        px, py, r = interp(KEYS, t)
        ctl.feed([make_hand_idx(*cam(px, py), 0.17, r)], t, ASPECT); ctl.update(1 / 30)
        v.canvas.render_frame(True)
        if k % 3 == 0:
            v.canvas.grab(); vistos_esqueleto += bool(ctl.skel)
        t += 1 / 30
except Exception as e:
    erro = f"{type(e).__name__}: {e}"
check("desenhou ~45 quadros com mãos, pinça e descarte sem erro", erro is None, erro)
check("o esqueleto da mão chegou a ser desenhado", vistos_esqueleto > 10, vistos_esqueleto)
check("pegar e soltar na lixeira exclui o objeto CERTO (cursor = ponta do indicador)", alvo.id not in s.scene.objs and any(f"excluido:{alvo.grupo}" in l for l in ctl.log), ctl.log[-3:])
s.close()

print("== a ferramenta lab3d (como o Jarvis chama)")
sp = importlib.util.spec_from_file_location("pl_lab3d", RAIZ / "plugins" / "lab3d.py"); pl = importlib.util.module_from_spec(sp); sp.loader.exec_module(pl)
pl._session = None
def run(**k):
    r = pl.run(k, None, None); app.processEvents(); return r
r = run(acao="criar", tipo="cidade")
check("criar cidade", "Cidade" in r and "Erro no laboratório" not in r, r)
for k in (dict(acao="selecionar", objeto="Prédio 3"), dict(acao="mover", direcao="direita", valor=2), dict(acao="ampliar", fator=1.5),
          dict(acao="rotacionar", graus=45), dict(acao="ocultar"), dict(acao="restaurar"), dict(acao="camera", modo="zoom", valor=20),
          dict(acao="listar"), dict(acao="status"), dict(acao="reiniciar")):
    r = run(**k); check(f"comando '{k['acao']}' responde sem erro", bool(r) and "Erro no laboratório" not in r and "Traceback" not in r, r[:120])
caixa = lambda i, **x: {"nome": f"Peça {i}", "forma": {"tipo": "caixa", "w": 1, "h": 1, "d": 1}, "pos": [i, 0, 0], **x}
CASOS = {
  "cena bem formada": {"nome": "Torre", "objetos": [caixa(i) for i in range(5)]},
  "itens que não são objetos (texto, null, número)": {"nome": "T", "objetos": [caixa(1), "isto não é objeto", None, 7, caixa(2)]},
  "'forma' escrita como texto": {"nome": "T", "objetos": [{"nome": "x", "forma": "esfera", "pos": [0, 0, 0]}, caixa(2)]},
  "'forma' com tipo estranho (número)": {"nome": "T", "objetos": [{"nome": "y", "forma": 5}, caixa(1)]},
  "lista solta, sem {'objetos': ...}": [caixa(i) for i in range(3)],
  "chave alternativa 'partes'": {"nome": "T", "partes": [caixa(1), caixa(2)]},
  "números como texto e valores absurdos": {"nome": "T", "objetos": [{"nome": "a", "forma": {"tipo": "esfera", "raio": "2.5"}, "pos": "0,0,0"},
                                                                       {"nome": "e", "forma": {"tipo": "caixa"}, "pos": [1e9, float("nan"), 0], "rot": [720, 0, 0]},
                                                                       {"nome": "d", "forma": {"tipo": "caixa", "w": -1, "h": 0, "d": 1}, "escala": [0, 0, 0]}, caixa(3)]},
}
for nome, cena in CASOS.items():
    r = run(acao="criar", descricao="teste", cena=json.dumps(cena))
    ve = pl._get().view
    if ve is not None:
        for _ in range(2): ve.canvas.render_frame(True); ve.canvas.grab()
    check(f"cena livre — {nome}", "aberta com" in r and "Erro no laboratório" not in r, r[:150])
r = run(acao="criar", descricao="teste", cena="isto não é json")
check("JSON inválido: mensagem clara (não derruba)", r.startswith("Não consegui") and "Erro no laboratório" not in r, r[:100])
r = run(acao="criar", descricao="teste", cena=json.dumps({"nome": "vazia", "objetos": []}))
check("cena vazia: mensagem clara", "Erro no laboratório" not in r and "objetos" in r, r[:100])
r = run(acao="criar", descricao="teste", cena=json.dumps({"nome": "N", "objetos": [caixa(1)], "nota": "Representação aproximada."}))
check("não repete 'Representação aproximada' duas vezes", r.lower().count("representação aproximada") == 1, r)
run(acao="encerrar")

print("== o autoteste interno do laboratório (57 verificações)")
res = subprocess.run([sys.executable, "-m", "core.lab3d.selftest"], cwd=RAIZ, capture_output=True, text=True, timeout=600,
                     env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
m = [l for l in (res.stdout + res.stderr).splitlines() if "verificações passaram" in l]
check("selftest do Lab 3D: todas as verificações passam", bool(m) and m[-1].split("/")[0].strip() == m[-1].split("/")[1].split()[0], m[-1:] or (res.stdout + res.stderr)[-300:])
print(f"\n{ok} ok, {fail} falhas"); sys.exit(1 if fail else 0)
