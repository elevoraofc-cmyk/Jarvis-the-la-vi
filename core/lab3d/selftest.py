"""Autoteste do JARVIS 3D LAB (sem janela, sem câmera): mãos sintéticas -> motor real.

    python -m core.lab3d.selftest            # roda tudo
    python -m core.lab3d.selftest --png out  # também salva imagens de verificação

Cobre: criação de cenas, seleção, arrasto por pinça, soltura, rotação, escala,
duas mãos, lixeira (abrir/excluir/cancelar/desfazer), desempenho.
"""
from __future__ import annotations

import math
import random
import sys
import time
from pathlib import Path

import numpy as np

from . import generators as gen
from . import render
from .gestures import GestureEngine
from .interaction import LabController
from .math3d import Camera
from .scene import Scene

ASPECT = 16 / 9
RESULTS: list[tuple[str, bool, str]] = []


def check(nome: str, ok: bool, detalhe: str = "") -> None:
    RESULTS.append((nome, bool(ok), detalhe))
    print(f"  [{'OK' if ok else 'FALHOU'}] {nome}" + (f" — {detalhe}" if detalhe else ""))


# ── mão sintética ───────────────────────────────────────────────────────────
def make_hand(cx: float, cy: float, hs: float = 0.17, ratio: float = 0.9, noise: float = 0.0, rng=None) -> np.ndarray:
    """cx,cy em coordenadas normalizadas de câmera (0..1) do ponto médio polegar–indicador."""
    rng = rng or random
    iso = lambda x, y: np.array([x / ASPECT, y])
    P = np.array([cx * ASPECT, cy])
    wrist = P + np.array([0, hs * 1.2])
    lm = np.tile(iso(*wrist), (21, 1))
    lm[9] = iso(wrist[0], wrist[1] - hs)
    lm[5] = iso(wrist[0] - hs / 1.15 / 2, wrist[1] - hs * 0.9)
    lm[17] = iso(wrist[0] + hs / 1.15 / 2, wrist[1] - hs * 0.9)
    lm[4] = iso(P[0] - ratio * hs / 2, P[1])
    lm[8] = iso(P[0] + ratio * hs / 2, P[1])
    if noise:
        lm = lm + np.array([[rng.gauss(0, noise), rng.gauss(0, noise)] for _ in range(21)])
    return lm



def make_hand_idx(cx: float, cy: float, hs: float = 0.17, ratio: float = 0.9, noise: float = 0.0, rng=None) -> np.ndarray:
    """Mão com a PONTA DO INDICADOR exatamente em (cx, cy): o cursor do laboratório segue o indicador (gestures.py)."""
    h = make_hand(cx, cy, hs, ratio, noise, rng)
    h[:, :2] += np.array([cx, cy]) - h[8, :2]
    return h


class Sim:
    def __init__(self, scene: Scene, W=1000, H=650, cfg=None, quality=2):
        h = scene.camera_hint or {"target": [0, 0, 0], "dist": 20, "yaw": 30, "pitch": 30}
        self.scene = scene
        self.cam = Camera(h["target"], h["dist"], h["yaw"], h["pitch"])
        self.ctl = LabController(scene, self.cam, cfg)
        self.ctl.set_size(W, H)
        self.ctl.gestures_on = True
        self.ctl.cfg["som"] = False
        self.W, self.H, self.q = W, H, quality
        self.t = 0.0
        self.step()

    def step(self, dt=1 / 60):
        self.ctl.update(dt)
        D = render.build(self.scene, self.cam, self.W, self.H, self.q, self.ctl.warn_ids, self.ctl.hover_id)
        self.ctl.set_display(D)
        self.t += dt
        return D

    def px_to_cam(self, px, py):
        m = self.ctl.cfg["margin"]
        u, v = px / self.W, py / self.H
        return 1 - (u * (1 - 2 * m) + m), v * (1 - 2 * m) + m

    def run(self, seconds, hands_fn, hz=30):
        end = self.t + seconds
        last = -1e9
        while self.t < end:
            if self.t - last >= 1 / hz - 1e-6:
                hs = hands_fn(self.t)
                self.ctl.feed(hs, self.t, ASPECT)
                last = self.t
            self.step()

    def screen_of(self, nome):
        o = self.scene.find(nome)[0]
        return np.array(self.ctl.D.screen[o.id][:2])


def freeze(scene: Scene) -> Scene:
    """Remove animações de posição para testar a pinça num alvo parado."""
    for o in scene.objs.values():
        if o.anim and o.anim.get("tipo") in ("orbita", "caminho", "oscila", "manivela"):
            o.anim = None
    scene.commit_initial()
    return scene


