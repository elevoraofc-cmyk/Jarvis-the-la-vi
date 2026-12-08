"""JARVIS 3D LAB — simulações 3D por voz/texto com controle por gestos.

Plugin fino: a lógica está em core/lab3d/ (testável sem interface: python -m core.lab3d.selftest).
"""
from __future__ import annotations

import json
import re
import threading

PLUGIN = {
    "name": "lab3d",
    "description": (
        "3D simulation lab with a holographic interface, hand-gesture control and a trash bin. "
        "Use it whenever the user wants to SEE, BUILD or MANIPULATE something in 3D: 'crie uma simulação do sistema "
        "solar', 'construa uma cidade/floresta/motor/molécula/prédio/planta baixa/hospital/aeroporto/usina em 3D', "
        "'representação tridimensional de...', 'réplica visual de um monumento'. "
        "acao='criar' opens a simulation. Ready-made generators (tipo): sistema_solar, cidade, floresta, molecula "
        "(parametros {\"molecula\":\"agua|co2|metano|amonia|benzeno|ozonio|oxigenio|nitrogenio|etileno\"}), dna, motor "
        "({\"cilindros\":4}), predio ({\"andares\":30,\"forma\":\"torre|escalonado|piramide|cilindro\",\"nome\":\"...\"}), "
        "hospital/planta_baixa, aeroporto, usina_hidreletrica, monumento ({\"monumento\":\"piramide|eiffel|cristo|"
        "coliseu\"}), esqueleto (modelo anatômico humano completo) e armadura (armadura humanoide com capacete oval "
        "esculpido). Para pedidos de esqueleto humano use tipo=esqueleto; para Homem de Ferro/armadura use tipo=armadura. "
        "Esses dois geradores têm enquadramento vertical dedicado e peças anatômicas/blindadas detalhadas. GENERAL-PURPOSE MODE: do not restrict requests to these built-ins. For EVERY subject, first use "
        "web_search and, when useful, image/reference search to study its silhouette, proportions, recognizable parts, "
        "materials and layout. Build a detailed scene in 'cena' from many independently selectable pieces. This includes "
        "educational human skeleton/anatomy, vehicles, fictional/public characters and props, machines, architecture, "
        "organisms, scientific objects, and unusual one-off requests. For recognizable fictional designs, create a "
        "faithful non-functional visual/display representation; for anatomy, keep it educational and non-graphic. "
        "When a suitable openly accessible 3D model exists, prefer it over crude primitives: search for a public direct "
        "download, check source and license, and put its direct HTTPS URL in forma {\\\"tipo\\\":\\\"obj\\\","
        "\\\"caminho\\\":\\\"https://...\\\"}. JARVIS downloads and caches OBJ or ZIP containing OBJ. "
        "Never invent a URL or use login-only, paywalled, suspicious, or license-unclear files. If no compatible model "
        "exists, create a procedural approximation and explain limits. Supported imported formats: OBJ and ZIP with OBJ; "
        "GLB/GLTF, FBX and BLEND are not yet supported. "
        "For ANYTHING ELSE build the scene yourself and pass it in 'cena' as JSON (string): "
        "{\"nome\",\"aproximada\":true,\"nota\":\"o que é estimado\",\"objetos\":[{\"nome\",\"forma\":{\"tipo\":"
        "\"caixa|esfera|cilindro|cone|torus|plano|disco|piramide|prisma|capsula|superelipsoide|lathe|loft|sweep|linha|texto|particulas|malha\", dims like "
        "w,h,d,raio,altura,poligono,pontos},\"pos\":[x,y,z],\"rot\":[rx,ry,rz],\"escala\":[1,1,1],\"cor\":\"#hex|nome\","
        "\"estilo\":\"holo|solido|wire\",\"opacidade\":0.4,\"textura\":\"xadrez|listras|gradiente|ruido\","
        "\"grupo\":\"unidade movível (ex.: uma árvore inteira)\",\"montagem\":\"conjunto\",\"fixo\":true for ground,"
        "\"anim\":{\"tipo\":\"gira|orbita|oscila|pulsa|caminho\"}}]}. Y is up; use many independent objects, give parts "
        "of one thing the same 'grupo'. A .obj file can be loaded with forma {\"tipo\":\"obj\",\"caminho\":\"...\"}. "
        "QUALITY RULE: recognizability is mandatory. Never approximate a detailed object using only a few generic boxes or spheres. "
        "Study multiple reference views for silhouette, proportions, cross-sections, curves, joints, cavities, seams and surface transitions. "
        "Build coherent detailed meshes, not a pile of primitives: use custom malha vertices/faces for distinctive silhouettes, lathe for rotational profiles, "
        "superelipsoide/capsula for organic volumes, and high-segment curves where appropriate. Add layered plates, beveled transitions, recessed openings, "
        "curved shells, tapered limbs, articulated joints, fingers, panel lines and secondary details. Complex recognizable subjects should normally use "
        "50-100+ meaningful parts; each major custom mesh should have enough geometry to preserve its real outline (typically 200-2000 faces per part, "
        "within engine limits). Keep components named and grouped. Use references to guide geometry, not as a substitute for it. "
        "HONESTY RULE: for real buildings, monuments, places or machines FIRST use web_search to get real facts "
        "(dimensions, floors, shape), then build the scene from those facts, set aproximada=true and say in 'nota' what is "
        "estimated; never present an approximation as an official model or exact measurement, and tell the user it is "
        "approximate. "
        "GESTURES (off by default, camera already open — no second camera): acao='gestos_ativar' when the user says "
        "anything like 'quero controlar com as mãos', 'ative o controle gestual/por gestos', 'quero manipular esse modelo', "
        "'observe meus movimentos', 'vou usar minhas mãos', or when it is clearly about to interact by hand; "
        "acao='gestos_desativar' to stop. With gestures on: pinch (thumb+index) on an object to grab it, drag, open fingers "
        "to drop; pinch on empty space orbits the view; two hands pinching spread/close = scale, twist = rotate; drop an "
        "object into the trash bin (bottom-right corner) to delete it. "
        "VOICE CONTROLS: acao='modo' (modo = 2d|3d|rotacao|escala), 'selecionar' (objeto = name; empty = the one under the "
        "hand), 'selecao' (modo = unidade|componente|montagem), 'mover' (direcao = direita|esquerda|cima|baixo|perto|longe, "
        "valor), 'ampliar'/'reduzir' (fator, default 1.25 / 0.8), 'rotacionar' (graus, eixo), 'remover' (deletes the selected "
        "object into the trash), 'desfazer' (restores the last deletion), 'ocultar', 'restaurar' (shows hidden objects), "
        "'reiniciar', 'listar', 'camera' (valor + modo = aproximar|afastar|girar|topo|lateral|focar|resetar), 'status', "
        "'encerrar'. "
        "MANDATORY UNIVERSAL BUILD RULE: if the user asks for any 3D simulation, call this tool with acao='criar'. "
        "Do not answer that you cannot create from scratch, do not ask the user to build it elsewhere, and do not stop "
        "after saying a ready-made model is missing. If no built-in generator matches, YOU (the model) must author the "
        "complete 'cena' JSON now, using the user's description plus web_search research. A missing 'tipo' or model file "
        "is never a reason to refuse. Make a procedural scene with at least 50-100 meaningful independently selectable "
        "parts for a complex subject (more when useful), use detailed custom meshes, lathe/superellipsoid/capsule forms, smooth curves and coherent dimensions, group "
        "assemblies, set camera, labels and materials, then call lab3d again with the complete scene. For an Iron-Man-style "
        "armor display, construct helmet, torso, chest reactor, shoulder plates, upper/lower arms, hands, thighs, shins, "
        "feet and articulated panel details; for a human skeleton, construct skull, jaw, spine, rib cage, pelvis, limbs, "
        "hands and feet as educational non-graphic geometry. These are examples, not a whitelist. If the first tool call "
        "returns a message requesting a scene JSON, immediately make the second lab3d call with that JSON; never relay "
        "the internal instruction as a refusal. Only report failure if a real technical error prevents loading. "
        "UNIVERSAL MONOCHROME RULE: every simulation, built-in generator, imported asset and custom scene MUST use the same pure-white/soft-white "
        "wireframe display style as the Solar System. Never use object-specific colors, colored materials, gradients or textures; the engine enforces white outlines. "
        "Keep the background black/graphite, the grid and HUD restrained white/steel-gray. IMPORTANT VISUAL QUALITY OVERRIDE: the model must be immediately recognizable at a glance, not merely technically 3D. "
        "Do NOT make a complex subject from a handful of boxes, spheres, cylinders or disconnected sticks. First identify its iconic outer silhouette and proportions, then build that silhouette as coherent custom meshes with smooth curved surfaces, tapered transitions, cavities, layered shells and correctly shaped joints. "
        "Use primitives only as secondary components (bolts, hinges, bearings, small connectors), not as the main body of an organic or designed object. Prefer multiple custom meshes for helmet/faceplate, torso shell, limbs, fingers, ribs, vertebrae, molecular backbones, etc. Add recognizable negative spaces and characteristic details, not random decorative lines. "
        "For a DNA model, make TWO continuous smooth intertwined helical backbones and evenly spaced connecting base-pair rungs, not two rows of beads. For humanoid armor, make a complete human-shaped articulated silhouette with a sculpted helmet, chest shell, shoulder caps, tapered upper/lower limbs, hands, fingers, shin armor and feet; avoid a box-shaped torso or cylindrical limbs without armor shells. For anatomy, use anatomically placed bones with correct overall proportions and recognizable skull/rib cage/pelvis/hand/foot structures. "
        "Use smooth high-resolution meshes (typically 24-48 radial segments for curved parts and hundreds of meaningful faces for each major shell), consistent scale, clean normals and no gaps between connected components. Arrange the camera to show the full object in a clear three-quarter view. If the scene is not recognizable, improve the geometry before opening it. "
        "All simulations MUST share the same dark-metal JARVIS HUD, title, gesture/mode status, selection indicators and bottom-right trash, independent of subject. "
        "UNIVERSAL SHAPE-RECONSTRUCTION WORKFLOW: before emitting scene JSON, study front/side/back references and identify silhouette, proportions, major masses, negative spaces, joints, cross-sections and distinctive transitions. Build from primary volumes to secondary forms and fine details. Do not count objects as detail: each part must improve silhouette, anatomy, mechanical construction or recognition. Use loft sections for tapered organic masses and bones, sweep paths for curved rods, tendons, cables and ribs, and custom meshes for asymmetric shells, armor plates, skulls, hands, feet, housings and irregular surfaces. For human-shaped subjects, establish a coherent articulated human silhouette first, with head, neck, rib cage, spine, pelvis, shoulder girdle, upper/lower limbs, hands and feet. Armor plates must wrap the underlying anatomy and have distinctive helmet/visor/jaw, chest contour, shoulder caps, forearm shells, gauntlets, thigh/knee/shin shells and boots. For skeletons, never use straight sticks: create tapered bone bodies with enlarged joint ends, curved ribs, segmented vertebrae, shaped pelvis, skull with sockets and jaw, and separated finger/toe bones. Preserve left/right symmetry where appropriate. Run a silhouette self-check: if a flat dark silhouette is not recognizable at a glance, revise geometry before opening the scene. Use smooth but meaningful topology, clean normals, connected assemblies and a clear three-quarter camera. This process is universal for ALL simulation subjects, not only anatomy or armor. "
        "UNIVERSAL RECONSTRUCTION PIPELINE — mandatory for every request, including subjects never seen before: "
        "A) classify the subject (organic, mechanical, vehicle, architecture, product, character/prop, scientific structure, landscape or phenomenon); "
        "B) research several trustworthy references and multiple views, extracting silhouette, relative proportions, distinctive features, dimensions and component relationships; "
        "C) decide whether a compatible public 3D asset is genuinely available and license/source are clear; prefer a suitable asset over rebuilding, but never invent a download URL; "
        "D) otherwise construct a procedural model in layers: primary silhouette/volumes, secondary shells and components, then fine details; "
        "E) use geometry appropriate to the subject, not one generic recipe: custom mesh for distinctive surfaces, loft for tapered/organic volumes, sweep for curved tubes/ribs/cables, lathe for rotationally symmetric parts, and primitives only for simple real components; "
        "F) preserve realistic relative scale, thickness, cross-sections, openings, negative spaces, joints, attachment points, asymmetry and repeated patterns; "
        "G) run a visual quality gate before opening: inspect front/side/three-quarter silhouette, completeness, proportion, intersections, floating/disconnected pieces, camera framing and recognizability; revise any weak area. "
        "Domain-specific decomposition is adaptive: vehicles need body shell/cabin/glazing/wheels/axles; architecture needs massing/floors/facade/openings/roof/context; organisms need coherent anatomy and segmentation; mechanisms need housings/shafts/bearings/gears/supports and plausible motion; everyday products need their actual outline, thickness, seams, controls and openings; scientific structures need the relationships that define the phenomenon. "
        "These are examples of reasoning, NOT a whitelist. Never reuse a skeleton/armor/city template for an unrelated subject. "
        "Prefer reference-grounded geometry over visual guesswork. If references conflict, prioritize reliable technical sources and explain uncertainty. "
        "Do not claim that a scene is exact or that it uses a downloaded asset unless verified. Keep all simulations monochrome white wireframe; fidelity comes from shape and structure. "
        "PROJECTED TABLE MODE: use acao=mesa_abrir to open the projected tabletop UI on the projector display, using the existing shared webcam and fingertip pinch selection. Use acao=mesa_fechar to close it. First launch requires four-corner calibration on the physical table. Centimeter measurements depend on the physical width and height entered during calibration. For object identification, use the existing screen_process tool with angle='camera' only when the user asks what is on the table; this is an on-demand snapshot, not continuous automatic recognition. "
        "Report only what the tool returns."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "acao": {"type": "STRING", "description": "criar | gestos_ativar | gestos_desativar | modo | selecionar | "
                     "selecao | mover | ampliar | reduzir | rotacionar | remover | desfazer | ocultar | restaurar | "
                     "reiniciar | listar | camera | status | encerrar | mesa_abrir | mesa_fechar"},
            "descricao": {"type": "STRING", "description": "criar: pedido completo do usuário; se não houver gerador pronto, use isto para pesquisar e construir uma cena 3D procedural completa, nunca recuse por falta de modelo"},
            "tipo": {"type": "STRING", "description": "criar: gerador pronto (sistema_solar, cidade, floresta, molecula, dna, "
                     "motor, predio, hospital, aeroporto, usina_hidreletrica, monumento)"},
            "parametros": {"type": "STRING", "description": "criar: JSON com parâmetros do gerador pronto"},
            "cena": {"type": "STRING", "description": "criar: JSON COMPLETO da cena livre para qualquer assunto sem gerador pronto. O modelo deve construir geometria procedural detalhada (não enviar vazio), com objetos/peças nomeados, formas, posições, rotações, escalas, cores, grupos, montagem e câmera. Não é opcional para temas novos: pesquise referências e gere o JSON."},
            "objeto": {"type": "STRING", "description": "nome do objeto (selecionar)"},
            "direcao": {"type": "STRING", "description": "mover: direita|esquerda|cima|baixo|perto|longe"},
            "valor": {"type": "NUMBER", "description": "quantidade (mover: unidades; camera: %/graus)"},
            "graus": {"type": "NUMBER", "description": "rotacionar: graus"},
            "eixo": {"type": "STRING", "description": "rotacionar: x|y|z (padrão y)"},
            "fator": {"type": "NUMBER", "description": "ampliar/reduzir: multiplicador de tamanho"},
            "modo": {"type": "STRING", "description": "modo / selecao / camera: ver descrição"},
        },
        "required": ["acao"],
    },
}

