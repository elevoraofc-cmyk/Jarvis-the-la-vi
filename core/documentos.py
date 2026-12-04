"""core/documentos.py — o Jarvis cria, modifica e arruma arquivos de qualquer tipo (v23).

CRIAR   Word, PDF, PowerPoint, Excel, HTML, Markdown, texto e CÓDIGO em qualquer linguagem (Python, Java, JS, C, SQL...).
        O modelo só descreve o conteúdo; o desenho vem de core/docs_estilo.py (tamanhos fixos por papel).
MODIFICAR  abre o arquivo existente, aplica a mudança pedida e guarda uma cópia de segurança (dá para desfazer).
NORMALIZAR conserta arquivo bagunçado: letras de tamanhos e fontes misturados, títulos que não são títulos,
           listas "na mão", linhas vazias demais.

SEGURANÇA: só escreve na pasta do usuário (Documentos\\Jarvis por padrão), nunca em pastas do sistema nem no próprio
código do Jarvis; nunca sobrescreve sem backup; tudo é registrado no log de auditoria.
"""
from __future__ import annotations

import ast
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from core import autonomy
from core import docs_estilo as E

BASE_DIR = Path(__file__).resolve().parent.parent

ALIAS_FORMATO = {"word": "docx", "doc": "docx", "documento": "docx", "powerpoint": "pptx", "ppt": "pptx", "apresentacao": "pptx",
                 "apresentação": "pptx", "slides": "pptx", "slide": "pptx", "excel": "xlsx", "planilha": "xlsx", "xls": "xlsx",
                 "markdown": "md", "texto": "txt", "text": "txt", "relatorio": "docx", "relatório": "docx"}
DOCS = {"docx", "pdf", "pptx", "xlsx", "html", "md", "txt"}

# linguagem -> (extensão, indentação)
LINGUAGENS = {
    "python": ("py", "4 spaces"), "py": ("py", "4 spaces"), "java": ("java", "4 spaces"), "javascript": ("js", "2 spaces"),
    "js": ("js", "2 spaces"), "typescript": ("ts", "2 spaces"), "ts": ("ts", "2 spaces"), "c": ("c", "4 spaces"),
    "c++": ("cpp", "4 spaces"), "cpp": ("cpp", "4 spaces"), "c#": ("cs", "4 spaces"), "csharp": ("cs", "4 spaces"),
    "cs": ("cs", "4 spaces"), "go": ("go", "tabs"), "rust": ("rs", "4 spaces"), "rs": ("rs", "4 spaces"), "php": ("php", "4 spaces"),
    "sql": ("sql", "2 spaces"), "bash": ("sh", "2 spaces"), "shell": ("sh", "2 spaces"), "sh": ("sh", "2 spaces"),
    "batch": ("bat", "4 spaces"), "bat": ("bat", "4 spaces"), "cmd": ("bat", "4 spaces"), "powershell": ("ps1", "4 spaces"),
    "ps1": ("ps1", "4 spaces"), "kotlin": ("kt", "4 spaces"), "kt": ("kt", "4 spaces"), "swift": ("swift", "4 spaces"),
    "ruby": ("rb", "2 spaces"), "rb": ("rb", "2 spaces"), "lua": ("lua", "2 spaces"), "r": ("r", "2 spaces"),
    "css": ("css", "2 spaces"), "html": ("html", "2 spaces"), "json": ("json", "2 spaces"), "yaml": ("yml", "2 spaces"),
    "yml": ("yml", "2 spaces"), "xml": ("xml", "2 spaces"), "gdscript": ("gd", "tabs"), "dart": ("dart", "2 spaces"),
}
EXT_PARA_LING = {v[0]: k for k, v in reversed(list(LINGUAGENS.items()))}
EXT_CODIGO = set(v[0] for v in LINGUAGENS.values())
EXT_TEXTO = EXT_CODIGO | {"md", "txt", "csv", "ini", "cfg", "log", "toml"}
PROIBIDOS = ("windows", "program files", "programdata", "system32", "appdata\\local\\programs", "/etc", "/usr", "/bin", "/system", "/library")


# ───────────────────────── infraestrutura ─────────────────────────
def _llm(prompt: str, timeout: int = 90) -> str:
    try:
        from core import gemini
        return gemini.text(prompt, tier=gemini.SMART) or ""
    except Exception:
        from core.llm_client import call_llm_text
        return call_llm_text(prompt, timeout=timeout)


def _json_de(texto: str) -> dict:
    t = re.sub(r"```(?:json)?", "", texto or "")
    m = re.search(r"\{.*\}", t, re.S)
    if not m:
        raise ValueError("a IA não devolveu JSON")
    return json.loads(m.group(0))


def _pasta_padrao() -> Path:
    try:
        from actions.file_controller import _get_documents
        base = Path(_get_documents())
    except Exception:
        base = Path.home() / "Documents"
        if not base.exists():
            base = Path.home()
    return base / "Jarvis"


def _resolver(raw: str | None) -> Path:
    if not raw:
        return _pasta_padrao()
    try:
        from actions.file_controller import _resolve_path
        return Path(_resolve_path(raw))
    except Exception:
        return Path(raw).expanduser()


