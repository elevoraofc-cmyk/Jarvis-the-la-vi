"""Renderizador por software (numpy) -> lista de desenho independente de interface.

A janela Qt desenha a Display; os testes desenham a mesma Display com PIL.
Estilo holográfico: faces translúcidas com contorno brilhante, sombra de contato,
partículas e colchetes de seleção.
"""
from __future__ import annotations

import math

import numpy as np

from .math3d import Camera
from .scene import parse_color

LIGHT = np.array([-0.35, 0.85, 0.40])
LIGHT /= np.linalg.norm(LIGHT)
SEL_COLOR = (255, 255, 255)
WARN_COLOR = (255, 255, 255)
HOVER_COLOR = (220, 230, 240)

_TEX = {None: 0, "xadrez": 1, "listras": 2, "gradiente": 3, "ruido": 4}


class Display:
    def __init__(self):
        self.poly = np.zeros((0, 4, 2), np.float32)
        self.fill = np.zeros((0, 4), np.uint8)
        self.edge = np.zeros((0, 4), np.uint8)
        self.ew = np.zeros(0, np.float32)
        self.shadows: list = []
        self.grid: list = []
        self.lines: list = []
        self.points: list = []
        self.labels: list = []
        self.brackets: list = []
        self.screen: dict = {}
        self.geom: dict = {}
        self.W = self.H = 0


def seg_mult_for(quality: float) -> float:
    return {0: 0.45, 1: 0.7, 2: 1.0}.get(int(round(quality)), 1.0) if quality in (0, 1, 2) else float(quality)