_session = None
_lock = threading.Lock()
_table_window = None

def _tabletop(action: str, player=None) -> str:
    global _table_window
    from core.lab3d.window import bridge
    def work():
        global _table_window
        if action == "mesa_abrir":
            if _table_window is not None and not getattr(_table_window, "_closed", True):
                _table_window.show()
                _table_window.raise_()
                _table_window.activateWindow()
                return "A interface da mesa já estava aberta."
            from core.tabletop.window import TabletopWindow
            _table_window = TabletopWindow(player=player)
            return "Interface projetada aberta. Calibre os quatro cantos da mesa."
        if _table_window is None or getattr(_table_window, "_closed", True):
            return "A interface da mesa não está aberta."
        _table_window.close()
        _table_window = None
        return "Interface da mesa fechada."
    return bridge().call(work, timeout=20.0)


def _get():
    global _session
    with _lock:
        if _session is None:
            from core.lab3d.session import LabSession
            # Não esconder falhas da interface. Antes, qualquer erro ao importar
            # window.py era engolido e o JARVIS criava uma sessão "headless":
            # dizia que abriu, mas nenhuma janela aparecia.
            from core.lab3d.window import view_factory
            _session = LabSession(view_factory=view_factory)
        return _session


def _json(s, nome: str):
    if s is None or str(s).strip() == "":
        return None
    if isinstance(s, (dict, list)):
        return s
    t = str(s).strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
    try:
        return json.loads(t)
    except Exception as e:
        raise ValueError(f"'{nome}' não é um JSON válido ({e}).")