def _seguro(destino: Path) -> tuple[bool, str]:
    """Pode escrever aqui? (nunca em pastas do sistema nem no código do Jarvis)."""
    try:
        d = destino.resolve()
    except Exception:
        return False, "caminho inválido"
    baixo = str(d).lower()
    if any(p in baixo for p in PROIBIDOS):
        return False, "essa é uma pasta do sistema"
    try:
        rel = d.relative_to(BASE_DIR.resolve())
        if not str(rel).lower().startswith("workshop"):
            return False, "essa é a pasta do próprio Jarvis"
    except ValueError:
        pass
    if autonomy.is_protected(d):
        return False, "é um arquivo protegido do Jarvis"
    return True, ""


def _nome_limpo(nome: str, ext: str) -> str:
    n = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", nome or "").strip(" .")
    n = re.sub(r"\s+", " ", n)[:80] or "Documento"
    if n.lower().endswith("." + ext.lower()):
        n = n[: -(len(ext) + 1)]
    return f"{n}.{ext}"


def _unico(p: Path) -> Path:
    if not p.exists():
        return p
    for i in range(2, 200):
        q = p.with_name(f"{p.stem} ({i}){p.suffix}")
        if not q.exists():
            return q
    return p.with_name(f"{p.stem} ({int(time.time())}){p.suffix}")


def _abrir(p: Path) -> bool:
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(p))          # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
        return True
    except Exception:
        return False


def _backup(p: Path) -> Path | None:
    try:
        pasta = p.parent / ".jarvis_versoes"
        pasta.mkdir(exist_ok=True)
        b = pasta / f"{p.stem}.{datetime.now():%Y%m%d-%H%M%S}{p.suffix}.bak"
        shutil.copy2(p, b)
        for velho in sorted(pasta.glob(f"{p.stem}.*{p.suffix}.bak"))[:-10]:      # guarda as 10 últimas
            velho.unlink(missing_ok=True)
        return b
    except Exception:
        return None


def _desfazer(label: str, fn) -> None:
    try:
        from core import undo
        undo.push_undo(label, fn)
    except Exception:
        pass


def _rel(p: Path) -> str:
    try:
        return str(p.relative_to(Path.home()))
    except ValueError:
        return str(p)


def achar_arquivo(nome: str, pasta: str | None = None) -> Path | None:
    """Acha um arquivo pelo caminho ou pelo nome (Documentos\\Jarvis, Área de Trabalho, Documentos, Downloads)."""
    if not nome:
        return None
    p = _resolver(nome)
    if p.is_file():
        return p
    cand = []
    pastas = [_resolver(pasta)] if pasta else []
    for chave in ("documents", "desktop", "downloads"):
        try:
            pastas.append(_resolver(chave))
        except Exception:
            pass
    pastas.insert(0 if not pasta else 1, _pasta_padrao())
    alvo = Path(nome).name.lower()
    stem = Path(nome).stem.lower()
    for base in pastas:
        if not base.exists():
            continue
        for nivel, pat in enumerate(("*", "*/*", "*/*/*")):
            for f in base.glob(pat):
                if f.is_file() and not f.name.startswith(("~$", ".")) and (f.name.lower() == alvo or (not Path(nome).suffix and f.stem.lower() == stem)
                                                                                 or stem in f.stem.lower()):
                    cand.append(f)
            if cand:
                break
    return max(cand, key=lambda f: f.stat().st_mtime) if cand else None


# ───────────────────────── criar documentos ─────────────────────────
_PROMPT_DOC = """You are a senior writer and information designer. Create the CONTENT of a {fmt} file for this request:

REQUEST: {pedido}

Return ONLY a JSON object (no markdown fences):
{{"titulo": str, "subtitulo": str (optional), "tema": "profissional"|"moderno"|"classico"|"escolar", "sumario": bool,
  "blocos": [ ... ]}}

Block types (use "t"): "h1" "h2" "h3" (titles, "x"), "p" (paragraph, "x"), "ul"/"ol" ("itens": [str or [str,[sub items]]]),
"tabela" ("cab": [..], "linhas": [[..]], "legenda"), "destaque" ("x", "rotulo": e.g. "Importante"/"Dica"/"Atenção"),
"citacao" ("x", "autor"), "codigo" ("x", "lang"), "sep", "quebra".
Inside "x"/items you may use **bold**, *italic* and `code` only.

Rules:
- Write in {idioma}, with real, complete, specific content. NEVER use placeholders like [nome], "lorem ipsum" or "...".
- NEVER choose font sizes or colors: the design system does it. Do not put markdown headings (#) or HTML in the text.
- Structure for easy reading: short paragraphs (max 3 sentences), lists of at most 7 items, tables for schedules,
  comparisons, prices and data, one "destaque" for the single most important point.
- Length: {tamanho}.
{extra}"""

