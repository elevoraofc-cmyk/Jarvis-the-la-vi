"""core/docs_estilo.py — o "designer" dos documentos do Jarvis (v23).

IDEIA
    Quem escreve o conteúdo (o modelo) NUNCA escolhe tamanho de letra. Ele só diz o que cada bloco É
    (título, subtítulo, parágrafo, lista, tabela, destaque...). O estilo vem de UM sistema de design:
    todo texto do documento sai de estilos com tamanho fixo por papel, então não existe "uma letra
    pequena e outra grande" por acidente.

ESCALA DE TAMANHOS (pontos) — a mesma em todos os formatos
    título 28 · subtítulo 14 · H1 20 · H2 16 · H3 13 · corpo 11 · tabela 10 · legenda 9 · código 10

BLOCOS ACEITOS (JSON)
    {"t":"h1|h2|h3|p|ul|ol|tabela|destaque|citacao|codigo|imagem|sep|quebra", ...}
    p/h*: {"x": "texto com **negrito**, *itálico* e `código`"}      ul/ol: {"itens": ["a", ["b", ["sub1"]]]}
    tabela: {"cab": [...], "linhas": [[...]], "legenda": "..."}      destaque: {"x": "...", "rotulo": "Importante"}
    citacao: {"x": "...", "autor": "..."}   codigo: {"x": "...", "lang": "python"}   imagem: {"caminho": "...", "legenda": "..."}
"""
from __future__ import annotations

import html as _html
import re
from datetime import date
from pathlib import Path

# ───────────────────────── design tokens ─────────────────────────
TAM = {"titulo": 28, "subtitulo": 14, "h1": 20, "h2": 16, "h3": 13, "corpo": 11, "tabela": 10, "legenda": 9, "codigo": 10}

TEMAS = {
    "profissional": dict(fonte="Calibri", pdf="Helvetica", cor="1F3A5F", acento="2E75B6", texto="262626", suave="EAF1F8",
                         zebra="F4F7FA", borda="C5D0DC", cinza="6B7280"),
    "moderno": dict(fonte="Segoe UI", pdf="Helvetica", cor="0F766E", acento="14B8A6", texto="1F2937", suave="E6F6F4",
                    zebra="F3FAF9", borda="BFE3DE", cinza="6B7280"),
    "classico": dict(fonte="Georgia", pdf="Times-Roman", cor="111111", acento="7A1F1F", texto="1A1A1A", suave="F3EFEA",
                     zebra="F8F6F3", borda="D8D2C8", cinza="666666"),
    "escolar": dict(fonte="Arial", pdf="Helvetica", cor="1D4ED8", acento="F59E0B", texto="1F2937", suave="EFF4FF",
                    zebra="F7F9FF", borda="C7D5F5", cinza="6B7280"),
}
CODIGO_FONTE = "Consolas"


def tema(nome: str | None) -> dict:
    return TEMAS.get((nome or "profissional").lower().strip(), TEMAS["profissional"])


# ───────────────────────── blocos ─────────────────────────
_ALIAS = {
    "h1": "h1", "titulo1": "h1", "secao": "h1", "heading": "h1", "heading1": "h1", "capitulo": "h1",
    "h2": "h2", "titulo2": "h2", "subtitulo": "h2", "heading2": "h2", "subsecao": "h2",
    "h3": "h3", "titulo3": "h3", "heading3": "h3",
    "p": "p", "paragrafo": "p", "texto": "p", "text": "p", "paragraph": "p",
    "ul": "ul", "lista": "ul", "bullets": "ul", "itens": "ul", "list": "ul", "marcadores": "ul",
    "ol": "ol", "numerada": "ol", "lista_numerada": "ol", "passos": "ol",
    "tabela": "tabela", "table": "tabela",
    "destaque": "destaque", "callout": "destaque", "nota": "destaque", "aviso": "destaque", "importante": "destaque", "dica": "destaque",
    "citacao": "citacao", "quote": "citacao", "citação": "citacao",
    "codigo": "codigo", "code": "codigo", "código": "codigo",
    "imagem": "imagem", "image": "imagem", "figura": "imagem",
    "sep": "sep", "hr": "sep", "linha": "sep", "separador": "sep",
    "quebra": "quebra", "pagebreak": "quebra", "nova_pagina": "quebra",
}


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def normalizar_blocos(brutos) -> list:
    """Aceita o que o modelo mandar (chaves variadas) e devolve blocos canônicos."""
    out = []
    for b in brutos or []:
        if isinstance(b, str):
            out.append({"t": "p", "x": b.strip()})
            continue
        if not isinstance(b, dict):
            continue
        t = _ALIAS.get(re.sub(r"[^a-z0-9_çã]", "", _s(b.get("t") or b.get("tipo") or b.get("type")).lower()), "p")
        x = _s(b.get("x") or b.get("texto") or b.get("text") or b.get("conteudo") or b.get("titulo"))
        nb = {"t": t, "x": x}
        if t in ("ul", "ol"):
            it = b.get("itens") or b.get("items") or b.get("lista") or ([x] if x else [])
            nb["itens"] = _itens(it)
            if not nb["itens"]:
                continue
        elif t == "tabela":
            cab = [_s(c) for c in (b.get("cab") or b.get("cabecalho") or b.get("colunas") or b.get("header") or [])]
            linhas = [[_s(c) for c in (r if isinstance(r, (list, tuple)) else [r])] for r in (b.get("linhas") or b.get("rows") or [])]
            if not cab and linhas:
                cab, linhas = linhas[0], linhas[1:]
            n = max([len(cab)] + [len(r) for r in linhas] or [0])
            if not n:
                continue
            nb.update(cab=(cab + [""] * n)[:n], linhas=[(r + [""] * n)[:n] for r in linhas], legenda=_s(b.get("legenda")))
        elif t == "destaque":
            nb["rotulo"] = _s(b.get("rotulo") or b.get("label") or ("Dica" if _s(b.get("t")).lower() == "dica" else "Importante"))
        elif t == "citacao":
            nb["autor"] = _s(b.get("autor") or b.get("author"))
        elif t == "codigo":
            nb["lang"] = _s(b.get("lang") or b.get("linguagem"))
            nb["x"] = str(b.get("x") or b.get("texto") or b.get("codigo") or "").rstrip("\n")
        elif t == "imagem":
            nb.update(caminho=_s(b.get("caminho") or b.get("path")), legenda=_s(b.get("legenda")))
        elif t in ("h1", "h2", "h3", "p", "destaque", "citacao") and not x:
            continue
        out.append(nb)
    return out


def _itens(it) -> list:
    res = []
    for e in it if isinstance(it, (list, tuple)) else [it]:
        if isinstance(e, (list, tuple)) and e and isinstance(e[0], str) and len(e) == 2 and isinstance(e[1], (list, tuple)):
            res.append((_s(e[0]), [_s(s) for s in e[1]]))
        elif isinstance(e, dict):
            res.append((_s(e.get("x") or e.get("texto")), [_s(s) for s in (e.get("sub") or [])]))
        elif _s(e):
            res.append((_s(e), []))
    return res


_INLINE = re.compile(r"(\*\*.+?\*\*|`.+?`|(?<!\*)\*[^*\s][^*]*?\*(?!\*))")


def inline(texto: str) -> list:
    """'a **b** *c* `d`' -> [('a ',''), ('b','b'), (' ',''), ('c','i'), (' ',''), ('d','c')]"""
    partes, pos = [], 0
    for m in _INLINE.finditer(texto):
        if m.start() > pos:
            partes.append((texto[pos:m.start()], ""))
        tok = m.group(0)
        if tok.startswith("**"):
            partes.append((tok[2:-2], "b"))
        elif tok.startswith("`"):
            partes.append((tok[1:-1], "c"))
        else:
            partes.append((tok[1:-1], "i"))
        pos = m.end()
    if pos < len(texto):
        partes.append((texto[pos:], ""))
    return partes or [("", "")]