def interp(keys, t):
    """keys: [(t, x, y, ratio)] -> (x, y, ratio) por interpolação linear."""
    if t <= keys[0][0]:
        return keys[0][1:]
    for a, b in zip(keys[:-1], keys[1:]):
        if t <= b[0]:
            f = (t - a[0]) / max(1e-9, b[0] - a[0])
            return tuple(a[i] + (b[i] - a[i]) * f for i in (1, 2, 3))
    return keys[-1][1:]


def pinch_script(sim: Sim, start_px, moves, t_open=0.8, t_close=1.0, hold=0.5, release_at=None, hs=0.17, noise=0.0,
                 drop=(), spike=(), scale_hs=None):
    """Mão que chega aberta, fecha a pinça em start_px, arrasta por 'moves' [(dt, dx, dy)] e abre."""
    rng = random.Random(4)
    t0 = sim.t
    keys = [(0.0, *start_px, 0.95), (t_open, *start_px, 0.95), (t_close, *start_px, 0.12), (t_close + hold, *start_px, 0.12)]
    tt = t_close + hold
    x, y = start_px
    for dt, dx, dy in moves:
        tt += dt
        x, y = x + dx, y + dy
        keys.append((tt, x, y, 0.12))
    tt += 0.4
    keys.append((tt, x, y, 0.12))
    if release_at is None:
        release_at = tt
    keys.append((release_at + 0.15, x, y, 0.95))
    total = release_at + 0.6

    def fn(t):
        lt = t - t0
        if any(a <= lt <= b for a, b in drop):
            return []
        px, py, r = interp(keys, lt)
        if any(abs(lt - s) < 0.017 for s in spike):
            r = 0.68
        cx, cy = sim.px_to_cam(px, py)
        h = hs if scale_hs is None else scale_hs(lt)
        return [make_hand(cx, cy, h, r, noise, rng)]
    return fn, total, (x, y)