_EXTRA = {
    "pptx": "- This is a SLIDE DECK: every h1 is ONE slide. 5 to 12 slides. At most 6 bullets per slide, each under 14 words. "
            "Paragraphs at most 2 sentences. Start with the key message, end with a conclusion/next steps slide.",
    "xlsx": "- This is a SPREADSHEET: mostly \"tabela\" blocks with realistic data (8+ rows each). Numbers as plain numbers "
            "('1250', '1.250,50', 'R$ 1.250,50', '12%'), dates as dd/mm/yyyy. Put a short \"h1\" before each table (it names the sheet). "
            "Keep text outside tables to a minimum.",
    "pdf": "- Polished printable document. Use a destaque and at least one table when it helps.",
    "docx": "- Polished Word document. Use a destaque and at least one table when it helps. Add \"sumario\": true only for 4+ sections.",
    "html": "- Standalone readable web document.",
    "md": "- Markdown document.", "txt": "- Plain text document.",
}
_TAM = {"curto": "about 1 page (300-450 words)", "medio": "about 2-3 pages (600-1000 words)", "longo": "about 5-8 pages (1500-2500 words)"}


def _estruturar(pedido: str, fmt: str, tamanho: str, idioma: str) -> dict:
    prompt = _PROMPT_DOC.format(fmt=fmt, pedido=pedido, idioma=idioma, tamanho=_TAM.get(tamanho, _TAM["medio"]), extra=_EXTRA.get(fmt, ""))
    ultimo = None
    for _ in range(2):
        try:
            d = _json_de(_llm(prompt))
            if E.normalizar_blocos(d.get("blocos")):
                return d
        except Exception as e:                      # noqa: BLE001
            ultimo = e
            prompt += f"\n\nYour previous answer was invalid ({e}). Return valid JSON only."
    raise ValueError(f"não consegui estruturar o conteúdo ({ultimo})")


def _formato(p: dict) -> str:
    f = (p.get("formato") or "").lower().strip().lstrip(".")
    f = ALIAS_FORMATO.get(f, f)
    if not f:
        ext = Path(str(p.get("nome") or "")).suffix.lower().lstrip(".")
        f = ALIAS_FORMATO.get(ext, ext) or "docx"
    return f


def criar(p: dict) -> str:
    d = autonomy.check("criar_arquivos", str(p.get("nome") or p.get("pedido") or "")[:80])
    if not d.allowed:
        return f"Não posso criar arquivos agora: {d.reason}."
    fmt = _formato(p)
    lang = (p.get("linguagem") or "").lower().strip()
    if fmt in ("codigo", "code", "programa", "script") or (fmt in LINGUAGENS and fmt not in DOCS) or (lang and fmt not in DOCS):
        return criar_codigo(p, fmt if fmt in LINGUAGENS and not lang else lang or "python")
    if fmt not in DOCS:
        return f"Não sei criar o formato '{fmt}'. Posso fazer Word, PDF, PowerPoint, Excel, HTML, Markdown, texto ou código."
    pedido = str(p.get("pedido") or "").strip()
    brutos = p.get("blocos")
    meta = {"tema": p.get("tema") or "profissional", "autor": p.get("autor") or "", "titulo": p.get("titulo") or "", "subtitulo": p.get("subtitulo") or ""}
    aviso = ""
    if isinstance(brutos, str) and brutos.strip():
        try:
            dados = json.loads(brutos)
            brutos = dados.get("blocos") if isinstance(dados, dict) else dados
            if isinstance(dados, dict):
                meta.update({k: dados[k] for k in ("titulo", "subtitulo", "tema", "sumario") if dados.get(k)})
        except Exception:
            brutos = None
    if not brutos:
        if not pedido:
            return "Preciso saber o que o documento deve conter."
        try:
            dados = _estruturar(pedido, fmt, (p.get("tamanho") or "medio").lower(), p.get("idioma") or "Brazilian Portuguese")
        except Exception as e:                      # noqa: BLE001
            return f"Não consegui montar o conteúdo agora ({e}). Tente de novo em instantes."
        brutos = dados["blocos"]
        meta.update({k: dados[k] for k in ("titulo", "subtitulo", "tema", "sumario") if dados.get(k) and not meta.get(k)})
    blocos = E.normalizar_blocos(brutos)
    if not blocos:
        return "O conteúdo veio vazio; nada foi criado."
    meta["titulo"] = meta.get("titulo") or p.get("nome") or "Documento"
    if p.get("tema") in E.TEMAS:
        meta["tema"] = p["tema"]
    pasta = _resolver(p.get("pasta"))
    ok, motivo = _seguro(pasta)
    if not ok:
        return f"Não posso salvar em {pasta}: {motivo}."
    pasta.mkdir(parents=True, exist_ok=True)
    nome = _nome_limpo(str(p.get("nome") or meta["titulo"]), fmt)
    destino = pasta / nome
    if destino.exists() and str(p.get("substituir") or "").lower() not in ("sim", "true", "1"):
        destino = _unico(destino)
    elif destino.exists():
        _backup(destino)
    try:
        info = E.RENDER[fmt](meta, blocos, str(destino))
    except PermissionError:
        return f"Não consegui salvar: o arquivo '{destino.name}' está aberto em outro programa. Feche e peça de novo."
    except Exception as e:                          # noqa: BLE001
        autonomy.audit("documentos_criar", f"{destino.name}", f"erro: {e}")
        return f"Falhou ao criar o {fmt}: {e}"
    _marcar(destino)
    autonomy.audit("documentos_criar", f"{destino.name} ({fmt})", "ok")
    _desfazer(f"arquivo {destino.name}", lambda d=destino: (d.unlink(missing_ok=True), f"Apaguei {d.name}.")[1])
    extra = ""
    if fmt == "docx" and "tamanhos" in info:
        extra = f" Letras em {len(info['tamanhos'])} tamanhos, todos do padrão."
    elif fmt == "pptx":
        extra = f" {info.get('slides')} slides."
    elif fmt == "xlsx":
        extra = f" Planilhas: {', '.join(info.get('planilhas', []))}."
    abriu = ""
    if str(p.get("abrir") or "sim").lower() not in ("nao", "não", "no", "false", "0"):
        abriu = " Abri para você." if _abrir(destino) else ""
    return f"Pronto! Criei '{meta['titulo']}' em {fmt.upper()}, salvo em {_rel(destino)}.{extra}{abriu}"


