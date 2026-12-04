"""
Teste e escolha de microfone e alto-falante do JARVIS.

Roda no console: toca um som em cada saída (você diz qual ouviu) e mede o
volume de cada microfone enquanto você fala. Salva as escolhas em
config/api_keys.json, que é o que o JARVIS lê ao abrir.
"""
import sys
import time

import numpy as np
import sounddevice as sd

from core import audio_devices
from memory.config_manager import (
    get_input_device, get_output_device, save_input_device, save_output_device,
)

RATE_IN, RATE_OUT = 16000, 24000
audio_devices.configure(RATE_IN, RATE_OUT)


def beep(dev):
    t = np.arange(int(RATE_OUT * 1.2)) / RATE_OUT
    x = (0.35 * np.sin(2 * np.pi * 523 * t) * 32767).astype("int16")
    with sd.RawOutputStream(samplerate=RATE_OUT, channels=1, dtype="int16", device=dev) as st:
        st.write(x.tobytes())


def level(dev, secs=3.0):
    rec = sd.rec(int(RATE_IN * secs), samplerate=RATE_IN, channels=1, dtype="int16", device=dev)
    sd.wait()
    return float(np.sqrt(np.mean(rec.astype(np.float32) ** 2)))


def ask(msg):
    return input(msg).strip().lower()


def main():
    print("=== SAÍDA (alto-falante) ===")
    print(f"Salvo hoje: {get_output_device() or 'padrão do Windows'}\n")
    outs = audio_devices.list_devices("output", refresh=True)
    chosen_out = None
    for name in [""] + [n for n in outs]:
        label = name or "PADRÃO DO WINDOWS"
        if ask(f"Tocar um som em: {label} ? [Enter = tocar, p = pular] ") == "p":
            continue
        try:
            beep(audio_devices.resolve(name, "output"))
        except Exception as e:
            print(f"   não abriu: {e}")
            continue
        if ask("   Você OUVIU? [s/n] ") == "s":
            chosen_out = name
            break
    if chosen_out is not None:
        save_output_device(chosen_out)
        print(f"-> saída salva: {chosen_out or 'padrão do Windows'}\n")
    else:
        print("-> nenhuma saída funcionou. Veja o volume do Windows / app em 'Mixer de volume'.\n")

    print("=== ENTRADA (MICROFONE DO COMPUTADOR) ===")
    print("Microfones de webcam/câmera não aparecem nesta lista.\n")
    ins = audio_devices.list_devices("input", refresh=True)
    if not ins:
        print("Nenhum microfone físico do computador foi encontrado.")
    else:
        for i, name in enumerate(ins, 1):
            print(f"  {i}. {name}")
        raw = ask("Digite o número do microfone que fica no computador (ou Enter para testar o primeiro): ")
        try:
            pick = int(raw) - 1 if raw else 0
        except ValueError:
            pick = -1
        if 0 <= pick < len(ins):
            name = ins[pick]
            dev = audio_devices.resolve(name, "input")
            print(f"\nFale normalmente por 5 segundos no microfone: {name}")
            try:
                lv = level(dev, secs=5.0)
                print(f"Volume captado: {lv:.0f} ({'OK' if lv > 180 else 'muito baixo/sem sinal'})")
                if lv > 180 and ask("Salvar ESTE microfone no JARVIS? [s/n] ") == "s":
                    save_input_device(name)
                    print(f"-> microfone do computador salvo: {name}")
                else:
                    print("-> escolha não alterada; tente outro microfone da lista.")
            except Exception as e:
                print(f"Não consegui testar esse microfone: {e}")
        else:
            print("Número inválido; nenhuma alteração feita.")
    print("\nPronto. Abra o JARVIS de novo.")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"Erro: {e!r}")
    input("\nEnter para fechar…")