def plano(texto: str) -> str:
    """Remove os marcadores **negrito** *itálico* `código` (para formatos sem estilo inline, como células do Excel)."""
    return "".join(p for p, _ in inline(texto))


def _dividir_texto(texto: str, tam: float, largura_in: float, max_h: float) -> list:
    """Quebra um texto grande em pedaços que cabem num slide (por frase; se preciso, por palavra)."""
    def alt(t):
        return _linhas_estimadas(t, tam, largura_in) * tam * 1.35 / 72 + 0.25
    if alt(texto) <= max_h:
        return [texto]
    unidades = re.split(r"(?<=[.!?])\s+|\n", texto) if "\n" in texto or ". " in texto else texto.split(" ")
    sep = "\n" if "\n" in texto and ". " not in texto else " "
    partes, cur = [], ""
    for u in unidades:
        t = (cur + sep + u).strip() if cur else u
        if cur and alt(t) > max_h:
            partes.append(cur)
            cur = u
        else:
            cur = t
    if cur:
        partes.append(cur)
    return partes


def _hoje() -> str:
    m = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
    d = date.today()
    return f"{d.day} de {m[d.month - 1]} de {d.year}"


def _pesos(cab: list, linhas: list) -> list:
    n = len(cab)
    w = []
    for j in range(n):
        m = max([len(cab[j])] + [len(r[j]) for r in linhas] or [0])
        w.append(min(max(m, 6), 42))
    t = sum(w) or 1
    return [x / t for x in w]


def _rgb(hexa: str):
    from docx.shared import RGBColor
    return RGBColor.from_string(hexa.upper())


# ═════════════════════════ DOCX ═════════════════════════
def _fonte_estilo(style, nome, tam, bold=None, italic=None, cor=None):
    from docx.oxml.ns import qn
    from docx.shared import Pt
    f = style.font
    f.name, f.size = nome, Pt(tam)
    if bold is not None:
        f.bold = bold
    if italic is not None:
        f.italic = italic
    if cor:
        f.color.rgb = _rgb(cor)
    rpr = style.element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        from docx.oxml import OxmlElement
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(a), nome)
    for a in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
        if rf.get(qn(a)) is not None:
            del rf.attrib[qn(a)]


def _par_fmt(style, antes=0, depois=6, linha=1.15, keep=False, esq=None, primeira=None):
    from docx.shared import Pt, Cm
    pf = style.paragraph_format
    pf.space_before, pf.space_after, pf.line_spacing = Pt(antes), Pt(depois), linha
    if keep:
        pf.keep_with_next = True
    if esq is not None:
        pf.left_indent = Cm(esq)
    if primeira is not None:
        pf.first_line_indent = Cm(primeira)


def _borda_par(p_or_style_el, lado, cor, sz=12, espaco=4):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    ppr = p_or_style_el.get_or_add_pPr()
    bd = ppr.find(qn("w:pBdr"))
    if bd is None:
        bd = OxmlElement("w:pBdr")
        ppr.append(bd)
    e = OxmlElement(f"w:{lado}")
    e.set(qn("w:val"), "single"); e.set(qn("w:sz"), str(sz)); e.set(qn("w:space"), str(espaco)); e.set(qn("w:color"), cor)
    bd.append(e)


def _sombra(el_pr, fill):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), fill)
    el_pr.append(shd)


def estilos_docx(doc, tm: dict) -> None:
    """Define TODOS os estilos do documento a partir dos tokens. Texto novo só usa estes estilos."""
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    st = doc.styles
    F = tm["fonte"]
    _fonte_estilo(st["Normal"], F, TAM["corpo"], cor=tm["texto"]); _par_fmt(st["Normal"], 0, 6, 1.15)
    _fonte_estilo(st["Title"], F, TAM["titulo"], True, False, tm["cor"]); _par_fmt(st["Title"], 0, 4, 1.0)
    _borda_par(st["Title"].element, "bottom", tm["acento"], 18, 6)
    _fonte_estilo(st["Subtitle"], F, TAM["subtitulo"], False, False, tm["cinza"]); _par_fmt(st["Subtitle"], 4, 10, 1.1)
    for nome, tam, cor, antes, depois in (("Heading 1", TAM["h1"], tm["cor"], 20, 6), ("Heading 2", TAM["h2"], tm["acento"], 14, 4),
                                          ("Heading 3", TAM["h3"], tm["texto"], 10, 3)):
        _fonte_estilo(st[nome], F, tam, True, False, cor); _par_fmt(st[nome], antes, depois, 1.1, keep=True)
    for nome in ("List Bullet", "List Bullet 2"):
        _fonte_estilo(st[nome], F, TAM["corpo"], cor=tm["texto"]); _par_fmt(st[nome], 0, 3, 1.15)
    _fonte_estilo(st["Caption"], F, TAM["legenda"], False, True, tm["cinza"]); _par_fmt(st["Caption"], 3, 10, 1.0)
    st["Caption"].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _fonte_estilo(st["Quote"], F, TAM["corpo"], False, True, tm["cinza"]); _par_fmt(st["Quote"], 6, 8, 1.15, esq=1.0)
    _borda_par(st["Quote"].element, "left", tm["acento"], 18, 10)

    estilos_jarvis(doc, tm)


def estilos_jarvis(doc, tm: dict, fonte: str | None = None, corpo: float | None = None) -> None:
    """Cria (se faltarem) os estilos próprios usados por tabelas, listas numeradas, código e metadados."""
    from docx.enum.style import WD_STYLE_TYPE
    st = doc.styles
    F = fonte or tm["fonte"]
    C = corpo or TAM["corpo"]

    def novo(nome):
        try:
            return st[nome], False
        except KeyError:
            return st.add_style(nome, WD_STYLE_TYPE.PARAGRAPH), True
    s, nv = novo("Jarvis Numerada")
    if nv:
        s.base_style = st["Normal"]; _fonte_estilo(s, F, C, cor=tm["texto"]); _par_fmt(s, 0, 3, 1.15, esq=0.9, primeira=-0.6)
    s, nv = novo("Jarvis Tabela")
    if nv:
        s.base_style = st["Normal"]; _fonte_estilo(s, F, min(C, TAM["tabela"]), cor=tm["texto"]); _par_fmt(s, 0, 0, 1.05)
    s, nv = novo("Jarvis Codigo")
    if nv:
        s.base_style = st["Normal"]; _fonte_estilo(s, CODIGO_FONTE, TAM["codigo"], cor=tm["texto"]); _par_fmt(s, 6, 6, 1.0, esq=0.3)
        _sombra(s.element.get_or_add_pPr(), tm["zebra"])
    s, nv = novo("Jarvis Meta")
    if nv:
        s.base_style = st["Normal"]; _fonte_estilo(s, F, TAM["legenda"], cor=tm["cinza"]); _par_fmt(s, 0, 14, 1.0)
    for nome in ("List Bullet", "List Bullet 2", "Caption", "Quote"):
        try:
            st[nome]
        except KeyError:
            n = st.add_style(nome, WD_STYLE_TYPE.PARAGRAPH); n.base_style = st["Normal"]