def _marcar(p: Path) -> None:
    """Marca arquivos criados pelo Jarvis (permite acrescentar slides/seções depois com segurança)."""
    try:
        if p.suffix == ".docx":
            from docx import Document
            d = Document(p); d.core_properties.keywords = "jarvis-doc"; d.save(p)
        elif p.suffix == ".pptx":
            from pptx import Presentation
            x = Presentation(p); x.core_properties.keywords = "jarvis-doc"; x.save(p)
    except Exception:
        pass


# ───────────────────────── código ─────────────────────────
_PROMPT_COD = """Write a complete, production-quality {lang} source file for this request:

{pedido}

Output ONLY the code of the file: no markdown fences, no explanation before or after.
Quality rules:
- Idiomatic, well organized {lang}; indentation: {indent}; consistent naming; short functions with one job each.
- A header comment saying what the file does and how to run it; documentation comments (docstrings/Javadoc/XML docs) on public items.
- Comments in Brazilian Portuguese. Handle errors and invalid input sensibly. Make it runnable (entry point) when it is a program.
- No placeholders, no TODO, no "..." — everything must work as written.{extra}"""


def _tira_cercas(t: str) -> str:
    t = (t or "").strip()
    m = re.match(r"^```[\w+#.-]*\n(.*?)\n?```\s*$", t, re.S)
    if m:
        return m.group(1)
    return re.sub(r"^```[\w+#.-]*\n|\n```$", "", t).strip("\n")


def validar_codigo(ext: str, texto: str) -> tuple[bool, str]:
    """(ok, mensagem). Usa o que existir na máquina (python sempre; node/javac/gcc se instalados)."""
    try:
        if ext == "py":
            ast.parse(texto)
            return True, "sintaxe Python válida"
        if ext == "json":
            json.loads(texto)
            return True, "JSON válido"
        if ext in ("js", "java", "c", "cpp"):
            ferr = {"js": "node", "java": "javac", "c": "gcc", "cpp": "g++"}[ext]
            exe = shutil.which(ferr)
            if not exe:
                return True, f"(sem {ferr} instalado para conferir)"
            with tempfile.TemporaryDirectory() as td:
                arq = Path(td) / (("Main" if ext == "java" else "t") + "." + ext)
                m = re.search(r"public\s+(?:final\s+|abstract\s+)?(?:class|interface|enum|record)\s+(\w+)", texto)
                if ext == "java" and m:
                    arq = Path(td) / f"{m.group(1)}.java"
                arq.write_text(texto, encoding="utf-8")
                cmd = {"js": [exe, "--check", str(arq)], "java": [exe, "-d", td, str(arq)],
                       "c": [exe, "-fsyntax-only", str(arq)], "cpp": [exe, "-fsyntax-only", str(arq)]}[ext]
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
                return (r.returncode == 0, "compila sem erros" if r.returncode == 0 else (r.stderr or r.stdout)[:400])
    except SyntaxError as e:
        return False, f"erro de sintaxe na linha {e.lineno}: {e.msg}"
    except json.JSONDecodeError as e:
        return False, f"JSON inválido: {e}"
    except Exception as e:                          # noqa: BLE001
        return True, f"(não consegui conferir: {e})"
    return True, ""