def _nice_step(extent: float) -> float:
    raw = extent / 10.0
    mag = 10 ** math.floor(math.log10(max(raw, 1e-6)))
    for m in (1, 2, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def build(scene, cam: Camera, W: int, H: int, quality: int = 2, warn_ids=(), hover_id=None,
          show_labels: bool = False, show_grid: bool = True) -> Display:
    D = Display()
    D.W, D.H = W, H
    eye, right, up, fwd = cam.basis()
    f = cam.focal(H)
    near = cam.NEAR
    pk = scene.pack(seg_mult_for(quality))
    objs = pk["objs"]
    M = len(objs)

    # ── grade do chão ───────────────────────────────────────────────────────
    if show_grid and scene.grade:
        ext = max(10.0, scene.bounds_radius() * 1.3)
        step = _nice_step(ext * 2)
        n = int(ext // step)
        ks = np.arange(-n, n + 1) * step
        a = np.array([[k, 0, -n * step] for k in ks] + [[-n * step, 0, k] for k in ks], float)
        b = np.array([[k, 0, n * step] for k in ks] + [[n * step, 0, k] for k in ks], float)
        sa = cam.project(a, W, H)
        sb = cam.project(b, W, H)
        ok = (sa[2] > near) & (sb[2] > near)
        for i in np.nonzero(ok)[0]:
            D.grid.append((sa[0][i], sa[1][i], sb[0][i], sb[1][i], 1.0 if abs(ks[i % len(ks)]) < 1e-9 else 0.0))

    if M:
        stat = pk.get("static")
        if stat is None:                                   # materiais/formas não mudam: 1 vez por empacotamento
            stat = pk["static"] = {
                "col": np.array([o.material["cor"] for o in objs], float),
                "opac": np.array([o.material["opacidade"] for o in objs]),
                "estilo": np.array([{"holo": 0, "solido": 1, "wire": 2}.get(o.material["estilo"], 0) for o in objs]),
                "emis": np.array([o.material["emissivo"] for o in objs]),
                "tex": np.array([_TEX.get(o.material["textura"], 0) for o in objs]),
                "ground": np.array([o.fixo and o.tipo in ("plano", "disco") for o in objs]),
                "shadow": np.array([(not o.fixo) and o.tipo not in ("plano", "disco") for o in objs]),
                "r0": np.array([o.radius() / max(1e-9, float(np.max(np.abs(o.escala))) * o.pulso) for o in objs]),
            }
        col, opac, estilo, emis, tex, ground = (stat[k] for k in ("col", "opac", "estilo", "emis", "tex", "ground"))
        pos = np.array([o.pos for o in objs])
        S = np.array([o.escala * o.pulso for o in objs])
        R = np.array([o.R() for o in objs])
        sel = np.array([o.selecionado for o in objs])
        warn = np.array([o.id in warn_ids for o in objs]) if warn_ids else np.zeros(M, bool)
        hov = np.array([o.id == hover_id for o in objs]) if hover_id else np.zeros(M, bool)

        V, F, vobj, fobj = pk["V"], pk["F"], pk["vobj"], pk["fobj"]
        Vw = np.einsum("nij,nj->ni", R[vobj], V * S[vobj]) + pos[vobj]
        rel = Vw - eye
        x, y, z = rel @ right, rel @ up, rel @ fwd
        zc = np.maximum(z, 1e-6)
        sx = W / 2.0 + f * x / zc
        sy = H / 2.0 - f * y / zc

        # geometria de tela completa (sem descarte) para seleção por pinça
        starts = np.searchsorted(vobj, np.arange(M))
        bx0, bx1 = np.minimum.reduceat(sx, starts), np.maximum.reduceat(sx, starts)
        by0, by1 = np.minimum.reduceat(sy, starts), np.maximum.reduceat(sy, starts)
        fstarts = np.searchsorted(fobj, np.arange(M))
        fends = np.append(fstarts[1:], len(fobj))
        zmin = np.minimum.reduceat(z, starts)
        D.geom = {"sx": sx, "sy": sy, "z": z, "F": F, "objs": objs, "bbox": np.stack([bx0, by0, bx1, by1], 1),
                  "fs": fstarts, "fe": fends, "zmin": zmin}

        P = Vw[F]                                   # (K,4,3)
        n = np.cross(P[:, 2] - P[:, 0], P[:, 3] - P[:, 1])
        nl = np.linalg.norm(n, axis=1)
        good = nl > 1e-12
        nh = n / np.maximum(nl, 1e-12)[:, None]
        ctr = P.mean(axis=1)
        vdir = eye - ctr
        vlen = np.linalg.norm(vdir, axis=1)
        vh = vdir / np.maximum(vlen, 1e-12)[:, None]
        facing = np.einsum("ij,ij->i", nh, vh)
        dbl = pk["dbl"]
        zf = z[F]
        poly = np.stack([sx[F], sy[F]], axis=2)     # (K,4,2)
        e1, e2 = poly[:, 2] - poly[:, 0], poly[:, 3] - poly[:, 1]
        area = 0.5 * np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0])
        vis = good & (dbl | (facing > 0)) & (zf.min(axis=1) > near) & (area > 0.35)
        vis &= (poly[:, :, 0].max(1) > -50) & (poly[:, :, 0].min(1) < W + 50)
        vis &= (poly[:, :, 1].max(1) > -50) & (poly[:, :, 1].min(1) < H + 50)
        idx = np.nonzero(vis)[0]
        if len(idx):
            fo = fobj[idx]
            ndl = np.einsum("ij,j->i", nh[idx], LIGHT)
            ndl = np.where(dbl[idx], np.abs(ndl), np.maximum(ndl, 0))
            diff = 0.38 + 0.62 * ndl
            rim = (1 - np.abs(facing[idx])) ** 2
            tmod = np.ones(len(idx))
            fl = pk["floc"][idx]
            tk = tex[fo]
            m1 = tk == 1; tmod[m1] = np.where(fl[m1] % 2 == 0, 1.12, 0.72)
            m2 = tk == 2; tmod[m2] = np.where(np.floor(ctr[idx][m2, 1] * 2.0) % 2 == 0, 1.1, 0.7)
            m3 = tk == 3; tmod[m3] = 0.65 + 0.5 / (1 + np.exp(-ctr[idx][m3, 1] * 0.5))
            m4 = tk == 4; tmod[m4] = 0.7 + 0.45 * ((fl[m4] * 2654435761 % 1000) / 1000.0)
            base = col[fo] * (diff * tmod)[:, None] + 255 * emis[fo][:, None] * 0.5 + 30 * rim[:, None]
            base = np.clip(base, 0, 255)
            st = estilo[fo]
            # "wire" agora é um holograma de superfície: preenchimento branco translúcido +
            # contorno luminoso. Wireframe puro escondia o volume e deixava armaduras,
            # anatomia e máquinas parecendo um emaranhado de linhas.
            alpha = np.where(st == 1, 0.96, np.where(st == 2, 0.58, opac[fo] * (0.55 + 0.45 * diff)))
            alpha = np.clip(alpha + 0.25 * emis[fo], 0, 1)
            edge_rgb = np.clip(col[fo] * 0.45 + 255 * 0.55 * (0.55 + 0.45 * diff)[:, None], 0, 255)
            edge_rgb = np.where((st == 1)[:, None], np.clip(base * 0.55, 0, 255), edge_rgb)
            holo_a = 0.22 + 0.58 * np.minimum(1.0, opac[fo] / 0.45)
            edge_a = np.where(st == 2, 0.98, np.where(st == 1, 0.72, holo_a))
            edge_a = np.where(ground[fo], 0.10, edge_a)
            ew = np.where(st == 2, 1.15, 1.0)
            s_ = sel[fo]; w_ = warn[fo]; h_ = hov[fo]
            edge_rgb[h_] = HOVER_COLOR
            edge_rgb[s_] = SEL_COLOR
            edge_rgb[w_] = WARN_COLOR
            edge_a = np.where(s_ | w_ | h_, 1.0, edge_a)
            ew = np.where(s_ | w_, 2.2, np.where(h_, 1.6, 1.0))
            fill_rgb = np.where(w_[:, None], base * 0.4 + np.array(WARN_COLOR) * 0.6, base)
            key = zf[idx].mean(axis=1) + np.where(ground[fo], 1e7, 0.0)     # chão sempre ao fundo
            order = np.argsort(-key)
            D.poly = poly[idx][order].astype(np.float32)
            D.fill = np.concatenate([fill_rgb, alpha[:, None] * 255], 1)[order].astype(np.uint8)
            D.edge = np.concatenate([edge_rgb, edge_a[:, None] * 255], 1)[order].astype(np.uint8)
            D.ew = ew[order].astype(np.float32)

        # sombras de contato (vetorizado) + colchetes + info de tela
        cxs, cys = (bx0 + bx1) / 2, (by0 + by1) / 2
        rpxs = np.maximum(8.0, 0.5 * np.hypot(bx1 - bx0, by1 - by0))
        okz = zmin > near
        for i in np.nonzero(okz)[0]:
            D.screen[objs[i].id] = (float(cxs[i]), float(cys[i]), float(rpxs[i]), float(zmin[i]))
        sm = stat["shadow"] & okz
        if sm.any():
            rr = stat["r0"][sm] * S[sm].max(axis=1)
            gp = pos[sm].copy()
            h = np.maximum(0.0, gp[:, 1] - rr)
            gp[:, 1] = 0.0
            gx, gy, gz = cam.project(gp, W, H)
            good_s = gz > near
            rx = rr * 0.95 * f / np.maximum(gz, 1e-6)
            ry = rx * max(0.18, math.sin(math.radians(max(8.0, cam.pitch))))
            al = 0.28 / (1.0 + h / np.maximum(rr * 2.5, 0.3))
            D.shadows = [(float(a), float(b), float(c), float(d), float(e))
                         for a, b, c, d, e, g_ in zip(gx, gy, rx, ry, al, good_s) if g_]
        for i in np.nonzero(sel | (hov if hover_id else False) | bool(show_labels))[0] if (sel.any() or hover_id or show_labels) else []:
            o = objs[i]
            if not okz[i]:
                continue
            if o.selecionado:
                c = WARN_COLOR if o.id in warn_ids else SEL_COLOR
                D.brackets.append((float(bx0[i]), float(by0[i]), float(bx1[i]), float(by1[i]), c))
            if not o.fixo:
                D.labels.append((o.nome, float((bx0[i] + bx1[i]) / 2), float(by0[i]) - 8,
                                 SEL_COLOR if o.selecionado else (245, 248, 255)))

    # ── linhas, partículas e textos (não entram na malha empacotada) ───────
    spheres = None
    for o in scene.objs.values():
        if not o.visivel:
            continue
        if o.kind == "mesh" and o.forma.get("contornos"):
            if spheres is None:
                spheres = [(q.pos, float(q.forma.get("raio", 1.0)) * float(np.max(np.abs(q.escala))) * q.pulso, q.id,
                            float(np.linalg.norm(q.pos - eye)))
                           for q in scene.objs.values()
                           if q.visivel and q.kind == "mesh" and q.tipo == "esfera"]
            _contour_lines(D, o, cam, W, H, eye, near, f, spheres)
            continue
        if o.kind == "line":
            pts = np.array(o.forma.get("pontos") or [], float).reshape(-1, 3)
            if len(pts) < 2:
                continue
            w = (pts * o.escala) @ o.R().T + o.pos
            a, b, c = cam.project(w, W, H)
            ok = c > near
            col = o.material["cor"]
            sel = o.selecionado
            D.lines.append((np.stack([a, b], 1)[ok] if ok.all() else np.stack([a, b], 1)[ok],
                            (*(SEL_COLOR if sel else col), int(255 * max(0.15, min(1.0, o.material["opacidade"] + 0.3)))),
                            float(o.forma.get("largura", 1.4)) * (1.6 if sel else 1.0), bool(o.forma.get("fechada", False))))
        elif o.kind == "particles" and o.pstate is not None:
            w = o.pstate["p"] + o.pos
            a, b, c = cam.project(w, W, H)
            ok = c > near
            if ok.any():
                rpx = max(1.0, 2.0 * float(o.forma.get("raio", 0.05)) * f / max(near, float(np.median(c[ok]))))
                D.points.append((np.stack([a, b], 1)[ok], min(rpx, 9.0),
                                 (*(SEL_COLOR if o.selecionado else o.material["cor"]), int(255 * min(1.0, o.material["opacidade"] + 0.35)))))
            if o.id not in D.screen and ok.any():
                D.screen[o.id] = (float(np.median(a[ok])), float(np.median(b[ok])), 30.0, float(np.median(c[ok])))
        elif o.kind == "text":
            a, b, c = cam.project(o.pos[None, :], W, H)
            if c[0] > near:
                D.labels.append((str(o.forma.get("texto", o.nome)), float(a[0]), float(b[0]),
                                 (*o.material["cor"],)))
    return D