# ── testes ──────────────────────────────────────────────────────────────────
def t_criacao():
    print("1) Criação de simulações")
    casos = [("sistema_solar", {}), ("cidade", {}), ("floresta", {}), ("molecula", {"molecula": "agua"}),
             ("molecula", {"molecula": "co2"}), ("molecula", {"molecula": "benzeno"}), ("dna", {}), ("motor", {}),
             ("predio", {"andares": 30, "forma": "escalonado"}), ("hospital", {}), ("aeroporto", {}),
             ("usina_hidreletrica", {}), ("monumento", {"monumento": "piramide"}), ("monumento", {"monumento": "eiffel"}),
             ("monumento", {"monumento": "cristo"}), ("monumento", {"monumento": "coliseu"}),
             ("esqueleto", {}), ("armadura", {})]
    falhas = []
    for tipo, par in casos:
        try:
            sc = gen.create(tipo, par, None)
            D = render.build(sc, Camera(sc.camera_hint["target"], sc.camera_hint["dist"]), 800, 500)
            if not sc.objs or len(D.poly) + len(D.lines) + len(D.points) == 0:
                falhas.append(f"{tipo}: nada desenhado")
        except Exception as e:
            falhas.append(f"{tipo}: {e}")
    check(f"{len(casos)} cenas prontas criam e desenham", not falhas, "; ".join(falhas))
    skeleton = gen.create("esqueleto", {}, None)
    armor = gen.create("armadura", {}, None)
    check("esqueleto tem anatomia articulada e enquadramento vertical", len(skeleton.objs) >= 100 and skeleton.camera_hint["dist"] <= 11 and any("Costela" in o.nome for o in skeleton.objs.values()))
    check("armadura tem capacete oval, faceplate e corpo completo", len(armor.objs) >= 45 and armor.camera_hint["dist"] <= 12 and any("carapaça oval" in o.nome for o in armor.objs.values()) and any("Faceplate" in o.nome for o in armor.objs.values()))
    spec = {"nome": "Casa", "aproximada": True, "objetos": [
        {"nome": "Parede", "forma": {"tipo": "caixa", "w": 4, "h": 2, "d": .2}, "pos": [0, 1, 0], "cor": "azul"},
        {"nome": "Telhado", "forma": {"tipo": "piramide", "w": 4.4, "d": 3, "h": 1.5}, "pos": [0, 2, 0], "cor": "vermelho", "grupo": "Casa"},
        {"nome": "Sol", "forma": {"tipo": "esfera", "raio": .5}, "pos": [4, 5, 0], "cor": "amarelo", "anim": {"tipo": "gira"}},
        {"nome": "ruim", "forma": {"tipo": "dodecaedro"}}]}
    sc = gen.create(None, None, spec)
    check("cena livre (JSON) aceita objetos válidos e ignora o inválido", len(sc.objs) == 3 and "ignorado" in sc.nota, sc.nota[:70])
    try:
        gen.create(None, None, {"objetos": []})
        check("cena vazia é recusada com mensagem útil", False)
    except ValueError as e:
        check("cena vazia é recusada com mensagem útil", "objetos" in str(e))
    obj = Path("/tmp/_cubo.obj")
    obj.write_text("v -1 -1 -1\nv 1 -1 -1\nv 1 1 -1\nv -1 1 -1\nv -1 -1 1\nv 1 -1 1\nv 1 1 1\nv -1 1 1\n"
                   "f 1 2 3 4\nf 5 8 7 6\nf 1 5 6 2\nf 2 6 7 3\nf 3 7 8 4\nf 5 1 4 8\n")
    sc = gen.create(None, None, {"objetos": [{"nome": "Modelo", "forma": {"tipo": "obj", "caminho": str(obj)}}]})
    check("modelo 3D externo (.obj) é importado", len(render.build(sc, Camera(dist=8), 400, 300).poly) > 0)

    # Identidade visual universal: nenhuma cena pode manter cores ou materiais próprios.
    mono = gen.create("cidade", {"tamanho": 3}, None)
    white = all(o.material["cor"] == (244, 248, 255) and o.material["estilo"] == "wire"
                for o in mono.objs.values())
    check("todas as peças são forçadas para wireframe branco", white)

    # Formas avançadas para modelagem orgânica, carenagens e peças curvas.
    advanced = {"nome": "Formas avançadas", "objetos": [
        {"nome": "Cápsula", "forma": {"tipo": "capsula", "raio": 0.5, "altura": 2.0, "seg": 32}},
        {"nome": "Superelipsoide", "forma": {"tipo": "superelipsoide", "raio": 1.0, "expoente": 0.65, "seg": 32}},
        {"nome": "Carenagem", "forma": {"tipo": "lathe", "perfil": [[0.0,-1.0],[0.5,-0.8],[0.8,-0.3],[0.7,0.4],[0.2,1.0],[0.0,1.1]], "seg": 40}}]}
    adv = gen.create(None, None, advanced)
    check("novas malhas curvas e orgânicas são geradas", len(adv.objs) == 3 and all(len(__import__('core.lab3d.primitives', fromlist=['build']).build(o.forma)[1]) > 100 for o in adv.objs.values()))
    advanced2 = {"nome": "Volumes orgânicos", "objetos": [
        {"nome": "Osso afilado", "forma": {"tipo": "loft", "seg": 24, "secoes": [
            {"centro": [0, 0, 0], "rx": .22, "rz": .18}, {"centro": [0, .6, 0], "rx": .12, "rz": .11},
            {"centro": [.04, 1.2, 0], "rx": .24, "rz": .19}]}},
        {"nome": "Costela curva", "forma": {"tipo": "sweep", "seg": 14, "raio": .08,
            "caminho": [[0, 0, 0], [.25, .3, 0], [.5, .55, .08], [.45, .8, .16]]}}]}
    adv2 = gen.create(None, None, advanced2)
    check("loft e sweep criam volumes contínuos para ossos e formas curvas",
          len(adv2.objs) == 2 and all(len(__import__('core.lab3d.primitives', fromlist=['build']).build(o.forma)[1]) >= 40 for o in adv2.objs.values()))