def _runs(par, texto: str, tm: dict, base_bold=False, cor=None):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    for pedaco, marca in inline(texto):
        r = par.add_run(pedaco)
        if marca == "b" or base_bold:
            r.bold = True
        if marca == "i":
            r.italic = True
        if marca == "c":
            r.font.name = CODIGO_FONTE
            rpr = r._r.get_or_add_rPr()
            rf = rpr.find(qn("w:rFonts"))
            for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
                rf.set(qn(a), CODIGO_FONTE)
            _sombra(rpr, tm["suave"])
        if cor:
            r.font.color.rgb = _rgb(cor)


def _tabela_docx(doc, b: dict, tm: dict, largura_cm: float):
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm
    cab, linhas = b["cab"], b["linhas"]
    t = doc.add_table(rows=1 + len(linhas), cols=len(cab))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    tblPr = t._tbl.tblPr
    bd = OxmlElement("w:tblBorders")
    for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{lado}")
        e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "4"); e.set(qn("w:space"), "0"); e.set(qn("w:color"), tm["borda"])
        bd.append(e)
    tblPr.append(bd)
    mar = OxmlElement("w:tblCellMar")
    for lado, v in (("top", 70), ("left", 110), ("bottom", 70), ("right", 110)):
        e = OxmlElement(f"w:{lado}")
        e.set(qn("w:w"), str(v)); e.set(qn("w:type"), "dxa")
        mar.append(e)
    tblPr.append(mar)
    pesos = _pesos(cab, linhas)
    for i, linha in enumerate([cab] + linhas):
        row = t.rows[i]
        trPr = row._tr.get_or_add_trPr()
        cs = OxmlElement("w:cantSplit"); trPr.append(cs)
        if i == 0:
            th = OxmlElement("w:tblHeader"); trPr.append(th)
        for j, txt in enumerate(linha):
            c = row.cells[j]
            c.width = Cm(largura_cm * pesos[j])
            tcPr = c._tc.get_or_add_tcPr()
            if i == 0:
                _sombra(tcPr, tm["cor"])
            elif i % 2 == 0:
                _sombra(tcPr, tm["zebra"])
            p = c.paragraphs[0]
            p.style = doc.styles["Jarvis Tabela"]
            _runs(p, txt, tm, base_bold=(i == 0), cor=("FFFFFF" if i == 0 else None))
    if b.get("legenda"):
        doc.add_paragraph(b["legenda"], style="Caption")
    else:
        doc.add_paragraph().paragraph_format.space_after = 0
    return t


def _destaque_docx(doc, b: dict, tm: dict, largura_cm: float):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm
    t = doc.add_table(rows=1, cols=1)
    t.autofit = False
    c = t.rows[0].cells[0]
    c.width = Cm(largura_cm)
    tcPr = c._tc.get_or_add_tcPr()
    _sombra(tcPr, tm["suave"])
    bd = OxmlElement("w:tcBorders")
    e = OxmlElement("w:left")
    e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "30"); e.set(qn("w:space"), "0"); e.set(qn("w:color"), tm["acento"])
    bd.append(e)
    tcPr.append(bd)
    mar = OxmlElement("w:tcMar")
    for lado, v in (("top", 110), ("left", 200), ("bottom", 110), ("right", 160)):
        m = OxmlElement(f"w:{lado}")
        m.set(qn("w:w"), str(v)); m.set(qn("w:type"), "dxa")
        mar.append(m)
    tcPr.append(mar)
    p = c.paragraphs[0]
    p.paragraph_format.space_after = 0
    r = p.add_run(b.get("rotulo", "Importante") + "  ")
    r.bold = True
    r.font.color.rgb = _rgb(tm["acento"])
    _runs(p, b["x"], tm)
    doc.add_paragraph().paragraph_format.space_after = 0


def _campo(par, instr: str):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    r = par.add_run()
    for tipo, txt in (("begin", None), (None, instr), ("end", None)):
        if tipo:
            f = OxmlElement("w:fldChar"); f.set(qn("w:fldCharType"), tipo); r._r.append(f)
        else:
            it = OxmlElement("w:instrText"); it.set(qn("xml:space"), "preserve"); it.text = txt; r._r.append(it)