# ── contornos de relevo sobre esferas (continentes, crateras, faixas) ───────
def _contour_prep(o):
    """Junta todos os contornos do objeto num único array (1 cálculo por quadro, não 1 por contorno)."""
    cont = o.forma.get("contornos") or []
    cache = getattr(o, "_cont_cache", None)
    if cache is not None and cache[0] is cont:
        return cache[1]
    parts, meta, n0 = [], [], 0
    for c in cont:
        try:
            a = np.radians(np.array(c["pts"], float).reshape(-1, 2))
            u = np.stack([np.cos(a[:, 0]) * np.cos(a[:, 1]), np.sin(a[:, 0]), np.cos(a[:, 0]) * np.sin(a[:, 1])], 1)
            if c.get("fechada"):
                u = np.vstack([u, u[:1]])
            cor = parse_color(c["cor"]) if c.get("cor") else None
            meta.append((n0, n0 + len(u), float(c.get("alfa", 0.8)), float(c.get("w", 1.0)), cor))
            parts.append(u)
            n0 += len(u)
        except Exception:
            continue
    prep = (np.vstack(parts), meta) if parts else None
    o._cont_cache = (cont, prep)
    return prep


def _contour_lines(D, o, cam: Camera, W: int, H: int, eye, near: float, f: float, spheres) -> None:
    """Desenha só o lado visível do contorno; esconde o que fica atrás do próprio corpo ou de outra esfera."""
    prep = _contour_prep(o)
    if prep is None:
        return
    U, meta = prep
    rad = float(o.forma.get("raio", 1.0)) * np.asarray(o.escala, float) * o.pulso
    dc = float(np.linalg.norm(o.pos - eye))
    if dc < 1e-6 or f * float(np.max(rad)) / dc < 9.0:        # pequeno demais na tela: detalhe não aparece
        return
    R = o.R()
    world = (U * rad) @ R.T + o.pos
    to_eye = eye - world
    dist = np.maximum(np.linalg.norm(to_eye, axis=1), 1e-9)
    ok = (np.einsum("ij,ij->i", U @ R.T, to_eye) / dist) > 0.05
    if not ok.any():
        return
    d = world - eye
    dd = np.maximum(np.einsum("ij,ij->i", d, d), 1e-12)
    for (cpos, crad, oid, cdist) in spheres:
        if oid == o.id or cdist - crad > dc:                   # só quem está mais perto do observador pode tapar
            continue
        t = ((cpos - eye) @ d.T) / dd
        closest = eye + t[:, None] * d
        ok &= ~((t > 0) & (t < 0.999) & (np.einsum("ij,ij->i", closest - cpos, closest - cpos) < (crad * 0.985) ** 2))
    a, b, c = cam.project(world, W, H)
    ok &= c > near
    sel = o.selecionado
    base = np.asarray(o.material["cor"], float)
    deft = tuple(int(v) for v in np.clip(base * 0.30 + 255 * 0.70, 0, 255))
    for (i0, i1, alfa, w, cor) in meta:
        idx = np.nonzero(ok[i0:i1])[0]
        if len(idx) < 2:
            continue
        # Monochrome contour mode for the solar-system display.
        rgb = SEL_COLOR if sel else ((169, 196, 210) if getattr(o, "_monochrome_contours", False)
                                     else (cor if cor is not None else deft))
        al = int(255 * max(0.15, min(1.0, alfa)))
        idx = idx + i0
        runs = np.split(idx, np.nonzero(np.diff(idx) != 1)[0] + 1) if len(idx) > 1 else [idx]
        for run in runs:
            if len(run) >= 2:
                D.lines.append((np.stack([a[run], b[run]], 1), (*rgb, al), w * (1.5 if sel else 1.0), False))


