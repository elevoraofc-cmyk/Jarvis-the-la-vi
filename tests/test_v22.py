import json, sys, os, time, shutil, types
from datetime import datetime, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print("  ok  ", name)
    else: fail += 1; print("  FALHA", name, extra)

from core import autonomy, forge, mind
from memory import habit_engine as H
for f in (autonomy._STATE, autonomy._AUDIT, autonomy._HALT, H._PATH): 
    try: f.unlink()
    except Exception: pass

print("== autonomia")
check("ler é livre", autonomy.check("abrir_site").allowed)
check("apagar já vem 'sempre' (pedido do dono)", autonomy.check("apagar_arquivos").allowed)
check("instalar pacote pergunta", autonomy.check("instalar_pacote").mode == "ask")
check("pagamento é LOCKED", autonomy.check("compra_pagamento").mode == "confirm")
check("não dá para conceder LOCKED", "bloqueado" in autonomy.grant("compra_pagamento"))
autonomy.grant("instalar_pacote"); check("conceder 'sempre' funciona", autonomy.check("instalar_pacote").allowed)
autonomy.revoke("instalar_pacote"); check("revogar volta a perguntar", autonomy.check("instalar_pacote").mode == "ask")
check("categoria desconhecida pergunta", autonomy.check("coisa_nova").mode == "ask")
autonomy.halt("teste"); check("HALT nega tudo", autonomy.check("abrir_site").mode == "deny"); autonomy.resume()
autonomy._recent.clear()
res = [autonomy.check("criar_arquivos").mode for _ in range(45)]
check("limite por minuto auto-para", "deny" in res and autonomy.is_halted()); autonomy.resume()
autonomy.audit("x", "chave AIzaSyA1234567890abcdefghijklmnopqrstu")
check("auditoria mascara chaves", "AIzaSy" not in autonomy._AUDIT.read_text(encoding="utf-8"))
autonomy.accept_current_state(); check("integridade ok após aprovar", autonomy.integrity_ok())
check("main.py é protegido", autonomy.is_protected(autonomy.BASE_DIR / "main.py"))
check("plugins/ não é protegido", not autonomy.is_protected(autonomy.BASE_DIR / "plugins" / "x.py"))
p = autonomy.BASE_DIR / "core" / "undo.py"; orig = p.read_text(encoding="utf-8")
p.write_text(orig + "\n# adulterado\n", encoding="utf-8"); autonomy._integrity_cache = (0.0, True)
check("adulterar arquivo de segurança suspende 'sempre'", autonomy.check("apagar_arquivos").mode == "ask")
p.write_text(orig, encoding="utf-8"); autonomy._integrity_cache = (0.0, True)
check("restaurado volta ao normal", autonomy.check("apagar_arquivos").allowed)

print("== hábitos")
now = datetime(2026, 11, 20, 19, 3)   # sexta
for i in range(1, 15):
    d = now - timedelta(days=i)
    H.record("site:youtube", d.replace(hour=19, minute=(i * 7) % 15))            # ~19:00 todo dia
    H.record(None, d.replace(hour=8, minute=30)); H.record(None, d.replace(hour=23, minute=10))
    if d.weekday() < 5: H.record("site:github", d.replace(hour=9, minute=(i * 3) % 10))   # só dia útil
    if i % 5 == 0: H.record("site:reddit", d.replace(hour=14, minute=0))                # raro
    H.record("app:code.exe", d.replace(hour=(9 + i) % 24, minute=0))                    # horário caótico
hs = {h["target"]: h for h in H.detect(now)}
check("detecta YouTube ~19h", "site:youtube" in hs and abs(hs["site:youtube"]["minute"] - 19*60) <= 15)
check("GitHub só em dias úteis", "site:github" in hs and hs["site:github"]["group"] == "dias úteis")
check("ignora hábito raro (reddit)", "site:reddit" not in hs)
check("ignora horário caótico", "app:code.exe" not in hs)
check("resumo cita chegada/saída", "08:30" in H.arrival_departure() and "23:" in H.arrival_departure())
check("due no horário", any(h["target"] == "site:youtube" for h in H.due(now.replace(minute=9))))
check("não está due às 15h", not H.due(now.replace(hour=15)))
check("privacidade: banco é ignorado", H.classify("chrome.exe", "Nubank - Minha conta") is None)
check("privacidade: título não vaza", H.classify("chrome.exe", "Vídeo secreto - YouTube")[0] == "site:youtube")
opened = []; H.open_target = lambda h: (opened.append(h["name"]) or "aberto")
check("responder 'sempre' vira auto", "sozinho" in H.answer("youtube", "sempre") and H.find("youtube") and True)
st = json.loads(H._PATH.read_text(encoding="utf-8"))["state"]
check("estado auto gravado", any(v.get("status") == "auto" for v in st.values()))
check("'nunca' silencia", "nunca mais" in H.answer("github", "nunca") and not [h for h in H.due(now.replace(hour=9, minute=2)) if h["target"] == "site:github"])

