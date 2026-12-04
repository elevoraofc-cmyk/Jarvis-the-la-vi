"""
documentos — o Jarvis cria, modifica e arruma arquivos de qualquer tipo, com visual profissional.

Word, PDF, PowerPoint, Excel, HTML, Markdown, texto e código em qualquer linguagem (Python, Java, JS, C, SQL...).
O modelo descreve o CONTEÚDO; o design (tamanhos de letra, cores, tabelas, margens) vem de um sistema fixo, então
nada sai "escrito largado" nem com letras de tamanhos misturados.
"""
from __future__ import annotations

from core import documentos as _d

PLUGIN = {
    "name": "documentos",
    "description": (
        "Creates, edits and fixes FILES with professional formatting: Word (docx), PDF, PowerPoint (pptx), Excel (xlsx), "
        "HTML, Markdown, text, and source CODE in any language (python, java, javascript, c, c++, c#, go, sql, bat, "
        "powershell...). Use it whenever the user asks to make/write/create/edit/fix a document, report, essay, resume, "
        "letter, contract, worksheet, spreadsheet, table, presentation/slides, PDF, or a code file. "
        "action=criar: pass pedido = a rich description of what must be in the file (topic, audience, sections, data, "
        "tone; include every detail the user said) and formato (word/docx, pdf, powerpoint/pptx, excel/xlsx, html, md, txt, or "
        "codigo with linguagem=python|java|...). The tool writes the content and applies a fixed design system, so NEVER "
        "ask about font sizes and never dump raw text into files with another tool. Optional: nome, tema "
        "(profissional|moderno|classico|escolar), tamanho (curto|medio|longo), pasta (default Documentos/Jarvis), "
        "abrir=nao to not open it. "
        "action=modificar: arquivo (name or path) + instrucao (what to change: replace text, add a section, delete "
        "something, rewrite part of a code file...). It keeps a backup. "
        "action=normalizar: 'arruma a formatação', 'deixa bonito', 'as letras estão de tamanhos diferentes': arquivo=; fixes "
        "mixed font sizes, fake headings, lists, tables (docx/pptx/xlsx). "
        "action=abrir / listar. For running or debugging code use code_helper; for whole multi-file projects use dev_agent. "
        "After it succeeds, tell the user in one short sentence what was created and where."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "criar | modificar | normalizar | abrir | listar | temas"},
            "formato": {"type": "STRING", "description": "docx/word | pdf | pptx/powerpoint/slides | xlsx/excel/planilha | html | md | txt | codigo"},
            "pedido": {"type": "STRING", "description": "Rich description of the content to create (criar)."},
            "nome": {"type": "STRING", "description": "File name or title (without folder)."},
            "linguagem": {"type": "STRING", "description": "For code: python, java, javascript, c, c++, c#, go, sql, bat, powershell, kotlin, php..."},
            "arquivo": {"type": "STRING", "description": "Existing file name or path (modificar, normalizar, abrir)."},
            "instrucao": {"type": "STRING", "description": "What to change in the existing file (modificar)."},
            "tema": {"type": "STRING", "description": "profissional | moderno | classico | escolar"},
            "tamanho": {"type": "STRING", "description": "curto | medio | longo (criar)"},
            "pasta": {"type": "STRING", "description": "Folder or shortcut: desktop, downloads, documents. Default: Documentos/Jarvis."},
            "abrir": {"type": "STRING", "description": "sim (default for documents) or nao."},
            "substituir": {"type": "STRING", "description": "sim to overwrite a file with the same name (a backup is kept)."},
            "blocos": {"type": "STRING", "description": "Optional: ready-made JSON blocks; normally leave empty."},
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        return _d.executar(dict(parameters or {}))
    except Exception as e:                      # noqa: BLE001
        return f"documentos falhou: {e}"
