import sys, json, tempfile, shutil
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import documentos as D, docs_estilo as E, autonomy
ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print("  ok  ", name)
    else: fail += 1; print("  FALHA", name, extra)

TD = Path(tempfile.mkdtemp(prefix="jv_docs_"))
D._pasta_padrao = lambda: TD / "Jarvis"
D._abrir = lambda p: True
autonomy.resume()
RESP = {"v": ""}
D._llm = lambda prompt, timeout=90: RESP["v"]

DOC = {"titulo": "Relatório de Vendas", "subtitulo": "Terceiro trimestre", "tema": "moderno", "sumario": False, "blocos": [
  {"t": "h1", "x": "Resumo"}, {"t": "p", "x": "As vendas cresceram **18%** no trimestre."},
  {"t": "destaque", "rotulo": "Atenção", "x": "Setembro foi o melhor mês."},
  {"t": "h1", "x": "Números"},
  {"t": "tabela", "cab": ["Mês", "Vendas", "Meta", "Variação"], "linhas": [["Julho", "R$ 12.500,50", "R$ 12.000,00", "4,2%"], ["Agosto", "R$ 13.100,00", "R$ 13.000,00", "0,8%"], ["Setembro", "R$ 15.900,00", "R$ 14.000,00", "13,6%"]], "legenda": "Tabela 1"},
  {"t": "ul", "itens": ["Treinar a equipe", "Rever preços"]}]}

print("== criar documentos")
RESP["v"] = json.dumps(DOC)
r = D.executar({"action": "criar", "formato": "word", "pedido": "relatório de vendas do trimestre", "nome": "Relatório: Vendas?"})
check("cria Word e responde em português", "Pronto!" in r and "DOCX" in r, r)
f = TD / "Jarvis" / "Relatório Vendas.docx"
check("nome do arquivo higienizado", f.exists(), list((TD / "Jarvis").iterdir()))
aud = E.auditar_docx(f)
check("NENHUMA letra com tamanho solto", aud["tamanhos_soltos"] == 0, aud)
check("só tamanhos do padrão", set(aud["tamanhos"]) <= set(float(v) for v in E.TAM.values()), aud["tamanhos"])
r2 = D.executar({"action": "criar", "formato": "docx", "pedido": "x", "nome": "Relatório: Vendas?"})
check("mesmo nome: não sobrescreve, cria '(2)'", (TD / "Jarvis" / "Relatório Vendas (2).docx").exists())
D.executar({"action": "criar", "formato": "docx", "pedido": "x", "nome": "Relatório: Vendas?", "substituir": "sim"})
check("substituir guarda backup", any((TD / "Jarvis" / ".jarvis_versoes").glob("*.bak")))
for fmt in ("pdf", "pptx", "xlsx", "html", "md", "txt"):
    r = D.executar({"action": "criar", "formato": fmt, "pedido": "x", "nome": f"teste {fmt}"})
    check(f"cria {fmt}", (TD / "Jarvis" / f"teste {fmt}.{fmt}").exists() and "Pronto" in r, r)
from openpyxl import load_workbook
wb = load_workbook(TD / "Jarvis" / "teste xlsx.xlsx")
ws = wb.worksheets[-1]
check("Excel: 'R$ 12.500,50' vira número com formato de moeda", ws["B2"].value == 12500.5 and "R$" in ws["B2"].number_format, (ws["B2"].value, ws["B2"].number_format))
check("Excel: '4,2%' vira percentual", abs(ws["D2"].value - 0.042) < 1e-9 and "%" in ws["D2"].number_format)
check("Excel: sem ** soltos", all("**" not in str(c.value) for w in wb.worksheets for row in w.iter_rows() for c in row if c.value))
check("alias: 'powerpoint' e 'planilha' funcionam", D._formato({"formato": "PowerPoint"}) == "pptx" and D._formato({"formato": "planilha"}) == "xlsx" and D._formato({"nome": "a.xls"}) == "xlsx")

print("== segurança")
r = D.executar({"action": "criar", "formato": "docx", "pedido": "x", "pasta": "C:\\Windows\\System32"})
check("não salva em pasta do sistema", "pasta do sistema" in r, r)
r = D.executar({"action": "criar", "formato": "docx", "pedido": "x", "pasta": str(D.BASE_DIR / "core")})
check("não salva dentro do código do Jarvis", "próprio Jarvis" in r, r)
autonomy.halt("teste"); r = D.executar({"action": "criar", "formato": "docx", "pedido": "x"}); autonomy.resume()
check("com 'para tudo' ativo, não cria nada", "Não posso" in r, r)
RESP["v"] = "isso não é json"
r = D.executar({"action": "criar", "formato": "docx", "pedido": "x"})
check("IA devolve lixo: avisa e não cria arquivo quebrado", "Não consegui montar" in r)