def criar_codigo(p: dict, linguagem: str) -> str:
    lang = linguagem.lower().strip()
    ext, indent = LINGUAGENS.get(lang, LINGUAGENS["python"])
    if lang not in LINGUAGENS:
        lang = "python"
    pedido = str(p.get("pedido") or "").strip()
    texto = str(p.get("conteudo") or "")
    if not texto:
        if not pedido:
            return "Preciso saber o que o código deve fazer."
        extra = "\n- Java: put the public class in a file named exactly like the class; use only the standard library." if ext == "java" else ""
        prompt = _PROMPT_COD.format(lang=lang, pedido=pedido, indent=indent, extra=extra)
        texto, msg = "", ""
        for _ in range(2):
            try:
                texto = _tira_cercas(_llm(prompt, timeout=120))
            except Exception as e:                  # noqa: BLE001
                return f"Não consegui gerar o código agora ({e})."
            ok, msg = validar_codigo(ext, texto)
            if ok:
                break
            prompt += f"\n\nYour previous version has this problem: {msg}\nFix it and output the full corrected file only."
    ok, msg = validar_codigo(ext, texto)
    if not texto.strip():
        return "O código veio vazio; nada foi criado."
    nome = str(p.get("nome") or "").strip()
    if ext == "java":
        m = re.search(r"public\s+(?:final\s+|abstract\s+)?(?:class|interface|enum|record)\s+(\w+)", texto)
        if m:
            nome = m.group(1)                       # em Java o arquivo TEM que ter o nome da classe pública
    if not nome:
        nome = re.sub(r"\W+", "_", pedido.lower())[:30].strip("_") or "programa"
    pasta = _resolver(p.get("pasta"))
    seguro, motivo = _seguro(pasta)
    if not seguro:
        return f"Não posso salvar em {pasta}: {motivo}."
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / _nome_limpo(nome, ext)
    if destino.exists():
        if str(p.get("substituir") or "").lower() in ("sim", "true", "1"):
            _backup(destino)
        else:
            destino = _unico(destino)
    destino.write_text(texto.rstrip("\n") + "\n", encoding="utf-8")
    autonomy.audit("documentos_codigo", f"{destino.name} ({lang})", "ok" if ok else f"aviso: {msg[:60]}")
    _desfazer(f"arquivo {destino.name}", lambda d=destino: (d.unlink(missing_ok=True), f"Apaguei {d.name}.")[1])
    estado = f"Conferi: {msg}." if ok and msg else (f"Atenção: {msg}" if not ok else "")
    abriu = " Abri para você." if str(p.get("abrir") or "nao").lower() in ("sim", "true", "1") and _abrir(destino) else ""
    return f"Pronto! Criei {destino.name} ({lang}, {len(texto.splitlines())} linhas) em {_rel(destino.parent)}. {estado}{abriu}".strip()


# ───────────────────────── normalizar (consertar formatação) ─────────────────────────
def _pt(r, doc, p) -> float | None:
    if r.font.size:
        return r.font.size.pt
    for st in (p.style, getattr(p.style, "base_style", None), doc.styles["Normal"]):
        if st is not None and st.font.size:
            return st.font.size.pt
    return None


def normalizar_docx(origem: Path, destino: Path, tema_nome: str = "profissional") -> dict:
    from docx import Document
    from docx.oxml.ns import qn
    tm = E.tema(tema_nome)
    doc = Document(origem)
    antes = E.auditar_doc(doc)
    E.estilos_docx(doc, tm)
    corpo = E.TAM["corpo"]
    vistos_vazio, removidos, promovidos, listas = 0, 0, 0, 0
    for p in list(doc.paragraphs):
        txt = p.text.strip()
        nome = p.style.name if p.style is not None else "Normal"
        if not txt:
            vistos_vazio += 1
            if vistos_vazio > 1 and not p._p.xpath(".//w:drawing|.//w:br"):
                p._p.getparent().remove(p._p)
                removidos += 1
            continue
        vistos_vazio = 0
        runs = [r for r in p.runs if r.text.strip()]
        maior = max([_pt(r, doc, p) or corpo for r in runs] or [corpo])
        negrito = bool(runs) and all((r.bold or p.style.font.bold) for r in runs)
        if nome.startswith(("Heading", "Title", "Subtitle", "Caption", "Quote", "List", "Jarvis")):
            pass
        else:
            m = re.match(r"^\s*([-•*–·])\s+(.*)$", txt)
            if m and len(txt) < 400:
                p.style = doc.styles["List Bullet"]
                for r in list(p.runs):
                    r.text = r.text.replace(m.group(1), "", 1).lstrip() if r.text.lstrip().startswith(m.group(1)) else r.text
                listas += 1
            elif len(txt) <= 90 and not txt.endswith((".", ",", ";", ":")) and (maior >= corpo + 3 or (negrito and len(txt) <= 70 and maior >= corpo)):
                p.style = doc.styles["Heading 1" if maior >= 18 else ("Heading 2" if maior >= 14 else "Heading 3")]
                promovidos += 1
            else:
                p.style = doc.styles["Normal"]
            if p.alignment is not None and len(txt) > 120 and int(p.alignment) == 1:
                p.alignment = None
        for r in p.runs:                              # tira tamanho/fonte "soltos": o estilo manda
            r.font.size = None
            r.font.name = None
            rpr = r._r.rPr
            if rpr is not None:
                rf = rpr.find(qn("w:rFonts"))
                if rf is not None:
                    rpr.remove(rf)
    for t in doc.tables:
        E.estilos_jarvis(doc, tm)
        for i, row in enumerate(t.rows):
            for c in row.cells:
                for p in c.paragraphs:
                    p.style = doc.styles["Jarvis Tabela"]
                    for r in p.runs:
                        r.font.size = None
                        r.font.name = None
                        rpr = r._r.rPr
                        if rpr is not None and rpr.find(qn("w:rFonts")) is not None:
                            rpr.remove(rpr.find(qn("w:rFonts")))
                        if i == 0:
                            r.bold = True
                            r.font.color.rgb = E._rgb("FFFFFF")
                if i == 0:
                    E._sombra(c._tc.get_or_add_tcPr(), tm["cor"])
    destino.parent.mkdir(parents=True, exist_ok=True)
    doc.save(destino)
    depois = E.auditar_docx(destino)
    return {"antes": antes, "depois": depois, "vazios": removidos, "titulos": promovidos, "listas": listas}