def blocos_docx(doc, blocos: list, tm: dict, largura: float) -> None:
    """Desenha os blocos no FIM do documento usando só os estilos do design system."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm
    for b in blocos:
        t = b["t"]
        if t in ("h1", "h2", "h3"):
            doc.add_paragraph(b["x"], style={"h1": "Heading 1", "h2": "Heading 2", "h3": "Heading 3"}[t])
        elif t == "p":
            _runs(doc.add_paragraph(style="Normal"), b["x"], tm)
        elif t == "ul":
            for item, subs in b["itens"]:
                _runs(doc.add_paragraph(style="List Bullet"), item, tm)
                for sub in subs:
                    _runs(doc.add_paragraph(style="List Bullet 2"), sub, tm)
            doc.paragraphs[-1].paragraph_format.space_after = 8
        elif t == "ol":
            for n, (item, subs) in enumerate(b["itens"], 1):
                p = doc.add_paragraph(style="Jarvis Numerada")
                p.paragraph_format.tab_stops.add_tab_stop(Cm(0.9))
                p.add_run(f"{n}.\t").bold = True
                _runs(p, item, tm)
                for sub in subs:
                    _runs(doc.add_paragraph(style="List Bullet 2"), sub, tm)
            doc.paragraphs[-1].paragraph_format.space_after = 8
        elif t == "tabela":
            _tabela_docx(doc, b, tm, largura)
        elif t == "destaque":
            _destaque_docx(doc, b, tm, largura)
        elif t == "citacao":
            p = doc.add_paragraph(style="Quote")
            _runs(p, b["x"], tm)
            if b.get("autor"):
                p.add_run("  — " + b["autor"]).italic = False
        elif t == "codigo":
            for linha in (b["x"] or " ").split("\n"):
                p = doc.add_paragraph(style="Jarvis Codigo")
                p.paragraph_format.space_before = p.paragraph_format.space_after = 0
                p.add_run(linha if linha else " ")
            doc.add_paragraph().paragraph_format.space_after = 0
        elif t == "imagem" and b.get("caminho") and Path(b["caminho"]).exists():
            doc.add_picture(b["caminho"], width=Cm(min(largura, 15)))
            doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
            if b.get("legenda"):
                doc.add_paragraph(b["legenda"], style="Caption")
        elif t == "sep":
            p = doc.add_paragraph()
            _borda_par(p._p, "bottom", tm["borda"], 6, 1)
        elif t == "quebra":
            doc.add_page_break()


def render_docx(meta: dict, blocos: list, caminho: str) -> dict:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm
    tm = tema(meta.get("tema"))
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.4)
    sec.top_margin, sec.bottom_margin = Cm(2.3), Cm(2.2)
    largura = 21.0 - 4.8
    estilos_docx(doc, tm)
    titulo = meta.get("titulo") or "Documento"
    doc.core_properties.title, doc.core_properties.author = titulo, meta.get("autor") or "Jarvis"
    doc.add_paragraph(titulo, style="Title")
    if meta.get("subtitulo"):
        doc.add_paragraph(meta["subtitulo"], style="Subtitle")
    linha_meta = " • ".join(x for x in (meta.get("autor"), meta.get("data") or _hoje()) if x)
    doc.add_paragraph(linha_meta, style="Jarvis Meta")
    heads = [b for b in blocos if b["t"] in ("h1", "h2")]
    if meta.get("sumario") and len(heads) >= 4:
        doc.add_paragraph("Sumário", style="Heading 1")
        for h in heads:
            p = doc.add_paragraph(style="Normal")
            p.paragraph_format.left_indent = Cm(0.0 if h["t"] == "h1" else 0.8)
            p.paragraph_format.space_after = 2
            _runs(p, h["x"], tm, base_bold=(h["t"] == "h1"))
        doc.add_page_break()
    blocos_docx(doc, blocos, tm, largura)
    # cabeçalho e rodapé
    sec.different_first_page_header_footer = True
    hp = sec.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    hp.style = doc.styles["Jarvis Meta"]
    hp.add_run(titulo)
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fp.style = doc.styles["Jarvis Meta"]
    fp.add_run("Página ")
    _campo(fp, "PAGE")
    fp.add_run(" de ")
    _campo(fp, "NUMPAGES")
    ffp = sec.first_page_footer.paragraphs[0]
    ffp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    ffp.style = doc.styles["Jarvis Meta"]
    ffp.add_run("Página ")
    _campo(ffp, "PAGE")
    doc.save(caminho)
    return auditar_docx(caminho)


def auditar_docx(caminho) -> dict:
    """Quais tamanhos de letra realmente aparecem no arquivo (para provar que está consistente)."""
    from docx import Document
    return auditar_doc(Document(caminho))


def auditar_doc(doc) -> dict:
    tam = {}

    def tamanho_de(p, r):
        if r.font.size:
            return r.font.size.pt
        for st in (p.style, getattr(p.style, "base_style", None), doc.styles["Normal"]):
            if st is not None and st.font.size:
                return st.font.size.pt
        return None
    todos = list(doc.paragraphs)
    for t in doc.tables:
        for row in t.rows:
            for c in row.cells:
                todos.extend(c.paragraphs)
    explicitos = 0
    for p in todos:
        for r in p.runs:
            if not r.text.strip():
                continue
            if r.font.size:
                explicitos += 1
            s = tamanho_de(p, r)
            tam[s] = tam.get(s, 0) + len(r.text)
    return {"tamanhos": dict(sorted(tam.items(), key=lambda x: -(x[0] or 0))), "tamanhos_soltos": explicitos,
            "paragrafos": len(doc.paragraphs), "tabelas": len(doc.tables)}


# ═════════════════════════ PDF ═════════════════════════
def _md_pdf(texto: str, tm: dict) -> str:
    out = []
    for pedaco, marca in inline(texto):
        e = _html.escape(pedaco)
        if marca == "b":
            e = f"<b>{e}</b>"
        elif marca == "i":
            e = f"<i>{e}</i>"
        elif marca == "c":
            e = f'<font face="Courier" backColor="#{tm["suave"]}">{e}</font>'
        out.append(e)
    return "".join(out)


def render_pdf(meta: dict, blocos: list, caminho: str) -> dict:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (CondPageBreak, HRFlowable, Image, KeepTogether, PageBreak, Paragraph, Preformatted,
                                    SimpleDocTemplate, Spacer, Table, TableStyle)
    tm = tema(meta.get("tema"))
    C = lambda h: colors.HexColor("#" + h)
    base = tm["pdf"]
    bold = {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold"}[base]
    ital = {"Helvetica": "Helvetica-Oblique", "Times-Roman": "Times-Italic"}[base]
    mk = lambda n, **k: ParagraphStyle(n, **k)
    S = {
        "titulo": mk("t", fontName=bold, fontSize=TAM["titulo"], leading=TAM["titulo"] * 1.15, textColor=C(tm["cor"]), spaceAfter=4),
        "sub": mk("s", fontName=base, fontSize=TAM["subtitulo"], leading=TAM["subtitulo"] * 1.3, textColor=C(tm["cinza"]), spaceAfter=6),
        "meta": mk("m", fontName=base, fontSize=TAM["legenda"], leading=12, textColor=C(tm["cinza"]), spaceAfter=14),
        "h1": mk("h1", fontName=bold, fontSize=TAM["h1"], leading=TAM["h1"] * 1.2, textColor=C(tm["cor"]), spaceBefore=18, spaceAfter=6, keepWithNext=1),
        "h2": mk("h2", fontName=bold, fontSize=TAM["h2"], leading=TAM["h2"] * 1.2, textColor=C(tm["acento"]), spaceBefore=12, spaceAfter=4, keepWithNext=1),
        "h3": mk("h3", fontName=bold, fontSize=TAM["h3"], leading=TAM["h3"] * 1.2, textColor=C(tm["texto"]), spaceBefore=9, spaceAfter=3, keepWithNext=1),
        "p": mk("p", fontName=base, fontSize=TAM["corpo"], leading=TAM["corpo"] * 1.45, textColor=C(tm["texto"]), spaceAfter=6),
        "li": mk("li", fontName=base, fontSize=TAM["corpo"], leading=TAM["corpo"] * 1.4, textColor=C(tm["texto"]), leftIndent=18, bulletIndent=6, spaceAfter=3),
        "li2": mk("li2", fontName=base, fontSize=TAM["corpo"], leading=TAM["corpo"] * 1.4, textColor=C(tm["texto"]), leftIndent=34, bulletIndent=22, spaceAfter=2),
        "tab": mk("tb", fontName=base, fontSize=TAM["tabela"], leading=TAM["tabela"] * 1.3, textColor=C(tm["texto"])),
        "tabh": mk("th", fontName=bold, fontSize=TAM["tabela"], leading=TAM["tabela"] * 1.3, textColor=colors.white),
        "leg": mk("lg", fontName=ital, fontSize=TAM["legenda"], leading=12, textColor=C(tm["cinza"]), alignment=1, spaceBefore=3, spaceAfter=10),
        "cit": mk("q", fontName=ital, fontSize=TAM["corpo"], leading=TAM["corpo"] * 1.45, textColor=C(tm["cinza"]), leftIndent=14, spaceBefore=4, spaceAfter=8),
        "cod": mk("c", fontName="Courier", fontSize=TAM["codigo"], leading=TAM["codigo"] * 1.3, textColor=C(tm["texto"]), backColor=C(tm["zebra"]),
                  borderPadding=6, leftIndent=6, spaceBefore=4, spaceAfter=10),
        "dest": mk("d", fontName=base, fontSize=TAM["corpo"], leading=TAM["corpo"] * 1.45, textColor=C(tm["texto"])),
    }
    larg = A4[0] - 4.8 * cm
    titulo = meta.get("titulo") or "Documento"

    def pagina(c, d):
        c.saveState()
        c.setFont(base, TAM["legenda"]); c.setFillColor(C(tm["cinza"]))
        if d.page > 1:
            c.drawRightString(A4[0] - 2.4 * cm, A4[1] - 1.4 * cm, titulo[:80])
        c.drawCentredString(A4[0] / 2, 1.2 * cm, f"Página {d.page}")
        c.restoreState()
    fl = [Paragraph(_html.escape(titulo), S["titulo"]),
          HRFlowable(width="100%", thickness=2, color=C(tm["acento"]), spaceAfter=6)]
    if meta.get("subtitulo"):
        fl.append(Paragraph(_html.escape(meta["subtitulo"]), S["sub"]))
    fl.append(Paragraph(_html.escape(" • ".join(x for x in (meta.get("autor"), meta.get("data") or _hoje()) if x)), S["meta"]))
    for b in blocos:
        t = b["t"]
        if t in ("h1", "h2", "h3", "p"):
            fl.append(Paragraph(_md_pdf(b["x"], tm), S[t]))
        elif t in ("ul", "ol"):
            for n, (item, subs) in enumerate(b["itens"], 1):
                fl.append(Paragraph(_md_pdf(item, tm), S["li"], bulletText="•" if t == "ul" else f"{n}."))
                for sub in subs:
                    fl.append(Paragraph(_md_pdf(sub, tm), S["li2"], bulletText="–"))
            fl.append(Spacer(1, 4))
        elif t == "tabela":
            dados = [[Paragraph(_md_pdf(c, tm), S["tabh"]) for c in b["cab"]]] + \
                    [[Paragraph(_md_pdf(c, tm), S["tab"]) for c in r] for r in b["linhas"]]
            tb = Table(dados, colWidths=[larg * p for p in _pesos(b["cab"], b["linhas"])], repeatRows=1)
            est = [("BACKGROUND", (0, 0), (-1, 0), C(tm["cor"])), ("GRID", (0, 0), (-1, -1), 0.5, C(tm["borda"])),
                   ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                   ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7)]
            for i in range(2, len(dados), 2):
                est.append(("BACKGROUND", (0, i), (-1, i), C(tm["zebra"])))
            tb.setStyle(TableStyle(est))
            if fl and isinstance(fl[-1], Paragraph) and fl[-1].style.name in ("h1", "h2", "h3"):
                cab_ant = fl.pop()                                  # título nunca fica sozinho no fim da página
                fl.append(KeepTogether([cab_ant, tb]) if len(dados) < 14 else KeepTogether([cab_ant, Spacer(1, 1)]))
                if len(dados) >= 14:
                    fl.insert(len(fl) - 1, CondPageBreak(5 * cm))
                    fl.append(tb)
            else:
                fl.append(KeepTogether([tb]) if len(dados) < 14 else tb)
            fl.append(Paragraph(_html.escape(b["legenda"]), S["leg"]) if b.get("legenda") else Spacer(1, 10))
        elif t == "destaque":
            cx = Table([[Paragraph(f'<font color="#{tm["acento"]}"><b>{_html.escape(b["rotulo"])}</b></font>&nbsp;&nbsp;{_md_pdf(b["x"], tm)}', S["dest"])]],
                       colWidths=[larg])
            cx.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), C(tm["suave"])), ("LINEBEFORE", (0, 0), (0, -1), 3, C(tm["acento"])),
                                    ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
                                    ("LEFTPADDING", (0, 0), (-1, -1), 12), ("RIGHTPADDING", (0, 0), (-1, -1), 10)]))
            fl += [cx, Spacer(1, 10)]
        elif t == "citacao":
            fl.append(Paragraph(_md_pdf(b["x"], tm) + (f" — {_html.escape(b['autor'])}" if b.get("autor") else ""), S["cit"]))
        elif t == "codigo":
            fl.append(Preformatted(b["x"], S["cod"]))
        elif t == "imagem" and b.get("caminho") and Path(b["caminho"]).exists():
            from reportlab.lib.utils import ImageReader
            iw, ih = ImageReader(b["caminho"]).getSize()
            w = min(larg, 15 * cm)
            fl.append(Image(b["caminho"], width=w, height=w * ih / iw))
            if b.get("legenda"):
                fl.append(Paragraph(_html.escape(b["legenda"]), S["leg"]))
        elif t == "sep":
            fl.append(HRFlowable(width="100%", thickness=0.6, color=C(tm["borda"]), spaceBefore=6, spaceAfter=6))
        elif t == "quebra":
            fl.append(PageBreak())
    SimpleDocTemplate(caminho, pagesize=A4, leftMargin=2.4 * cm, rightMargin=2.4 * cm, topMargin=2.2 * cm, bottomMargin=2.0 * cm,
                      title=titulo, author=meta.get("autor") or "Jarvis").build(fl, onFirstPage=pagina, onLaterPages=pagina)
    return {"formato": "pdf"}


# ═════════════════════════ PPTX ═════════════════════════
PPT = {"titulo": 40, "subtitulo": 20, "slide_titulo": 32, "corpo": 20, "sub": 18, "tabela": 14, "destaque": 20, "rodape": 12}


def _linhas_estimadas(texto: str, tam: float, largura_in: float) -> int:
    cpl = max(10, int(largura_in * 72 / (tam * 0.5)))
    return sum(max(1, -(-len(l) // cpl)) for l in (texto or " ").split("\n"))


def render_pptx(meta: dict, blocos: list, caminho: str) -> dict:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.ns import qn
    from pptx.util import Emu, Inches, Pt
    tm = tema(meta.get("tema"))
    RGB = lambda h: RGBColor.from_string(h.upper())
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    vazio = prs.slide_layouts[6]
    F = tm["fonte"]

    def caixa(sl, x, y, w, h, fill=None):
        s = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        s.line.fill.background()
        if fill:
            s.fill.solid(); s.fill.fore_color.rgb = RGB(fill)
        else:
            s.fill.background()
        s.shadow.inherit = False
        return s

    def texto(sl, x, y, w, h, linhas, tam, cor, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, italic=False):
        tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap, tf.vertical_anchor = True, anchor
        tf.margin_left = tf.margin_right = Inches(0.05)
        for i, ln in enumerate(linhas if isinstance(linhas, list) else [linhas]):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = align
            for pedaco, marca in inline(ln):
                r = p.add_run()
                r.text = pedaco
                r.font.size, r.font.name = Pt(tam), (CODIGO_FONTE if marca == "c" else F)
                r.font.bold = bold or marca == "b"
                r.font.italic = italic or marca == "i"
                r.font.color.rgb = RGB(cor)
        return tb

    def marcador(p, nivel):
        pPr = p._p.get_or_add_pPr()
        pPr.set("marL", str(int(Inches(0.35 + 0.4 * nivel)))); pPr.set("indent", str(int(-Inches(0.3))))
        from lxml import etree
        for tag in ("a:buNone", "a:buChar"):
            for e in pPr.findall(qn(tag)):
                pPr.remove(e)
        bu = etree.SubElement(pPr, qn("a:buChar"))
        bu.set("char", "•" if nivel == 0 else "–")

    def bullets(sl, x, y, w, h, itens, ordenada=False, inicio=1):
        tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        primeiro, n = True, inicio - 1
        for item, subs in itens:
            n += 1
            for nivel, tx in [(0, item)] + [(1, s) for s in subs]:
                p = tf.paragraphs[0] if primeiro else tf.add_paragraph()
                primeiro = False
                p.space_after = Pt(8 if nivel == 0 else 4)
                tam = PPT["corpo"] if nivel == 0 else PPT["sub"]
                if ordenada and nivel == 0:
                    tx = f"**{n}.** {tx}"
                else:
                    marcador(p, nivel)
                for pedaco, marca in inline(tx):
                    r = p.add_run()
                    r.text = pedaco
                    r.font.size, r.font.name = Pt(tam), (CODIGO_FONTE if marca == "c" else F)
                    r.font.bold, r.font.italic = marca == "b", marca == "i"
                    r.font.color.rgb = RGB(tm["texto"])
        return tb

    numero = [0]

    def novo_slide(titulo_slide, cont=False):
        sl = prs.slides.add_slide(vazio)
        numero[0] += 1
        caixa(sl, 0, 0, 13.333, 0.18, tm["cor"])
        texto(sl, 0.7, 0.45, 11.9, 0.9, titulo_slide + (" (cont.)" if cont else ""), PPT["slide_titulo"], tm["cor"], bold=True,
              anchor=MSO_ANCHOR.MIDDLE)
        caixa(sl, 0.75, 1.38, 1.4, 0.06, tm["acento"])
        texto(sl, 0.7, 6.95, 9, 0.35, meta.get("titulo", ""), PPT["rodape"], tm["cinza"])
        texto(sl, 11.6, 6.95, 1.1, 0.35, str(numero[0]), PPT["rodape"], tm["cinza"], align=PP_ALIGN.RIGHT)
        return sl

    # capa
    sl = prs.slides.add_slide(vazio)
    numero[0] += 1
    caixa(sl, 0, 0, 13.333, 7.5, tm["cor"])
    caixa(sl, 0.9, 3.55, 2.0, 0.09, tm["acento"])
    texto(sl, 0.85, 1.7, 11.5, 1.8, meta.get("titulo", "Apresentação"), PPT["titulo"], "FFFFFF", bold=True, anchor=MSO_ANCHOR.BOTTOM)
    if meta.get("subtitulo"):
        texto(sl, 0.85, 3.85, 11.5, 0.9, meta["subtitulo"], PPT["subtitulo"], "E5E7EB")
    texto(sl, 0.85, 6.3, 11.5, 0.5, " • ".join(x for x in (meta.get("autor"), meta.get("data") or _hoje()) if x), PPT["rodape"] + 2, "CBD5E1")
    # conteúdo: cada h1/h2 abre um slide
    grupos, atual = [], None
    for b in blocos:
        if b["t"] in ("h1", "h2"):
            atual = {"titulo": b["x"], "blocos": []}
            grupos.append(atual)
        elif b["t"] == "quebra":
            atual = None
        else:
            if atual is None:
                atual = {"titulo": meta.get("titulo", "Conteúdo"), "blocos": []}
                grupos.append(atual)
            atual["blocos"].append(b)
    LIM = 5.15      # altura útil (polegadas) abaixo do título

    def montar(g):
        S = {"sl": novo_slide(g["titulo"]), "u": 0.0}

        def garantir(h):
            if S["u"] > 0 and S["u"] + h > LIM:
                S["sl"], S["u"] = novo_slide(g["titulo"], True), 0.0
        for b in g["blocos"]:
            t = b["t"]
            if t in ("p", "h3", "citacao", "destaque", "codigo"):
                tam = PPT["destaque"] if t == "destaque" else (PPT["tabela"] if t == "codigo" else PPT["corpo"])
                tx = b["x"] + (("  — " + b["autor"]) if t == "citacao" and b.get("autor") else "")
                for trecho in _dividir_texto(tx, tam, 11.4, LIM):
                    h = _linhas_estimadas(trecho, tam, 11.4) * tam * 1.35 / 72 + (0.5 if t in ("destaque", "codigo") else 0.2)
                    garantir(h)
                    y, sl = 1.75 + S["u"], S["sl"]
                    if t == "destaque":
                        caixa(sl, 0.75, y, 11.8, h, tm["suave"]); caixa(sl, 0.75, y, 0.09, h, tm["acento"])
                        texto(sl, 1.0, y, 11.4, h, [f"**{b['rotulo']}**  {trecho}"], tam, tm["texto"], anchor=MSO_ANCHOR.MIDDLE)
                    elif t == "codigo":
                        caixa(sl, 0.75, y, 11.8, h, tm["zebra"])
                        tb = texto(sl, 0.9, y + 0.1, 11.5, h, trecho.split("\n"), tam, tm["texto"])
                        for p in tb.text_frame.paragraphs:
                            for r in p.runs:
                                r.font.name = CODIGO_FONTE
                    else:
                        texto(sl, 0.75, y, 11.8, h, trecho, PPT["sub"] + 2 if t == "h3" else tam, tm["acento"] if t == "h3" else tm["texto"],
                              bold=(t == "h3"), italic=(t == "citacao"))
                    S["u"] += h + 0.15
            elif t in ("ul", "ol"):
                cur, cur_h, n0 = [], 0.0, 1
                for k, (item, subs) in enumerate(b["itens"], 1):
                    hi = (_linhas_estimadas(item, PPT["corpo"], 11.0) * PPT["corpo"] * 1.3 / 72 + 0.16 +
                          sum(_linhas_estimadas(x, PPT["sub"], 10.6) * PPT["sub"] * 1.3 / 72 + 0.09 for x in subs))
                    if S["u"] + cur_h + hi > LIM and (cur or S["u"] > 0):
                        if cur:
                            bullets(S["sl"], 0.75, 1.75 + S["u"], 11.8, cur_h + 0.2, cur, ordenada=(t == "ol"), inicio=n0)
                        S["sl"], S["u"] = novo_slide(g["titulo"], True), 0.0
                        cur, cur_h, n0 = [], 0.0, k
                    if not cur:
                        n0 = k
                    cur.append((item, subs)); cur_h += hi
                if cur:
                    bullets(S["sl"], 0.75, 1.75 + S["u"], 11.8, cur_h + 0.2, cur, ordenada=(t == "ol"), inicio=n0)
                    S["u"] += cur_h + 0.25
            elif t == "tabela":
                linhas, ini = b["linhas"], 0
                while True:
                    cabem = int((LIM - S["u"]) / 0.44) - 1
                    if cabem < 3 and S["u"] > 0:
                        S["sl"], S["u"] = novo_slide(g["titulo"], True), 0.0
                        cabem = int(LIM / 0.44) - 1
                    fatia = linhas[ini:ini + max(cabem, 3)]
                    h = 0.44 * (len(fatia) + 1)
                    gt = S["sl"].shapes.add_table(len(fatia) + 1, len(b["cab"]), Inches(0.75), Inches(1.75 + S["u"]), Inches(11.8), Inches(h))
                    tbl = gt.table
                    for j, p in enumerate(_pesos(b["cab"], linhas)):
                        tbl.columns[j].width = Inches(11.8 * p)
                    for i, ln in enumerate([b["cab"]] + fatia):
                        tbl.rows[i].height = Inches(0.44)
                        for j, cel in enumerate(ln):
                            c = tbl.cell(i, j)
                            c.fill.solid()
                            c.fill.fore_color.rgb = RGB(tm["cor"] if i == 0 else (tm["zebra"] if i % 2 == 0 else "FFFFFF"))
                            c.vertical_anchor = MSO_ANCHOR.MIDDLE
                            tf = c.text_frame
                            tf.paragraphs[0].text = ""
                            for pedaco, marca in inline(cel):
                                r = tf.paragraphs[0].add_run()
                                r.text = pedaco
                                r.font.size, r.font.name = Pt(PPT["tabela"]), F
                                r.font.bold = (i == 0) or marca == "b"
                                r.font.color.rgb = RGB("FFFFFF" if i == 0 else tm["texto"])
                    S["u"] += h + 0.2
                    ini += len(fatia)
                    if ini >= len(linhas):
                        break
                    S["sl"], S["u"] = novo_slide(g["titulo"], True), 0.0
            elif t == "imagem" and b.get("caminho") and Path(b["caminho"]).exists():
                from PIL import Image as PI
                iw, ih = PI.open(b["caminho"]).size
                h_max = max(2.0, LIM - S["u"] - 0.4)
                if h_max < 2.2 and S["u"] > 0:
                    S["sl"], S["u"] = novo_slide(g["titulo"], True), 0.0
                    h_max = LIM - 0.4
                w, h = min(11.0, h_max * iw / ih), min(h_max, 11.0 * ih / iw)
                S["sl"].shapes.add_picture(b["caminho"], Inches(0.75 + (11.8 - w) / 2), Inches(1.75 + S["u"]), Inches(w), Inches(h))
                S["u"] += h + 0.15
                if b.get("legenda"):
                    texto(S["sl"], 0.75, 1.75 + S["u"], 11.8, 0.4, b["legenda"], PPT["rodape"], tm["cinza"], align=PP_ALIGN.CENTER, italic=True)
                    S["u"] += 0.4
    for g in grupos:
        if g["blocos"]:                                  # título sem conteúdo (ex.: h1 seguido de h2) não vira slide vazio
            montar(g)
    prs.save(caminho)
    return {"slides": len(prs.slides)}


def _fatiar(itens: list, limite_in: float) -> list:
    """Divide uma lista longa em partes que cabem num slide (aprox. 6 itens)."""
    n = 6
    partes = [itens[i:i + n] for i in range(0, len(itens), n)] or [itens]
    return partes


# ═════════════════════════ XLSX ═════════════════════════
_NUM = re.compile(r"^-?\s*(R\$|US\$|\$|€)?\s*-?\d{1,3}(\.\d{3})*(,\d+)?\s*%?$|^-?\d+([.,]\d+)?\s*%?$")


def _converter(valor: str):
    """'R$ 1.234,50' -> (1234.5,'R$ #,##0.00'); '12%' -> (0.12,'0%'); '05/11/2026' -> data; senão texto."""
    v = valor.strip()
    if not v:
        return None, None
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", v)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))), "dd/mm/yyyy"
        except ValueError:
            return v, None
    if _NUM.match(v):
        moeda = re.match(r"^-?\s*(R\$|US\$|\$|€)", v)
        pct = v.endswith("%")
        n = re.sub(r"[^\d,.\-]", "", v)
        if "," in n:
            n = n.replace(".", "").replace(",", ".")
        elif n.count(".") > 1:
            n = n.replace(".", "")
        try:
            f = float(n)
        except ValueError:
            return v, None
        if pct:
            return f / 100, "0.0%" if "." in n else "0%"
        if moeda:
            return f, '"R$" #,##0.00' if moeda.group(1) == "R$" else "#,##0.00"
        if re.fullmatch(r"-?\d+", n):
            return int(f), "0"
        return f, "#,##0.00"
    return v, None


def render_xlsx(meta: dict, blocos: list, caminho: str) -> dict:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    tm = tema(meta.get("tema"))
    F = tm["fonte"]
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "Resumo"
    ws0["A1"] = plano(meta.get("titulo", "Planilha"))
    ws0["A1"].font = Font(name=F, size=TAM["titulo"] - 8, bold=True, color=tm["cor"])
    ws0["A2"] = meta.get("subtitulo") or ""
    ws0["A2"].font = Font(name=F, size=TAM["subtitulo"] - 2, color=tm["cinza"])
    ws0["A3"] = " • ".join(x for x in (meta.get("autor"), meta.get("data") or _hoje()) if x)
    ws0["A3"].font = Font(name=F, size=TAM["legenda"] + 1, color=tm["cinza"])
    r0, ultimo_titulo, nomes = 5, "", {"Resumo"}
    lado = Side(style="thin", color=tm["borda"])
    for b in blocos:
        t = b["t"]
        if t in ("h1", "h2", "h3"):
            ultimo_titulo = b["x"]
            ws0.cell(r0, 1, plano(b["x"])).font = Font(name=F, size=TAM["h2"], bold=True, color=tm["cor"])
            r0 += 1
        elif t in ("p", "destaque", "citacao"):
            c = ws0.cell(r0, 1, plano(b["x"]))
            c.font = Font(name=F, size=TAM["corpo"], color=tm["texto"])
            c.alignment = Alignment(wrap_text=True, vertical="top")
            ws0.row_dimensions[r0].height = max(18, 15.5 * (-(-len(plano(b["x"])) // 95)))
            r0 += 1
        elif t in ("ul", "ol"):
            for n, (item, subs) in enumerate(b["itens"], 1):
                ws0.cell(r0, 1, ("• " if t == "ul" else f"{n}. ") + plano(item)).font = Font(name=F, size=TAM["corpo"], color=tm["texto"])
                r0 += 1
        elif t == "tabela":
            base = re.sub(r"[\\/*?:\[\]]", "", b.get("legenda") or ultimo_titulo or "Dados")[:28] or "Dados"
            nome, k = base, 2
            while nome in nomes:
                nome, k = f"{base[:26]} {k}", k + 1
            nomes.add(nome)
            ws = wb.create_sheet(nome)
            for j, c in enumerate(b["cab"], 1):
                x = ws.cell(1, j, plano(c))
                x.font = Font(name=F, size=TAM["corpo"], bold=True, color="FFFFFF")
                x.fill = PatternFill("solid", fgColor=tm["cor"])
                x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                x.border = Border(left=lado, right=lado, top=lado, bottom=lado)
            ws.row_dimensions[1].height = 24
            for i, linha in enumerate(b["linhas"], 2):
                for j, v in enumerate(linha, 1):
                    val, fmt = _converter(plano(v))
                    x = ws.cell(i, j, val)
                    x.font = Font(name=F, size=TAM["corpo"], color=tm["texto"])
                    x.border = Border(left=lado, right=lado, top=lado, bottom=lado)
                    x.alignment = Alignment(vertical="center", wrap_text=True, horizontal="right" if fmt else "left")
                    if fmt:
                        x.number_format = fmt
                    if i % 2 == 1:
                        x.fill = PatternFill("solid", fgColor=tm["zebra"])
            for j, c in enumerate(b["cab"], 1):
                larg = max([len(str(c))] + [len(str(r[j - 1])) for r in b["linhas"]] or [8])
                ws.column_dimensions[get_column_letter(j)].width = min(max(larg + 3, 10), 48)
            ws.freeze_panes = "A2"
            if b["linhas"]:
                ws.auto_filter.ref = f"A1:{get_column_letter(len(b['cab']))}{len(b['linhas']) + 1}"
            ws.sheet_view.showGridLines = False
            ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
            ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws0.column_dimensions["A"].width = 100
    ws0.sheet_view.showGridLines = False
    ws0.page_setup.orientation, ws0.page_setup.fitToWidth, ws0.page_setup.fitToHeight = "landscape", 1, 0
    ws0.sheet_properties.pageSetUpPr.fitToPage = True
    if len(wb.sheetnames) > 1 and r0 <= 6:          # só título e nada de texto: a aba Resumo seria vazia
        wb.remove(ws0)
    wb.save(caminho)
    return {"planilhas": wb.sheetnames}


# ═════════════════════════ HTML / MD / TXT ═════════════════════════
def _md_html(texto: str) -> str:
    out = []
    for pedaco, marca in inline(texto):
        e = _html.escape(pedaco)
        out.append({"b": f"<strong>{e}</strong>", "i": f"<em>{e}</em>", "c": f"<code>{e}</code>"}.get(marca, e))
    return "".join(out)


def render_html(meta: dict, blocos: list, caminho: str) -> dict:
    tm = tema(meta.get("tema"))
    corpo = [f"<h1 class='titulo'>{_html.escape(meta.get('titulo', ''))}</h1>"]
    if meta.get("subtitulo"):
        corpo.append(f"<p class='subtitulo'>{_html.escape(meta['subtitulo'])}</p>")
    corpo.append(f"<p class='meta'>{_html.escape(' • '.join(x for x in (meta.get('autor'), meta.get('data') or _hoje()) if x))}</p>")
    for b in blocos:
        t = b["t"]
        if t in ("h1", "h2", "h3"):
            corpo.append(f"<{t}>{_md_html(b['x'])}</{t}>")
        elif t == "p":
            corpo.append(f"<p>{_md_html(b['x'])}</p>")
        elif t in ("ul", "ol"):
            li = "".join(f"<li>{_md_html(i)}" + (("<ul>" + "".join(f"<li>{_md_html(s)}</li>" for s in subs) + "</ul>") if subs else "") + "</li>"
                         for i, subs in b["itens"])
            corpo.append(f"<{t}>{li}</{t}>")
        elif t == "tabela":
            th = "".join(f"<th>{_md_html(c)}</th>" for c in b["cab"])
            tr = "".join("<tr>" + "".join(f"<td>{_md_html(c)}</td>" for c in r) + "</tr>" for r in b["linhas"])
            corpo.append(f"<div class='rolagem'><table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>"
                         + (f"<p class='legenda'>{_html.escape(b['legenda'])}</p>" if b.get("legenda") else ""))
        elif t == "destaque":
            corpo.append(f"<div class='destaque'><strong>{_html.escape(b['rotulo'])}</strong> {_md_html(b['x'])}</div>")
        elif t == "citacao":
            corpo.append(f"<blockquote>{_md_html(b['x'])}" + (f"<cite>— {_html.escape(b['autor'])}</cite>" if b.get("autor") else "") + "</blockquote>")
        elif t == "codigo":
            corpo.append(f"<pre><code>{_html.escape(b['x'])}</code></pre>")
        elif t == "imagem" and b.get("caminho"):
            corpo.append(f"<figure><img src='{_html.escape(Path(b['caminho']).as_uri())}' alt=''>"
                         + (f"<figcaption>{_html.escape(b['legenda'])}</figcaption>" if b.get("legenda") else "") + "</figure>")
        elif t == "sep":
            corpo.append("<hr>")
        elif t == "quebra":
            corpo.append("<div style='break-after:page'></div>")
    css = f"""