print("== código em qualquer linguagem")
PY_BAD = "def soma(a, b)\n    return a + b\n"
PY_OK = "# soma\ndef soma(a, b):\n    return a + b\n\nif __name__ == '__main__':\n    print(soma(2, 3))\n"
seq = iter(["```python\n" + PY_BAD + "```", "```python\n" + PY_OK + "```"])
D._llm = lambda prompt, timeout=90: next(seq)
r = D.executar({"action": "criar", "formato": "codigo", "linguagem": "python", "pedido": "função que soma", "nome": "soma"})
txt = (TD / "Jarvis" / "soma.py").read_text()
check("Python com erro: ele mesmo corrige e entrega válido", "def soma(a, b):" in txt and "```" not in txt and "sintaxe Python válida" in r, r)
D._llm = lambda p, timeout=90: "```java\npublic class Calculadora {\n    public static void main(String[] a) { System.out.println(1); }\n}\n```"
r = D.executar({"action": "criar", "formato": "codigo", "linguagem": "java", "pedido": "calculadora", "nome": "qualquer coisa"})
check("Java: arquivo recebe o nome da classe pública", (TD / "Jarvis" / "Calculadora.java").exists(), r)
D._llm = lambda p, timeout=90: '{"a": 1,}'
r = D.executar({"action": "criar", "formato": "json", "pedido": "config", "nome": "cfg"})
check("JSON inválido: avisa 'Atenção'", "Atenção" in r, r)
D._llm = lambda p, timeout=90: "SELECT 1;"
r = D.executar({"action": "criar", "formato": "codigo", "linguagem": "sql", "pedido": "teste", "nome": "q"})
check("SQL e outras linguagens funcionam", (TD / "Jarvis" / "q.sql").exists())
check("extensões: c#, powershell, kotlin", D.LINGUAGENS["c#"][0] == "cs" and D.LINGUAGENS["powershell"][0] == "ps1" and D.LINGUAGENS["kotlin"][0] == "kt")

print("== consertar Word bagunçado")
from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
bag = TD / "Jarvis" / "bagunca.docx"
d = Document()
for texto, tam, fonte, neg in [("RELATÓRIO FINAL", 22, "Comic Sans MS", True), ("Este é um texto normal que explica o assunto com detalhe suficiente para ser parágrafo.", 12, "Arial", False),
                               ("Introdução", 16, "Times New Roman", True), ("Outro parágrafo em tamanho diferente do resto do texto do documento todo.", 9, "Calibri", False),
                               ("", 11, "Arial", False), ("", 11, "Arial", False), ("", 11, "Arial", False),
                               ("- primeiro item da lista", 13, "Verdana", False), ("- segundo item da lista", 10, "Verdana", False),
                               ("Texto centralizado comprido que deveria estar alinhado à esquerda porque é um parágrafo longo de verdade, com várias linhas.", 14, "Arial", False)]:
    p = d.add_paragraph(); r = p.add_run(texto); r.font.size = Pt(tam); r.font.name = fonte; r.bold = neg
    if texto.startswith("Texto centralizado"): p.alignment = WD_ALIGN_PARAGRAPH.CENTER
t = d.add_table(rows=2, cols=2)
for i in range(2):
    for j in range(2):
        c = t.cell(i, j); c.paragraphs[0].add_run(f"c{i}{j}").font.size = Pt(8 + 3 * j + i)