def t_selecao_arrasto_soltura(png=None):
    print("2-4) Seleção, arrasto por pinça e soltura (Marte)")
    sc = gen.create("sistema_solar", {}, None)
    sim = Sim(sc)
    for _ in range(30):
        sim.step()
    marte = sc.find("Marte")[0]
    terra = sc.find("Terra")[0]
    # a mão acompanha Marte (que está em órbita) até fechar a pinça
    t0 = sim.t
    state = {"grab": None}
    keys_after = []

    def fn(t):
        lt = t - t0
        cur = sim.screen_of("Marte")
        if lt < 1.0:
            px, py = cur
            r = 0.95
            state["last"] = (px, py)
        elif lt < 1.3:
            px, py = state["last"]
            r = 0.12
            state["grab"] = state["grab"] or (px, py)
        elif lt < 2.3:
            gx, gy = state["grab"]
            f = (lt - 1.3) / 1.0
            px, py = gx + 180 * f, gy + 40 * f
            r = 0.12
        elif lt < 2.9:
            px, py = state["grab"][0] + 180, state["grab"][1] + 40
            r = 0.12 if lt < 2.5 else 0.95
        else:
            px, py = state["grab"][0] + 180, state["grab"][1] + 40
            r = 0.95
        cx, cy = sim.px_to_cam(px, py)
        return [make_hand(cx, cy, 0.17, r)]
    terra_p0 = terra.pos.copy()
    sim.run(1.45, fn)
    sel = sorted({o.grupo for o in sc.selected()})
    check("pinça sobre Marte seleciona SÓ Marte (não o sistema solar)", sel == ["Marte"], f"selecionado={sel}")
    check("seleção é visualmente identificável (colchetes na tela)", len(sim.ctl.D.brackets) == 1)
    pos0 = sim.screen_of("Marte")
    g0 = np.array(state["grab"])
    sim.run(1.0, fn)
    pos1 = sim.screen_of("Marte")
    d = pos1 - pos0
    check("Marte acompanha a mão para a direita", d[0] > 130 and abs(d[0] - 180) < 40, f"deslocou {d.round(0)} px (mão: +180,+40)")
    err = float(np.linalg.norm((pos1 - g0) - np.array([180, 40])))
    check("objeto fica sob a mão (sem 'grudar' no dedo nem pular)", err < 35, f"erro={err:.0f}px")
    sim.run(0.9, fn)
    check("soltura: ao abrir os dedos o arrasto termina", sim.ctl.drag is None)
    p_a = sim.screen_of("Marte")
    sim.run(0.5, lambda t: [make_hand(*sim.px_to_cam(300, 300), 0.17, 0.95)])
    p_b = sim.screen_of("Marte")
    check("Marte permanece na nova posição depois de solto", float(np.linalg.norm(p_a - p_b)) < 1.5,
          f"deriva={float(np.linalg.norm(p_a - p_b)):.2f}px")
    check("planetas não tocados continuam na órbita (Terra segue animada)", not terra.user_moved and
          float(np.linalg.norm(terra.pos - terra_p0)) > 0.1)
    if png:
        from . import preview
        preview.draw_display(sim.ctl.D, title="Marte movido por pinça").save(png / "02_marte.png")


def t_robustez():
    print("3b) Robustez: tremor, perda de rastreamento e picos")
    sc = freeze(gen.create("sistema_solar", {}, None))
    sim = Sim(sc)
    for _ in range(10):
        sim.step()
    terra = sc.find("Terra")[0]
    start = tuple(sim.screen_of("Terra"))
    fn, total, end = pinch_script(sim, start, [(1.0, 160, -60)], hold=0.8, noise=0.004,
                                  drop=((1.55, 1.70),), spike=(1.8, 2.0, 2.31))
    # pinça confirmada em t≈1.0; 'drop' = 150 ms sem detecção; 'spike' = quadros isolados com a pinça aberta
    estado = {"soltou_cedo": False}
    orig = sim.ctl._end_drag

    def espia(t, reason="open"):
        if t - sim.ctl.drag["t0"] < 2.4:
            estado["soltou_cedo"] = True
        orig(t, reason)
    sim.ctl._end_drag = espia
    sim.run(2.4, fn)
    check("sem soltura acidental (tremor + 150 ms sem rastreio + picos isolados)", not estado["soltou_cedo"] and sim.ctl.drag is not None)
    # parado com ruído: mede o tremor do objeto
    rng = random.Random(9)
    for _ in range(60):                        # deixa o objeto chegar e assentar antes de medir
        sim.ctl.feed([make_hand(*sim.px_to_cam(*end), 0.17, 0.12, 0.004, rng)], sim.t, ASPECT)
        sim.step()
        sim.step()
    pts = []
    for _ in range(90):
        sim.ctl.feed([make_hand(*sim.px_to_cam(*end), 0.17, 0.12, 0.004, rng)], sim.t, ASPECT)
        sim.step()
        sim.step()
        pts.append(sim.screen_of("Terra"))
    P = np.array(pts)
    jitter = float(np.std(np.diff(P, axis=0), axis=0).max())
    check("objeto parado não treme com a mão ruidosa (ruído de 0,4% da imagem)", jitter < 1.0, f"tremor={jitter:.2f}px (σ do passo)")
    sim.run(0.25, lambda t: [])
    ainda = sim.ctl.drag is not None
    sim.run(0.5, lambda t: [])
    check("perda curta mantém a pinça; perda longa (>0,4 s) solta com segurança", ainda and sim.ctl.drag is None)