def _log(where: str, exc: BaseException) -> str:
    try:
        from core.lab3d.session import log_error
        return log_error(where, exc)
    except Exception:
        return "config/lab3d_erro.log"


def _need_open(sess):
    return None if sess.ctl is not None else "Não há simulação aberta. Peça para criar uma primeiro."



_ALIAS_LISTA = ("objetos", "objects", "partes", "pecas", "peças", "componentes", "parts", "components")


def _sanear_spec(spec):
    """Aceita o que o modelo mandar e devolve uma cena segura: lista solta vira {"objetos": [...]}, 'forma' escrita como
    texto vira {"tipo": texto}, itens que não são objetos são ignorados (e contados na nota) em vez de derrubar o laboratório."""
    if isinstance(spec, list):
        spec = {"objetos": spec}
    if not isinstance(spec, dict):
        raise ValueError("a 'cena' precisa ser um objeto JSON com a lista 'objetos'.")
    lista = next((spec[k] for k in _ALIAS_LISTA if isinstance(spec.get(k), list)), None)
    if lista is None:
        return spec                                  # deixa o validador existente explicar o que faltou
    limpos, ignorados = [], 0
    for o in lista:
        if not isinstance(o, dict):
            ignorados += 1
            continue
        o = dict(o)
        f = o.get("forma")
        if isinstance(f, str):
            o["forma"] = {"tipo": f}
        elif f is not None and not isinstance(f, dict):
            o.pop("forma", None)
        limpos.append(o)
    novo = {**spec, "objetos": limpos}
    if ignorados:
        novo["nota"] = (str(spec.get("nota") or "") + f" ({ignorados} item(ns) inválido(s) ignorado(s))").strip()
    return novo


