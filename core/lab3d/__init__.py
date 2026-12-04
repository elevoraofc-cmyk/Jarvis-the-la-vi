"""JARVIS 3D LAB — laboratório de simulações 3D com controle por gestos.

Camadas (cada uma testável sem interface gráfica):
  math3d / primitives / scene / render   motor 3D em numpy (sem OpenGL, sem GPU)
  generators                              cenas prontas + construtor de cena livre (JSON)
  gestures                                pinça, histerese, suavização, duas mãos
  interaction                             seleção, arrasto, lixeira, desfazer, modos
  tracker                                 mãos via MediaPipe, lendo a câmera JÁ aberta
  window                                  janela PyQt6 e lixeira
"""