def t_rotacao_escala(png=None):
    print("5-6) Rotação e escala")
    sc = freeze(gen.create("sistema_solar", {}, None))
    sim = Sim(sc)
    sim.ctl.mode = "rot"
    for _ in range(5):
        sim.step()
    terra = sc.find("Terra")[0]
    rot0 = float(terra.rot[1])
    fn, total, _ = pinch_script(sim, tuple(sim.screen_of("Terra")), [(0.8, 200, 0)], hold=0.2)
    sim.run(total - 0.7, fn)
    delta = (float(terra.rot[1]) - rot0 + 180) % 360 - 180
    check("MODO ROTAÇÃO: arrastar 200 px gira o objeto", 40 < abs(delta) < 80, f"girou {delta:.0f}° (esperado ≈60°)")
    sim.run(1.0, lambda t: [])
    sim = Sim(freeze(gen.create("sistema_solar", {}, None)))
    sim.ctl.mode = "esc"
    jup = sim.scene.find("Júpiter")[0]
    e0 = float(jup.escala[0])
    fn, total, _ = pinch_script(sim, tuple(sim.screen_of("Júpiter")), [(0.8, 0, -100)], hold=0.2)
    sim.run(total - 0.7, fn)
    check("MODO ESCALA (1 mão): subir a mão amplia", float(jup.escala[0]) > e0 * 1.25, f"{e0:.2f} -> {float(jup.escala[0]):.2f}")

    # duas mãos
    sim = Sim(freeze(gen.create("sistema_solar", {}, None)))
    sim.ctl.mode = "3d"
    jup = sim.scene.find("Júpiter")[0]
    sim.scene.select(sim.scene.unit_of(jup.id))
    e0 = float(jup.escala[0])
    c = sim.screen_of("Júpiter")
    d_of = lambda lt: 140 + 160 * min(1, max(0, (lt - 0.8) / 1.0)) - 200 * min(1, max(0, (lt - 2.4) / 1.0))
    t0 = sim.t

    def two(t):
        lt = t - t0
        d = d_of(lt)
        r = 0.95 if lt < 0.4 else 0.12
        a = sim.px_to_cam(c[0] - d / 2, c[1])
        b = sim.px_to_cam(c[0] + d / 2, c[1])
        return [make_hand(*a, 0.17, r), make_hand(*b, 0.17, r)]
    sim.run(2.3, two)
    big = float(jup.escala[0])
    check("DUAS MÃOS afastando amplia o objeto", big > e0 * 1.6, f"{e0:.2f} -> {big:.2f} (afastou 140->300 px)")
    sim.run(1.3, two)
    small = float(jup.escala[0])
    check("DUAS MÃOS aproximando reduz o objeto", small < big * 0.6, f"{big:.2f} -> {small:.2f}")
    sim.run(0.6, lambda t: [])
    check("sair do gesto de duas mãos não gera arrasto acidental", sim.ctl.drag is None and sim.ctl.two is None)

    # twist (rotação com as duas mãos)
    sim = Sim(freeze(gen.create("sistema_solar", {}, None)))
    jup = sim.scene.find("Júpiter")[0]
    sim.scene.select(sim.scene.unit_of(jup.id))
    c = sim.screen_of("Júpiter")
    t0 = sim.t
    r0 = float(jup.rot[1])

    def twist(t):
        lt = t - t0
        ang = math.radians(60 * min(1, max(0, (lt - 0.7) / 0.8)))
        r = 0.95 if lt < 0.4 else 0.12
        a = sim.px_to_cam(c[0] - 80 * math.cos(ang), c[1] - 80 * math.sin(ang))
        b = sim.px_to_cam(c[0] + 80 * math.cos(ang), c[1] + 80 * math.sin(ang))
        return [make_hand(*a, 0.17, r), make_hand(*b, 0.17, r)]
    sim.run(2.2, twist)
    rot = (float(jup.rot[1]) - r0 + 180) % 360 - 180
    check("DUAS MÃOS girando rotacionam o objeto", 30 < abs(rot) < 80, f"girou {rot:.0f}° (mãos giraram 60°)")

    # transição 1 mão -> 2 mãos sem pulo
    sim = Sim(freeze(gen.create("sistema_solar", {}, None)))
    ven = sim.scene.find("Vênus")[0]
    p0 = sim.screen_of("Vênus")
    t0 = sim.t
    pos_before = {}

    def trans(t):
        lt = t - t0
        a = sim.px_to_cam(*(p0 if lt < 1.4 else p0))
        hs = [make_hand(*a, 0.17, 0.95 if lt < 0.5 else 0.12)]
        if lt > 1.4:
            if "p" not in pos_before:
                pos_before["p"] = ven.pos.copy()
            hs.append(make_hand(*sim.px_to_cam(p0[0] + 200, p0[1] + 60), 0.17, 0.12))
        return hs
    sim.run(1.7, trans)
    jump = float(np.linalg.norm(ven.pos - pos_before.get("p", ven.pos)))
    check("segunda mão durante o arrasto entra em modo duas mãos sem pular o objeto",
          sim.ctl.two is not None and jump < 0.6, f"salto={jump:.2f} un")