d.save(bag)
antes = E.auditar_docx(bag)
r = D.executar({"action": "normalizar", "arquivo": "bagunca.docx"})
novo = TD / "Jarvis" / "bagunca (formatado).docx"
depois = E.auditar_docx(novo)
check("antes: muitos tamanhos misturados", len(antes["tamanhos"]) >= 7, antes["tamanhos"])
check("depois: poucos tamanhos, todos do padrão e nenhum solto", len(depois["tamanhos"]) <= 5 and depois["tamanhos_soltos"] == 0 and set(depois["tamanhos"]) <= set(float(v) for v in E.TAM.values()), depois)
dn = Document(novo)
est = {p.text.strip(): p.style.name for p in dn.paragraphs if p.text.strip()}
check("'RELATÓRIO FINAL' virou título de verdade", est["RELATÓRIO FINAL"].startswith("Heading"), est)
check("'Introdução' virou título", est["Introdução"].startswith("Heading"))
check("parágrafo normal ficou Normal", est["Este é um texto normal que explica o assunto com detalhe suficiente para ser parágrafo."] == "Normal")
check("'- item' virou lista de verdade, sem o hífen", est["primeiro item da lista"] == "List Bullet")
check("linhas vazias repetidas foram reduzidas", sum(1 for p in dn.paragraphs if not p.text.strip()) <= 1)
check("parágrafo longo centralizado voltou para a esquerda", [p for p in dn.paragraphs if p.text.startswith("Texto centralizado")][0].alignment is None)
check("tabela: cabeçalho padronizado", dn.tables[0].rows[0].cells[0].paragraphs[0].style.name == "Jarvis Tabela")
check("o original NÃO foi mexido", len(E.auditar_docx(bag)["tamanhos"]) == len(antes["tamanhos"]))
check("a resposta fala os números", str(len(antes["tamanhos"])) in r and "padrão" in r, r)

print("== modificar arquivo existente")
RESP2 = {"v": ""}
D._llm = lambda p, timeout=90: RESP2["v"]
RESP["v"] = json.dumps(DOC)
D._llm = lambda p, timeout=90: RESP["v"]
D.executar({"action": "criar", "formato": "docx", "pedido": "x", "nome": "contrato"})
RESP["v"] = json.dumps({"ops": [{"op": "substituir", "de": "18%", "para": "21%"},
                                {"op": "inserir_apos", "ancora": "Resumo", "blocos": [{"t": "p", "x": "Parágrafo **novo** logo depois do título."}]},
                                {"op": "acrescentar", "blocos": [{"t": "h1", "x": "Anexo"}, {"t": "tabela", "cab": ["A", "B"], "linhas": [["1", "2"]]}]}]})
r = D.executar({"action": "modificar", "arquivo": "contrato", "instrucao": "troque 18% por 21% e adicione um anexo"})
dm = Document(TD / "Jarvis" / "contrato.docx")
textos = [p.text for p in dm.paragraphs]
check("trocou o texto", any("21%" in t for t in textos) and not any("18%" in t for t in textos), textos)
i = textos.index("Resumo")
check("inseriu logo depois do título 'Resumo'", textos[i + 1].startswith("Parágrafo novo"), textos[i:i + 3])
check("acrescentou 'Anexo' no fim com tabela estilizada", "Anexo" in textos and len(dm.tables) >= 3)
check("continua só com tamanhos do padrão", E.auditar_docx(TD / "Jarvis" / "contrato.docx")["tamanhos_soltos"] == 0)
check("guardou versão anterior", any((TD / "Jarvis" / ".jarvis_versoes").glob("contrato.*")))
check("resposta menciona que dá para desfazer", "desfazer" in r, r)
RESP["v"] = json.dumps({"ops": []})
r = D.executar({"action": "modificar", "arquivo": "contrato.docx", "instrucao": "algo vago"})
check("instrução sem efeito: não mexe e avisa", "nada foi alterado" in r, r)
# código
(TD / "Jarvis" / "app.py").write_text("print('oi')\n")
seq = iter(["print('oi'\n", "def saudar(n):\n    print('oi', n)\n\nsaudar('Vini')\n"])
D._llm = lambda p, timeout=90: next(seq)
r = D.executar({"action": "modificar", "arquivo": "app.py", "instrucao": "crie uma função saudar"})
check("edita código; versão com erro é recusada e corrigida", "def saudar" in (TD / "Jarvis" / "app.py").read_text() and "adicionada" in r, r)
D._llm = lambda p, timeout=90: "print('oi'\n"
r = D.executar({"action": "modificar", "arquivo": "app.py", "instrucao": "quebre"})
check("se a IA só devolve código quebrado, o arquivo fica intacto", "def saudar" in (TD / "Jarvis" / "app.py").read_text() and "não mexi" in r, r)
check("acha arquivo só pelo nome parcial", D.achar_arquivo("contr") is not None and D.achar_arquivo("naoexiste") is None)
check("listar mostra arquivos", "contrato.docx" in D.executar({"action": "listar"}))
shutil.rmtree(TD, ignore_errors=True)
print(f"\n{ok} ok, {fail} falhas"); sys.exit(1 if fail else 0)