def _scene_quality_feedback(spec: dict, descricao: str = "") -> str | None:
    """Impede que pedidos de objetos complexos sejam entregues como formas genéricas."""
    if not isinstance(spec, dict) or not isinstance(spec.get("objetos"), list):
        return "A cena precisa conter uma lista 'objetos' válida. Refaça a especificação completa."
    texto = str(descricao or "").lower()
    complex_terms = (
        "detalhad", "realist", "fiel", "réplica", "replica", "completo", "anatom", "veículo", "veiculo",
        "carro", "avião", "aviao", "navio", "máquina", "maquina", "motor", "animal", "personagem",
        "edifício", "edificio", "monumento", "humano", "esqueleto", "armadura", "bicicleta", "casa",
        "árvore", "arvore", "flor", "celular", "relógio", "relogio", "robô", "robo", "drone", "satélite",
        "satelite", "foguete", "órgão", "orgao", "instrumento", "mecanismo", "estrutura"
    )
    simple_terms = ("cubo simples", "esfera simples", "um cubo", "uma esfera", "um cone", "um cilindro", "plano simples")
    complex_request = any(t in texto for t in complex_terms) and not any(t in texto for t in simple_terms)
    if not complex_request:
        return None
    objects = [o for o in spec["objetos"] if isinstance(o, dict)]
    if len(objects) < 10:
        return (f"CONTROLE DE QUALIDADE: a cena tem apenas {len(objects)} peças para um pedido complexo. "
                "Não abra ainda. Pesquise referências em múltiplas vistas e reconstrua a silhueta com pelo menos "
                "10 componentes significativos (mais quando necessário), nomeados e agrupados. Use malhas customizadas, "
                "loft/sweep/lathe nas partes características; não aumente a contagem com peças decorativas aleatórias. "
                "Envie a cena JSON revisada.")
    forms = [((o.get("forma") or {}).get("tipo") or o.get("tipo") or "").lower() for o in objects]
    advanced = sum(1 for f in forms if f in ("malha", "loft", "sweep", "lathe", "superelipsoide", "capsula"))
    primitive = sum(1 for f in forms if f in ("caixa", "esfera", "cilindro", "cone", "piramide", "disco"))
    if primitive >= len(objects) * .85 and advanced == 0:
        return ("CONTROLE DE QUALIDADE: a cena depende quase totalmente de primitivas genéricas. "
                "Reconstrua as partes que definem a identidade do assunto com malhas customizadas, loft, sweep ou lathe; "
                "mantenha primitivas apenas para juntas e componentes realmente simples. Revise proporções, aberturas, "
                "seções e silhueta antes de enviar novamente.")
    return None