def t_lixeira(png=None):
    print("7, 10-13) Lixeira")
    from . import preview
    sc = gen.create("cidade", {}, None)
    sim = Sim(sc)
    pred = [o for o in sc.pickable() if o.nome.startswith("Prédio")][3]
    sim.ctl.mode = "3d"
    sx, sy = sim.ctl.D.screen[pred.id][:2]
    pos0, props0, n0 = pred.pos.copy(), dict(pred.props), len(sc.objs)
    tz = sim.ctl.trash
    tx, ty = tz.center
    nome = pred.grupo

    # A) arrasta até perto da lixeira e SAI antes de soltar -> lixeira fecha, nada é excluído, continua selecionado
    t0 = sim.t
    seen = {"lid": 0.0, "mid": None}

    def A(t):
        lt = t - t0
        keys = [(0, sx, sy, .95), (.6, sx, sy, .95), (.8, sx, sy, .12), (1.2, sx, sy, .12), (2.4, tx, ty - 10, .12),
                (3.0, tx, ty - 10, .12), (4.2, sx, sy, .12), (4.8, sx, sy, .12), (5.1, sx, sy, .95)]
        px, py, r = interp(keys, lt)
        seen["lid"] = max(seen["lid"], sim.ctl.trash.lid)
        if abs(lt - 2.7) < 0.03:
            seen["mid"] = (sim.ctl.trash.lid, tuple(sim.ctl.warn_ids))
        return [make_hand_idx(*sim.px_to_cam(px, py), 0.17, r)]
    sim.run(5.5, A)
    lid_close = sim.ctl.trash.lid
    check("ESTADO DE APROXIMAÇÃO: a tampa abre perto da lixeira", seen["lid"] > 0.7, f"abertura máx={seen['lid']:.2f}")
    check("objeto ganha destaque de 'será excluído' sobre a lixeira", bool(seen["mid"] and seen["mid"][1]))
    check("retirar o objeto da lixeira antes de soltar: fecha e NÃO exclui", lid_close < 0.1 and pred.id in sc.objs,
          f"tampa={lid_close:.2f}")

    # B) passada rápida (soltar sem permanência) não exclui
    sim = Sim(gen.create("cidade", {}, None))
    pred = [o for o in sim.scene.pickable() if o.nome.startswith("Prédio")][3]
    sx, sy = sim.ctl.D.screen[pred.id][:2]
    tx, ty = sim.ctl.trash.center
    t0 = sim.t

    def B(t):
        lt = t - t0
        keys = [(0, sx, sy, .95), (.5, sx, sy, .95), (.7, sx, sy, .12), (1.0, sx, sy, .12), (1.12, tx, ty, .12),
                (1.17, tx, ty, .95), (1.6, tx, ty, .95)]
        px, py, r = interp(keys, lt)
        return [make_hand_idx(*sim.px_to_cam(px, py), 0.17, r)]
    sim.run(1.7, B)
    check("PREVENÇÃO: soltar de raspão sobre a lixeira não exclui", pred.id in sim.scene.objs)

    # C) soltar dentro da lixeira com permanência -> exclui
    sim = Sim(gen.create("cidade", {}, None))
    sc = sim.scene
    pred = [o for o in sc.pickable() if o.nome.startswith("Prédio")][3]
    sx, sy = sim.ctl.D.screen[pred.id][:2]
    tx, ty = sim.ctl.trash.center
    nome = pred.grupo
    pos0, props0, n0 = pred.pos.copy(), dict(pred.props), len(sc.objs)
    t0 = sim.t
    snap = {}

    def C(t):
        lt = t - t0
        keys = [(0, sx, sy, .95), (.5, sx, sy, .95), (.7, sx, sy, .12), (1.0, sx, sy, .12), (2.3, tx, ty - 8, .12),
                (3.0, tx, ty - 8, .12), (3.2, tx, ty - 8, .95), (4.0, tx, ty - 8, .95)]
        px, py, r = interp(keys, lt)
        if abs(lt - 2.9) < 0.02 and "lid" not in snap:
            snap["lid"] = sim.ctl.trash.lid
        return [make_hand_idx(*sim.px_to_cam(px, py), 0.17, r)]
    sim.run(4.2, C)
    check("soltar dentro da lixeira: objeto removido da cena", pred.id not in sc.objs and len(sc.objs) == n0 - 1,
          f"objetos {n0}->{len(sc.objs)}")
    check("animação de descarte registrada", any("excluido" in l for l in sim.ctl.log))
    sim.run(0.8, lambda t: [])
    check("lixeira fecha depois de excluir", sim.ctl.trash.lid < 0.1 and snap.get("lid", 0) > 0.8,
          f"tampa antes={snap.get('lid', 0):.2f} depois={sim.ctl.trash.lid:.2f}")
    if png:
        tr = {"rect": sim.ctl.trash.rect, "lid": 0.9}
        sim2 = Sim(gen.create("cidade", {}, None))
        preview.draw_display(sim2.ctl.D, trash=tr, title="Lixeira aberta").save(png / "07_lixeira.png")
    # D) desfazer
    ok = sim.ctl.cmd_undo()
    back = sc.objs.get(pred.id)
    check("DESFAZER recupera o objeto com posição e propriedades anteriores",
          back is not None and np.allclose(back.pos, pos0, atol=1e-6) and back.props == props0 and len(sc.objs) == n0, ok)
    check("desfazer de novo avisa que não há mais nada", "Não há" in sim.ctl.cmd_undo())
    # E) exclusão por voz + desfazer
    sc.select(sc.unit_of(pred.id))
    msg = sim.ctl.cmd_delete_selected()
    check("remoção por voz do objeto selecionado", pred.id not in sc.objs, msg)
    sim.ctl.cmd_undo()
    check("desfazer a exclusão por voz", pred.id in sc.objs)
    # F) objeto em grupo (árvore) vai junto
    sc2 = gen.create("floresta", {}, None)
    s2 = Sim(sc2)
    arv = [o for o in sc2.objs.values() if o.nome.endswith("(copa)")][0]
    unit = sc2.unit_of(arv.id)
    sc2.select(unit)
    n = len(sc2.objs)
    s2.ctl.cmd_delete_selected()
    check("árvore (tronco+copa) é excluída como uma unidade e restaurada junto",
          len(unit) >= 2 and len(sc2.objs) == n - len(unit) and (s2.ctl.cmd_undo() or True) and len(sc2.objs) == n)


