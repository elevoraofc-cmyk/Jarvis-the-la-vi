"""Por que a câmera não liga? Rode com o Jarvis FECHADO:  python diagnostico_camera.py
Não grava nada e não envia nada. Use --fechar para encerrar cópias escondidas do Jarvis."""
import sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def jarvis_rodando():
    try:
        import psutil
    except Exception:
        return None
    out = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            if (p.info["name"] or "").lower() in ("python.exe", "pythonw.exe", "python", "python3") and \
                    any(str(a).lower().endswith("main.py") for a in (p.info["cmdline"] or [])[1:]):
                out.append(p)
        except Exception:
            pass
    return out


def privacidade():
    """Windows: o acesso à câmera está liberado? -> lista de problemas."""
    try:
        import winreg
    except Exception:
        return []
    base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam"
    prob = []
    for sub, nome in (("", "câmera (geral)"), (r"\NonPackaged", "apps de área de trabalho")):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base + sub) as k:
                v = winreg.QueryValueEx(k, "Value")[0]
                if str(v).lower() != "allow":
                    prob.append(f"Acesso à câmera BLOQUEADO em {nome}. Configurações > Privacidade e segurança > Câmera.")
        except Exception:
            pass
    return prob


def sondar():
    import cv2
    ach = []
    for nome, be in (("DirectShow", getattr(cv2, "CAP_DSHOW", 0)), ("MediaFoundation", getattr(cv2, "CAP_MSMF", 0))):
        for i in range(4):
            cap = cv2.VideoCapture(i, be)
            if not cap.isOpened():
                cap.release(); continue
            ok = False
            for _ in range(15):
                ok, fr = cap.read()
                if ok and fr is not None:
                    break
                time.sleep(0.1)
            cap.release()
            ach.append((i, nome, ok))
    return ach


def main():
    achados = []
    procs = jarvis_rodando()
    if procs:
        if "--fechar" in sys.argv:
            for p in procs:
                try:
                    p.terminate()
                except Exception:
                    pass
            print(f"Fechei {len(procs)} cópia(s) do Jarvis. Rode de novo.")
            return
        achados.append(f"HÁ {len(procs)} JARVIS RODANDO (PIDs {[p.pid for p in procs]}). Uma cópia escondida segura a "
                       "câmera e o microfone. Rode: python diagnostico_camera.py --fechar")
    achados += privacidade()
    try:
        import cv2
        print("OpenCV", cv2.__version__)
        r = sondar()
        for i, nome, ok in r:
            print(f"  câmera índice {i} / {nome}: {'imagem OK' if ok else 'abriu mas sem imagem (preta/ocupada)'}")
        if not r:
            achados.append("NENHUMA câmera abriu. Tecla/chave de privacidade do notebook? Outro app (Zoom, Discord, "
                           "Teams, app Câmera) usando? Driver da câmera no Gerenciador de Dispositivos?")
        elif not any(ok for *_, ok in r):
            achados.append("A câmera abre mas não entrega imagem: provavelmente em uso por outro app ou tampa/chave fechada.")
    except ImportError:
        achados.append("OpenCV não instalado neste Python: pip install opencv-python")
    print()
    print("\n".join("• " + a for a in achados) if achados else "Nenhum problema encontrado: câmera e permissões estão ok.")


if __name__ == "__main__":
    main()