# ── seleção por pinça ───────────────────────────────────────────────────────

def _inside_quads(poly: np.ndarray, px: float, py: float) -> np.ndarray:
    """Ponto dentro de quadriláteros convexos (K,4,2), qualquer orientação."""
    a = poly
    b = np.roll(poly, -1, axis=1)
    cr = (b[:, :, 0] - a[:, :, 0]) * (py - a[:, :, 1]) - (b[:, :, 1] - a[:, :, 1]) * (px - a[:, :, 0])
    return np.all(cr >= -1e-6, axis=1) | np.all(cr <= 1e-6, axis=1)


def pick(D: Display, px: float, py: float, tol: float = 22.0, only_ids=None):
    """Objeto sob (px, py). Faces exatas vencem; senão, o mais próximo dentro da tolerância."""
    g = D.geom
    best_hit = None          # (z, id)
    best_near = None         # (dist_norm, id)
    if g:
        objs, bb = g["objs"], g["bbox"]
        for i, o in enumerate(objs):
            if o.fixo or (only_ids is not None and o.id not in only_ids):
                continue
            x0, y0, x1, y1 = bb[i]
            if not (x0 - tol <= px <= x1 + tol and y0 - tol <= py <= y1 + tol):
                continue
            fs, fe = g["fs"][i], g["fe"][i]
            F = g["F"][fs:fe]
            sx, sy, z = g["sx"], g["sy"], g["z"]
            poly = np.stack([sx[F], sy[F]], axis=2)
            zf = z[F]
            ok = (zf.min(axis=1) > Camera.NEAR) & _inside_quads(poly, px, py)
            if ok.any():
                zz = float(zf[ok].mean(axis=1).min())
                if best_hit is None or zz < best_hit[0]:
                    best_hit = (zz, o.id)
            else:
                cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                r = max(8.0, 0.5 * math.hypot(x1 - x0, y1 - y0))
                dn = math.hypot(px - cx, py - cy) / r
                # perto da borda do objeto (dentro da tolerância)
                dx = max(x0 - px, 0, px - x1)
                dy = max(y0 - py, 0, py - y1)
                if math.hypot(dx, dy) <= tol and (best_near is None or dn < best_near[0]):
                    best_near = (dn, o.id)
    if best_hit:
        return best_hit[1]
    return best_near[1] if best_near else None