def t_selecao_modos():
    print("3) Seleção de componentes")
    sc = gen.create("motor", {}, None)
    sim = Sim(sc)
    sim.ctl.cmd_select("Pistão 2")
    a = sorted({o.nome for o in sc.selected()})
    sim.ctl.cmd_select_mode("montagem")
    sim.ctl.cmd_select("Pistão 2")
    b = len(sc.selected())
    sim.ctl.cmd_select_mode("componente")
    sim.ctl.cmd_select("Biela 3")
    c = sorted({o.nome for o in sc.selected()})
    check("seleção por unidade/componente/montagem", a == ["Pistão 2"] and b > 20 and c == ["Biela 3"], f"{a} / {b} / {c}")
    p1 = [o for o in sc.objs.values() if o.nome == "Pistão 1"][0]
    y0 = p1.pos[1]
    sc.tick(0.4)
    check("animações (pistão–biela–manivela) em movimento", abs(p1.pos[1] - y0) > 0.05)
    # ocultar / restaurar
    sc.select([p1.id])
    sim.ctl.cmd_hide()
    h = not p1.visivel
    sim.ctl.cmd_show_all()
    check("ocultar e restaurar objetos", h and p1.visivel)


def t_voz_comandos():
    print("11) Comandos (voz)")
    sc = gen.create("sistema_solar", {}, None)
    sim = Sim(sc)
    c = sim.ctl
    c.cmd_select("terra")
    e0 = float(sc.find("Terra")[0].escala[0])
    c.cmd_scale(1.5)
    check("'aumente o tamanho'", abs(float(sc.find("Terra")[0].escala[0]) - e0 * 1.5) < 1e-6)
    r0 = float(sc.find("Terra")[0].rot[1])
    c.cmd_rotate(90)
    check("'rotacione 90 graus'", abs(((float(sc.find("Terra")[0].rot[1]) - r0) % 360) - 90) < 1e-6)
    p0 = sc.find("Terra")[0].pos.copy()
    c.cmd_move("direita", 3)
    check("mover por voz", float(np.linalg.norm(sc.find("Terra")[0].pos - p0)) > 2.9)
    c.cmd_reset()
    check("'reinicie a simulação' restaura tudo", sc.find("Terra")[0].escala[0] == 1.0 and not sc.find("Terra")[0].user_moved)
    check("modos 2D/3D/rotação/escala", all(c.cmd_mode(m).startswith("Modo") for m in ("2d", "3d", "rotação", "escala")))
    check("inexistente é informado", "Não encontrei" in c.cmd_select("zzz"))