def normalizar_xlsx(origem: Path, destino: Path, tema_nome: str = "profissional") -> dict:
    from openpyxl import load_workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    tm = E.tema(tema_nome)
    wb = load_workbook(origem)
    lado = Side(style="thin", color=tm["borda"])
    for ws in wb.worksheets:
        if ws.max_row < 1 or ws.max_column < 1:
            continue
        for ri, row in enumerate(ws.iter_rows(), 1):
            for c in row:
                if c.value is None:
                    continue
                c.font = Font(name=tm["fonte"], size=E.TAM["corpo"], bold=(ri == 1), color=("FFFFFF" if ri == 1 else tm["texto"]))
                c.alignment = Alignment(vertical="center", wrap_text=True, horizontal="center" if ri == 1 else None)
                c.border = Border(left=lado, right=lado, top=lado, bottom=lado)
                if ri == 1:
                    c.fill = PatternFill("solid", fgColor=tm["cor"])
                elif ri % 2 == 1:
                    c.fill = PatternFill("solid", fgColor=tm["zebra"])
        for j in range(1, ws.max_column + 1):
            larg = max((len(str(c.value)) for c in ws[get_column_letter(j)] if c.value is not None), default=8)
            ws.column_dimensions[get_column_letter(j)].width = min(max(larg + 3, 10), 48)
        ws.freeze_panes = "A2"
    wb.save(destino)
    return {"planilhas": wb.sheetnames}


def normalizar_pptx(origem: Path, destino: Path, tema_nome: str = "profissional") -> dict:
    from pptx import Presentation
    from pptx.util import Pt
    tm = E.tema(tema_nome)
    prs = Presentation(origem)
    antes, depois = set(), set()
    for sl in prs.slides:
        formas = [s for s in sl.shapes if s.has_text_frame and s.text_frame.text.strip()]
        titulo = min(formas, key=lambda s: (s.top or 0), default=None)
        for s in formas:
            alvo = E.PPT["slide_titulo"] if (s is titulo and (s.top or 0) < 1500000) else None
            for pi, par in enumerate(s.text_frame.paragraphs):
                nivel = par.level or 0
                for r in par.runs:
                    antes.add(r.font.size.pt if r.font.size else None)
                    tam = alvo or (E.PPT["corpo"] if nivel == 0 else E.PPT["sub"])
                    r.font.size, r.font.name = Pt(tam), tm["fonte"]
                    depois.add(tam)
                    if s is titulo and alvo:
                        r.font.bold = True
        for s in sl.shapes:
            if s.has_table:
                for row in s.table.rows:
                    for c in row.cells:
                        for par in c.text_frame.paragraphs:
                            for r in par.runs:
                                r.font.size, r.font.name = Pt(E.PPT["tabela"]), tm["fonte"]
                                depois.add(E.PPT["tabela"])
    prs.save(destino)
    return {"antes": sorted(x for x in antes if x), "depois": sorted(depois)}


def normalizar(p: dict) -> str:
    d = autonomy.check("criar_arquivos", "normalizar")
    if not d.allowed:
        return f"Não posso mexer em arquivos agora: {d.reason}."
    f = achar_arquivo(str(p.get("arquivo") or p.get("nome") or ""), p.get("pasta"))
    if not f:
        return "Não achei esse arquivo. Diga o nome ou onde ele está."
    ok, motivo = _seguro(f)
    if not ok:
        return f"Não posso mexer em {f.name}: {motivo}."
    ext = f.suffix.lower().lstrip(".")
    fn = {"docx": normalizar_docx, "xlsx": normalizar_xlsx, "pptx": normalizar_pptx}.get(ext)
    if not fn:
        return f"Sei arrumar a formatação de Word, Excel e PowerPoint; '{ext}' não."
    substituir = str(p.get("substituir") or "nao").lower() in ("sim", "true", "1")
    bak = _backup(f)
    destino = f if substituir else _unico(f.with_name(f"{f.stem} (formatado){f.suffix}"))
    try:
        r = fn(f, destino, p.get("tema") or "profissional")
    except PermissionError:
        return f"O arquivo '{f.name}' está aberto em outro programa. Feche e peça de novo."
    except Exception as e:                          # noqa: BLE001
        return f"Não consegui arrumar o arquivo: {e}"
    autonomy.audit("documentos_normalizar", f.name, "ok")
    if substituir and bak:
        _desfazer(f"formatação de {f.name}", lambda b=bak, f=f: (shutil.copy2(b, f), f"Voltei {f.name} ao que era.")[1])
    elif not substituir:
        _desfazer(f"arquivo {destino.name}", lambda d=destino: (d.unlink(missing_ok=True), f"Apaguei {d.name}.")[1])
    if ext == "docx":
        a, b = r["antes"]["tamanhos"], r["depois"]["tamanhos"]
        msg = (f"Antes o documento usava {len(a)} tamanhos de letra diferentes; agora usa {len(b)}, todos do padrão. "
               f"Arrumei {r['titulos']} títulos, {r['listas']} listas e tirei {r['vazios']} linhas vazias sobrando.")
    elif ext == "pptx":
        msg = f"Tamanhos antes: {r['antes']}. Agora: {r['depois']}."
    else:
        msg = f"Cabeçalho, larguras e linhas padronizados em {len(r['planilhas'])} planilha(s)."
    abriu = " Abri para você." if str(p.get("abrir") or "sim").lower() not in ("nao", "não", "false", "0") and _abrir(destino) else ""
    return f"Pronto. {msg} Salvei como {destino.name}.{abriu}" + (" O original ficou guardado nas versões." if substituir else " O original não foi mexido.")