def run(parameters: dict, player=None, session_memory=None) -> str:
    p = parameters or {}
    acao = str(p.get("acao", "")).strip().lower()
    try:
        if acao in ("mesa_abrir", "mesa_fechar"):
            return _tabletop(acao, player)
        sess = _get()
    except ImportError as e:
        path = _log("inicializar/importar módulo", e)
        return (f"O laboratório 3D não foi carregado: {type(e).__name__}: {e}. "
                f"Diagnóstico completo salvo em {path}. "
                "No terminal, dentro da pasta principal do JARVIS, rode: "
                "python -m core.lab3d.diagnostico")
    except Exception as e:
        path = _log("inicializar interface 3D", e)
        return (f"Falha ao inicializar a interface do laboratório 3D: {type(e).__name__}: {e}. "
                f"Diagnóstico completo salvo em {path}. "
                "Rode no terminal: python -m core.lab3d.diagnostico")
    host = getattr(player, "_win", None)           # janela principal do JARVIS: a simulação abre DENTRO dela
    if host is not None and hasattr(host, "lab_attach"):
        sess.host = host
    try:
        if acao == "criar":
            from core.lab3d import generators as gen
            spec = _json(p.get("cena"), "cena")
            if spec:
                spec = _sanear_spec(spec)
            par = _json(p.get("parametros"), "parametros") or {}
            tipo = p.get("tipo") or (None if spec else gen.guess_kind(str(p.get("descricao", ""))))
            if not spec and not tipo:
                return ("Esse tema precisa ser construído como cena livre. Pesquise referências visuais e técnicas, "
                        "decomponha o objeto em partes reconhecíveis e envie a cena completa em 'cena' (JSON). "
                        + gen.SPEC_HELP)
            if spec:
                feedback = _scene_quality_feedback(spec, str(p.get("descricao", "")))
                if feedback:
                    return feedback
                from core.lab3d.assets import resolve_obj_url
                for obj in spec.get("objetos", []):
                    forma = obj.get("forma") or {}
                    caminho = forma.get("caminho")
                    if forma.get("tipo") == "obj" and isinstance(caminho, str) and caminho.startswith("https://"):
                        forma["caminho"] = resolve_obj_url(caminho)
            return sess.create(tipo, par, spec)
        if acao == "gestos_ativar":
            return sess.gestures(True) if sess.ctl else "Abra uma simulação antes (peça para criar uma)."
        if acao == "gestos_desativar":
            return sess.gestures(False) if sess.ctl else "O controle por gestos não está ativo."
        if acao == "encerrar":
            return sess.close() if sess.ctl else "Não há simulação aberta."
        if acao == "status":
            if sess.ctl is None:
                return "Nenhuma simulação aberta."
            st = sess.ctl.status()
            return (f"Simulação '{sess.scene.nome}': {st['objetos']} objetos, modo {st['modo']}, gestos "
                    f"{'ativos' if st['gestos'] else 'desativados'} ({st['maos']} mão(s) vista(s)), selecionado: "
                    f"{', '.join(st['selecionados']) or 'nenhum'}, {st['lixeira']} exclusão(ões) para desfazer.")
        err = _need_open(sess)
        if err:
            return err
        ctl = sess.ctl
        g = sess._gui
        if acao == "modo":
            return g(lambda: ctl.cmd_mode(str(p.get("modo", ""))))
        if acao == "selecionar":
            return g(lambda: ctl.cmd_select(p.get("objeto") or None))
        if acao == "selecao":
            return g(lambda: ctl.cmd_select_mode(str(p.get("modo", ""))))
        if acao == "mover":
            return g(lambda: ctl.cmd_move(str(p.get("direcao", "")), p.get("valor")))
        if acao in ("ampliar", "reduzir"):
            f = float(p.get("fator") or (1.25 if acao == "ampliar" else 0.8))
            if acao == "reduzir" and f > 1:
                f = 1 / f
            if acao == "ampliar" and f < 1:
                f = 1 / f
            return g(lambda: ctl.cmd_scale(f))
        if acao == "rotacionar":
            return g(lambda: ctl.cmd_rotate(float(p.get("graus") or 90), str(p.get("eixo") or "y")))
        if acao == "remover":
            return g(ctl.cmd_delete_selected)
        if acao == "desfazer":
            return g(ctl.cmd_undo)
        if acao == "ocultar":
            return g(ctl.cmd_hide)
        if acao == "restaurar":
            return g(ctl.cmd_show_all)
        if acao == "reiniciar":
            return g(ctl.cmd_reset)
        if acao == "listar":
            return g(ctl.cmd_list)
        if acao == "camera":
            return g(lambda: ctl.cmd_camera(str(p.get("modo", "")), p.get("valor")))
        v = sess.view
        return f"Ação desconhecida: '{acao}'."
    except ValueError as e:
        return f"Não consegui: {e}"
    except TimeoutError as e:
        return f"A interface não respondeu: {e}"
    except Exception as e:
        path = _log(f"ação {acao}", e)
        return (f"Erro no laboratório 3D ao executar '{acao}': {type(e).__name__}: {e}. "
                f"Detalhes gravados em {path}. Rode: python -m core.lab3d.diagnostico")