def t_desempenho():
    print("16) Desempenho")
    for tipo, par in (("floresta", {}), ("cidade", {"tamanho": 9}), ("dna", {}), ("sistema_solar", {})):
        sc = gen.create(tipo, par, None)
        h = sc.camera_hint
        cam = Camera(h["target"], h["dist"], h["yaw"], h["pitch"])
        ts = []
        for i in range(60):
            sc.tick(1 / 60)
            t = time.perf_counter()
            D = render.build(sc, cam, 1280, 720, 2)
            ts.append((time.perf_counter() - t) * 1000)
        p95 = float(np.percentile(ts, 95))
        check(f"{sc.nome}: montagem do quadro < 16 ms (60 FPS)", p95 < 16.0, f"p95={p95:.1f} ms, {len(D.poly)} faces")
    eng = GestureEngine()
    hs = [make_hand(0.4, 0.5, 0.17, 0.9), make_hand(0.6, 0.5, 0.17, 0.9)]
    t = time.perf_counter()
    for i in range(500):
        eng.update(hs, i / 30, ASPECT)
    per = (time.perf_counter() - t) / 500 * 1000
    check("motor de gestos (2 mãos) < 0,5 ms por quadro", per < 0.5, f"{per:.3f} ms")


def t_ativacao_voz():
    print("8-9) Ativação e desativação do controle gestual (plugin)")
    import importlib.util
    from .session import LabSession
    from .tracker import HandTracker
    spec = importlib.util.spec_from_file_location("lab3d_plugin", Path(__file__).resolve().parents[2] / "plugins" / "lab3d.py")
    L = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(L)
    estado = {"boost": [], "n": 0, "det": 0}

    class Det:
        def detect(self, f):
            estado["det"] += 1
            return [make_hand(0.5, 0.5, 0.17, 0.9)]

        def close(self):
            pass

    def src():
        estado["n"] += 1
        time.sleep(0.005)
        return estado["n"], np.zeros((360, 640, 3), np.uint8)
    L._session = LabSession(tracker_factory=lambda: HandTracker(Det, src, lambda on: estado["boost"].append(on), lambda: True))
    r = L.run
    check("gestos NÃO estão ativos ao abrir a simulação (desativado por padrão)",
          "criada" not in r({"acao": "criar", "tipo": "sistema_solar"}) and not L._session.ctl.gestures_on and L._session.tracker is None
          and estado["det"] == 0)
    time.sleep(0.2)
    check("sem gestos: nenhum quadro processado e câmera não acelerada", estado["det"] == 0 and estado["boost"] == [])
    msg = r({"acao": "gestos_ativar"})
    time.sleep(0.25)
    for _ in range(10):
        L._session.tick(1 / 60)
    check("'ative o controle por gestos' liga rastreamento e câmera rápida", L._session.ctl.gestures_on and estado["boost"] == [True]
          and estado["det"] > 3 and len(L._session.ctl.engine.tracks) == 1, msg[:50])
    r({"acao": "gestos_desativar"})
    d0 = estado["det"]
    time.sleep(0.2)
    check("'desative o controle por gestos' para o processamento por completo",
          not L._session.ctl.gestures_on and estado["det"] == d0 and estado["boost"] == [True, False]
          and L._session.tracker is None and not L._session.ctl.engine.tracks)
    check("comando sem simulação aberta é tratado", "Não há simulação" in (lambda: (L._session.close(), r({"acao": "mover", "direcao": "direita"}))[1])())


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    png = None
    if "--png" in argv:
        png = Path(argv[argv.index("--png") + 1])
        png.mkdir(parents=True, exist_ok=True)
    t_criacao()
    t_selecao_arrasto_soltura(png)
    t_robustez()
    t_rotacao_escala(png)
    t_selecao_modos()
    t_lixeira(png)
    t_voz_comandos()
    t_ativacao_voz()
    t_desempenho()
    ok = sum(1 for r in RESULTS if r[1])
    print(f"\n{ok}/{len(RESULTS)} verificações passaram")
    for n, o, d in RESULTS:
        if not o:
            print("  FALHOU:", n, d)
    return 0 if ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