:root{{--cor:#{tm['cor']};--acento:#{tm['acento']};--texto:#{tm['texto']};--suave:#{tm['suave']};--zebra:#{tm['zebra']};--borda:#{tm['borda']};--cinza:#{tm['cinza']}}}
*{{box-sizing:border-box}} body{{font-family:'{tm['fonte']}','Segoe UI',Arial,sans-serif;color:var(--texto);background:#fff;margin:0}}
main{{max-width:820px;margin:0 auto;padding:48px 28px 80px;font-size:{TAM['corpo'] + 5}px;line-height:1.65}}
.titulo{{font-size:{TAM['titulo'] + 12}px;color:var(--cor);margin:0 0 6px;padding-bottom:10px;border-bottom:3px solid var(--acento);line-height:1.15}}
.subtitulo{{font-size:{TAM['subtitulo'] + 6}px;color:var(--cinza);margin:8px 0 4px}} .meta{{font-size:{TAM['legenda'] + 4}px;color:var(--cinza);margin:0 0 28px}}
h1{{font-size:{TAM['h1'] + 8}px;color:var(--cor);margin:36px 0 8px}} h2{{font-size:{TAM['h2'] + 6}px;color:var(--acento);margin:28px 0 6px}}
h3{{font-size:{TAM['h3'] + 5}px;margin:22px 0 4px}} p{{margin:0 0 12px}} li{{margin:3px 0}} ul,ol{{margin:0 0 14px;padding-left:26px}}
table{{border-collapse:collapse;width:100%;font-size:{TAM['tabela'] + 5}px}} th{{background:var(--cor);color:#fff;text-align:left}}
th,td{{padding:9px 12px;border:1px solid var(--borda)}} tbody tr:nth-child(even){{background:var(--zebra)}} .rolagem{{overflow-x:auto;margin:14px 0 4px}}
.legenda,figcaption{{font-size:{TAM['legenda'] + 4}px;color:var(--cinza);text-align:center;font-style:italic}}
.destaque{{background:var(--suave);border-left:5px solid var(--acento);padding:12px 18px;margin:16px 0;border-radius:0 6px 6px 0}}
blockquote{{margin:16px 0;padding:2px 18px;border-left:4px solid var(--acento);color:var(--cinza);font-style:italic}} cite{{display:block;font-size:.85em}}
pre{{background:var(--zebra);padding:14px 16px;border-radius:6px;overflow-x:auto;font-size:{TAM['codigo'] + 3}px;line-height:1.45}}
code{{font-family:Consolas,'Courier New',monospace;background:var(--suave);padding:1px 5px;border-radius:3px}} pre code{{background:none;padding:0}}
img{{max-width:100%}} hr{{border:0;border-top:1px solid var(--borda);margin:26px 0}}
@media print{{main{{padding:0}} body{{font-size:11pt}}}}"""
    Path(caminho).write_text("<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
                             f"<title>{_html.escape(meta.get('titulo', ''))}</title><style>{css}</style></head><body><main>" + "\n".join(corpo) +
                             "</main></body></html>", encoding="utf-8")
    return {"formato": "html"}


def render_md(meta: dict, blocos: list, caminho: str) -> dict:
    o = [f"# {meta.get('titulo', '')}"]
    if meta.get("subtitulo"):
        o.append(f"*{meta['subtitulo']}*")
    o.append(f"<sub>{' • '.join(x for x in (meta.get('autor'), meta.get('data') or _hoje()) if x)}</sub>\n")
    for b in blocos:
        t = b["t"]
        if t in ("h1", "h2", "h3"):
            o.append("#" * ({"h1": 2, "h2": 3, "h3": 4}[t]) + " " + b["x"])
        elif t == "p":
            o.append(b["x"])
        elif t in ("ul", "ol"):
            for n, (i, subs) in enumerate(b["itens"], 1):
                o.append(("- " if t == "ul" else f"{n}. ") + i)
                o += [f"  - {s}" for s in subs]
        elif t == "tabela":
            o.append("| " + " | ".join(b["cab"]) + " |")
            o.append("|" + "|".join(" --- " for _ in b["cab"]) + "|")
            o += ["| " + " | ".join(c.replace("|", "\\|") for c in r) + " |" for r in b["linhas"]]
            if b.get("legenda"):
                o.append(f"*{b['legenda']}*")
        elif t == "destaque":
            o.append(f"> **{b['rotulo']}:** {b['x']}")
        elif t == "citacao":
            o.append(f"> {b['x']}" + (f"\n> — {b['autor']}" if b.get("autor") else ""))
        elif t == "codigo":
            o.append(f"```{b.get('lang', '')}\n{b['x']}\n```")
        elif t == "imagem":
            o.append(f"![{b.get('legenda', '')}]({b.get('caminho', '')})")
        elif t == "sep":
            o.append("---")
        o.append("")
    Path(caminho).write_text("\n".join(o).rstrip() + "\n", encoding="utf-8")
    return {"formato": "md"}


def render_txt(meta: dict, blocos: list, caminho: str) -> dict:
    t0 = meta.get("titulo", "")
    o = [t0.upper(), "=" * len(t0)]
    if meta.get("subtitulo"):
        o.append(meta["subtitulo"])
    o.append("")
    for b in blocos:
        t = b["t"]
        if t in ("h1", "h2", "h3"):
            o += ["", b["x"].upper() if t == "h1" else b["x"], ("-" if t == "h1" else "·") * min(len(b["x"]), 70)]
        elif t in ("p", "destaque", "citacao"):
            o += [re.sub(r"[*`]", "", b["x"]), ""]
        elif t in ("ul", "ol"):
            for n, (i, subs) in enumerate(b["itens"], 1):
                o.append(("  • " if t == "ul" else f"  {n}. ") + re.sub(r"[*`]", "", i))
                o += [f"      – {s}" for s in subs]
            o.append("")
        elif t == "tabela":
            larg = [max(len(c) for c in col) for col in zip(b["cab"], *b["linhas"])]
            lin = lambda r: "  ".join(c.ljust(w) for c, w in zip(r, larg))
            o += [lin(b["cab"]), "  ".join("-" * w for w in larg)] + [lin(r) for r in b["linhas"]] + [""]
        elif t == "codigo":
            o += [b["x"], ""]
    Path(caminho).write_text("\n".join(o).rstrip() + "\n", encoding="utf-8")
    return {"formato": "txt"}


RENDER = {"docx": render_docx, "pdf": render_pdf, "pptx": render_pptx, "xlsx": render_xlsx,
          "html": render_html, "md": render_md, "txt": render_txt}