# ───────────────────────── modificar ─────────────────────────
_PROMPT_OPS = """You edit an existing Word document. Convert the user's instruction into a JSON list of operations.
Document outline (index | style | text start):
{contorno}

INSTRUCTION: {instrucao}

Return ONLY JSON: {{"ops": [ ... ]}} where each op is one of:
 {{"op":"substituir","de":"exact old text","para":"new text"}}            replace text everywhere
 {{"op":"acrescentar","blocos":[...]}}                                   add content at the END
 {{"op":"inserir_apos","ancora":"start of an existing heading/paragraph","blocos":[...]}}   add content right after it
 {{"op":"apagar","contendo":"text inside the paragraph(s) to delete"}}
 {{"op":"tema","tema":"profissional|moderno|classico|escolar"}}           restyle everything
 {{"op":"normalizar"}}                                                    fix inconsistent fonts/sizes
Block types for "blocos": h1 h2 h3 p ul ol tabela destaque citacao codigo (same schema as before: "t","x","itens","cab","linhas").
Use Brazilian Portuguese for any new text. Never choose font sizes."""


def _contorno_docx(doc) -> str:
    out = []
    for i, p in enumerate(doc.paragraphs):
        if p.text.strip():
            out.append(f"{i} | {p.style.name} | {p.text.strip()[:70]}")
    return "\n".join(out[:150])


def modificar_docx(f: Path, instrucao: str, ops: list | None, tema_nome: str) -> str:
    from docx import Document
    doc = Document(f)
    tm = E.tema(tema_nome)
    if ops is None:
        dados = _json_de(_llm(_PROMPT_OPS.format(contorno=_contorno_docx(doc), instrucao=instrucao)))
        ops = dados.get("ops") or []
    if not ops:
        return ""
    feito = []
    largura = 21.0 - 4.8
    corpo = doc.element.body
    for op in ops:
        k = op.get("op")
        if k == "substituir" and op.get("de"):
            n = 0
            alvos = list(doc.paragraphs) + [p for t in doc.tables for row in t.rows for c in row.cells for p in c.paragraphs]
            for p in alvos:
                if op["de"] in p.text:
                    for r in p.runs:
                        if op["de"] in r.text:
                            r.text = r.text.replace(op["de"], op.get("para", "")); n += 1
                    if op["de"] in p.text and p.runs:             # texto partido entre trechos de formatação
                        novo = p.text.replace(op["de"], op.get("para", ""))
                        for r in p.runs[1:]:
                            r.text = ""
                        p.runs[0].text = novo; n += 1
            feito.append(f"troquei '{op['de'][:30]}' ({n}x)")
        elif k in ("acrescentar", "inserir_apos"):
            blocos = E.normalizar_blocos(op.get("blocos"))
            if not blocos:
                continue
            E.estilos_jarvis(doc, tm, doc.styles["Normal"].font.name, doc.styles["Normal"].font.size.pt if doc.styles["Normal"].font.size else None)
            antes = list(corpo)
            E.blocos_docx(doc, blocos, tm, largura)
            novos = [e for e in corpo if e not in antes and not e.tag.endswith("sectPr")]
            if k == "inserir_apos":
                ancora = str(op.get("ancora") or "").strip().lower()
                alvo = next((p for p in doc.paragraphs if ancora and p.text.strip().lower().startswith(ancora[:40])), None)
                if alvo is not None:
                    ref = alvo._p
                    for e in novos:
                        ref.addnext(e); ref = e
                    feito.append(f"inseri {len(blocos)} bloco(s) depois de '{ancora[:25]}'")
                    continue
            feito.append(f"acrescentei {len(blocos)} bloco(s) no fim")
        elif k == "apagar" and op.get("contendo"):
            n = 0
            for p in list(doc.paragraphs):
                if op["contendo"].lower() in p.text.lower():
                    p._p.getparent().remove(p._p); n += 1
            feito.append(f"apaguei {n} parágrafo(s)")
        elif k in ("tema", "normalizar"):
            tmp = f.with_suffix(".tmp.docx")
            doc.save(tmp)
            normalizar_docx(tmp, tmp, op.get("tema") or tema_nome)
            doc = Document(tmp)
            tmp.unlink(missing_ok=True)
            feito.append("padronizei a formatação")
    doc.save(f)
    return "; ".join(feito)


