"""Roda TODOS os testes do Jarvis numa CÓPIA temporária (a sua pasta nunca é tocada).

    python tests/rodar_todos.py

Os testes criam e apagam arquivos de estado (hábitos, permissões, rostos de teste...). Por isso eles rodam numa cópia
limpa, que é apagada no final. Pode rodar quantas vezes quiser.
"""
import os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="jarvis_testes_"))
try:
    copia = tmp / "Jarvis"
    shutil.copytree(RAIZ, copia, ignore=shutil.ignore_patterns("node_modules", "whatsapp", "__pycache__", ".git", "*.zip", "workshop"))
    for f in ("autonomy.json", "audit_log.jsonl", "HALT", "habits.json", "tela_config.json", "convivio.json", "convivio_rostos.npz",
              "convivio_log.txt", "mind_state.json", "ideias.json", "diario_jarvis.md"):
        (copia / "memory" / f).unlink(missing_ok=True)
    shutil.rmtree(copia / "memory" / "convivio_backups", ignore_errors=True)
    total_ok = total_falhas = 0
    print(f"{'teste':<18}{'resultado':<22}{'tempo'}")
    for t in sorted((copia / "tests").glob("test_*.py")):
        ini = time.time()
        r = subprocess.run([sys.executable, str(t)], cwd=copia, capture_output=True, text=True, timeout=600,
                           env={**os.environ, "QT_QPA_PLATFORM": os.environ.get("QT_QPA_PLATFORM", "offscreen")})
        m = re.findall(r"(\d+) ok, (\d+) falhas", r.stdout)
        ok_, fa = (int(m[-1][0]), int(m[-1][1])) if m else (0, 1)
        total_ok, total_falhas = total_ok + ok_, total_falhas + fa
        print(f"{t.stem:<18}{(str(ok_) + ' ok, ' + str(fa) + ' falhas'):<22}{time.time() - ini:.1f}s")
        if fa or not m:
            print("\n".join("    " + l for l in (r.stdout + r.stderr).splitlines() if "FALHA" in l or "Traceback" in l or "Error" in l)[:1500])
    print(f"\nTOTAL: {total_ok} ok, {total_falhas} falhas")
    sys.exit(1 if total_falhas else 0)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