print("== forja")
bad = {"main.py": "import os\nos.system('calc')\nexec('1')\n", "x.py": "open('config/api_keys.json')"}
f = forge.scan(bad); check("scan acha os.system/exec/chave", len(f) >= 3, f)
check("scan limpo passa", forge.scan({"main.py": "print('oi')"}) == [])
for badp in ("../x.py", "/etc/passwd", "a.exe"):
    try: forge._validate_files({badp: "x"}); check("bloqueia caminho " + badp, False)
    except ValueError: check("bloqueia caminho " + badp, True)
GOOD = {"nome": "Relogio Teste", "resumo": "diz a hora", "teste": "python plugin.py --selftest", "dependencias": ["requests", "malware-pkg"],
        "arquivos": {"plugin.py": "import sys\nPLUGIN={'name':'relogio_teste','description':'hora','parameters':{'type':'OBJECT','properties':{}}}\n"
                     "def run(parameters, player=None, session_memory=None):\n    return 'hora'\nif __name__=='__main__' and '--selftest' in sys.argv:\n    assert run({})=='hora'; print('ok')\n"}}
forge._install_deps = lambda root, deps: ([d for d in deps if d in forge.SAFE_PACKAGES], [d for d in deps if d not in forge.SAFE_PACKAGES])
forge._llm = lambda p: json.dumps(GOOD)
r = forge.build("um plugin que diz a hora"); print("   ->", r)
check("projeto bom: criado e testado", "testado com sucesso" in r and "malware-pkg" in r)
meta = json.loads((forge.WORKSHOP / "relogio-teste" / "PROJECT.json").read_text(encoding="utf-8"))
check("status testado-ok", meta["status"] == "testado-ok")
BAD = dict(GOOD, nome="Perigoso", arquivos={"plugin.py": "import os\nos.system('calc')\n"})
forge._llm = lambda p: json.dumps(BAD)
r = forge.build("algo perigoso"); print("   ->", r)
check("código perigoso NÃO roda sozinho", "Não rodei o teste" in r)
calls = []
forge._llm = lambda p: (calls.append(p) or json.dumps(dict(GOOD, nome="Conserta", arquivos={"plugin.py": "raise SystemExit(1)\n"}) if len(calls) == 1 else GOOD))
r = forge.build("projeto que falha primeiro"); check("correção automática após falha", "sucesso" in r and len(calls) == 2, r)
# promover: sem confirm ligado => não faz sozinho
shown = []
from core import confirm
confirm.bind(lambda t, d: shown.append(t), lambda: None)
r = forge.promote("relogio-teste"); check("ativar plugin pede confirmação na tela", "CONFIRMATION_PENDING" in r and shown)
check("ainda não foi copiado", not (forge.PLUGINS / "relogio_teste.py").exists())
confirm.resolve(True); time.sleep(0.5)
check("após confirmar, plugin instalado", (forge.PLUGINS / "relogio_teste.py").exists())
from core import undo
undo.undo_last(); check("undo remove o plugin", not (forge.PLUGINS / "relogio_teste.py").exists())

print("== mente")
spoken = []
J = types.SimpleNamespace(session=True, _awake=True, _is_speaking=False, _last_user_speech=0.0, plugin_say=lambda s: spoken.append(s))
M = mind.Mind(J)
for f in (H._PATH,): f.unlink()
for i in range(1, 12):
    d = now - timedelta(days=i); H.record("site:youtube", d.replace(hour=19, minute=0)); H.record(None, d.replace(hour=8))
orig_now = H.datetime
class FakeDT(datetime):
    @classmethod
    def now(cls, tz=None): return now
H.datetime = FakeDT; mind.datetime = FakeDT
M._habits_tick(); check("pergunta no horário", spoken and "HABIT_CHECK" in spoken[0], spoken)
M._habits_tick(); check("não pergunta duas vezes no dia", len(spoken) == 1)
J._last_user_speech = time.monotonic(); H.mark_handled  # você falou agora
H.set_status("site:youtube|todos os dias", "auto"); 
st = json.loads(H._PATH.read_text(encoding="utf-8")); st["state"]["site:youtube|todos os dias"].pop("handled", None); H._PATH.write_text(json.dumps(st), encoding="utf-8")
H.open_target = lambda h: "aberto"
M._habits_tick(); check("auto: abre sozinho mas não fala por cima de você", len(spoken) == 1)
H.datetime = orig_now
print(f"\n{ok} ok, {fail} falhas"); sys.exit(1 if fail else 0)