def modificar_texto(f: Path, instrucao: str) -> str:
    ext = f.suffix.lower().lstrip(".")
    try:
        antigo = f.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        antigo = f.read_text(encoding="latin-1")
    if len(antigo) > 60_000:
        return "ERRO: o arquivo é grande demais para eu reescrever de uma vez."
    prompt = (f"Edit this {ext} file according to the instruction. Return ONLY the complete updated file content, with no markdown "
              f"fences and no explanation. Keep everything that the instruction does not ask to change, keep the existing style and "
              f"indentation, and keep comments in Brazilian Portuguese.\n\nINSTRUCTION: {instrucao}\n\nFILE:\n{antigo}")
    novo = ""
    for _ in range(2):
        novo = _tira_cercas(_llm(prompt, timeout=120))
        ok, msg = validar_codigo(ext, novo) if ext in EXT_CODIGO else (True, "")
        if ok and novo.strip():
            break
        prompt += f"\n\nYour previous version has this problem: {msg or 'empty'}. Return the corrected full file only."
    if not novo.strip():
        return "ERRO: a IA devolveu o arquivo vazio; não mexi em nada."
    if ext in EXT_CODIGO and not validar_codigo(ext, novo)[0]:
        return f"ERRO: a versão nova tinha erro ({validar_codigo(ext, novo)[1][:100]}); não mexi em nada."
    f.write_text(novo.rstrip("\n") + "\n", encoding="utf-8")
    d = list(difflib.unified_diff(antigo.splitlines(), novo.splitlines(), lineterm="", n=0))
    mais = sum(1 for l in d if l.startswith("+") and not l.startswith("+++"))
    menos = sum(1 for l in d if l.startswith("-") and not l.startswith("---"))
    return f"{mais} linha(s) adicionada(s), {menos} removida(s)"


def modificar(p: dict) -> str:
    d = autonomy.check("criar_arquivos", "modificar")
    if not d.allowed:
        return f"Não posso mexer em arquivos agora: {d.reason}."
    f = achar_arquivo(str(p.get("arquivo") or p.get("nome") or ""), p.get("pasta"))
    if not f:
        return "Não achei esse arquivo. Diga o nome ou onde ele está."
    ok, motivo = _seguro(f)
    if not ok:
        return f"Não posso mexer em {f.name}: {motivo}."
    instr = str(p.get("instrucao") or p.get("pedido") or "").strip()
    if not instr:
        return "O que você quer que eu mude nesse arquivo?"
    ext = f.suffix.lower().lstrip(".")
    bak = _backup(f)
    try:
        if ext == "docx":
            res = modificar_docx(f, instr, None, p.get("tema") or "profissional")
        elif ext in EXT_TEXTO:
            res = modificar_texto(f, instr)
        elif ext in ("xlsx", "pptx"):
            return (f"Para {ext} eu sei: criar do zero, arrumar a formatação ('arruma a formatação de {f.name}') e "
                    f"trocar textos. Para mudanças maiores, peça para eu recriar com as alterações.")
        else:
            return f"Ainda não sei editar arquivos .{ext}."
    except PermissionError:
        return f"O arquivo '{f.name}' está aberto em outro programa (Word?). Feche e peça de novo."
    except Exception as e:                          # noqa: BLE001
        if bak:
            shutil.copy2(bak, f)
        autonomy.audit("documentos_modificar", f.name, f"erro: {e}")
        return f"Não consegui alterar o arquivo ({e}). Ele ficou como estava."
    if res.startswith("ERRO"):
        return res[6:].strip()
    if not res:
        return "Não entendi o que mudar nesse arquivo; nada foi alterado."
    autonomy.audit("documentos_modificar", f"{f.name}: {instr[:60]}", "ok")
    if bak:
        _desfazer(f"alteração em {f.name}", lambda b=bak, f=f: (shutil.copy2(b, f), f"Voltei {f.name} ao que era.")[1])
    abriu = " Abri para você." if str(p.get("abrir") or "nao").lower() in ("sim", "true", "1") and _abrir(f) else ""
    return f"Pronto, alterei {f.name}: {res}. A versão anterior ficou guardada, dá para desfazer.{abriu}"


def listar(p: dict) -> str:
    pasta = _resolver(p.get("pasta"))
    if not pasta.exists():
        return f"A pasta {_rel(pasta)} ainda está vazia."
    arqs = sorted([x for x in pasta.iterdir() if x.is_file() and not x.name.startswith(".")], key=lambda x: -x.stat().st_mtime)[:12]
    return ("Arquivos recentes em " + _rel(pasta) + ": " + "; ".join(a.name for a in arqs) + ".") if arqs else "Nenhum arquivo ainda."


def executar(p: dict) -> str:
    a = str(p.get("action") or "criar").lower().strip()
    if a in ("criar", "create", "novo"):
        return criar(p)
    if a in ("modificar", "editar", "alterar"):
        return modificar(p)
    if a in ("normalizar", "formatar", "arrumar"):
        return normalizar(p)
    if a == "abrir":
        f = achar_arquivo(str(p.get("arquivo") or p.get("nome") or ""), p.get("pasta"))
        return (f"Abri {f.name}." if f and _abrir(f) else "Não achei esse arquivo.")
    if a in ("listar", "list"):
        return listar(p)
    if a == "temas":
        return "Temas: " + ", ".join(E.TEMAS) + "."
    return f"Ação '{a}' desconhecida."
