# Atualização JARVIS — reconstrução 3D e reconhecimento de voz

## Laboratório 3D
- Novas formas `loft` e `sweep` para gerar volumes orgânicos, membros, ossos estilizados, costelas, tubos e carenagens a partir de seções e caminhos 3D.
- O prompt do laboratório agora exige análise de silhueta e proporções antes da geometria, construção por volumes principais, secundários e detalhes, e revisão da silhueta antes de abrir a cena.
- A orientação de qualidade vale para todos os assuntos, não apenas anatomia ou armaduras.
- Mantida a identidade monocromática branca e a interface JARVIS existente.

## Reconhecimento de voz e câmera
- A decisão de identidade aguarda um pouco mais de fala para melhorar a comparação.
- O reconhecimento facial pode observar movimento recente da região da boca, sem guardar imagens ou vídeo.
- A correspondência facial e o movimento da boca servem apenas como confirmação adicional para tolerar variações naturais de timbre/altura da voz.
- A voz cadastrada continua obrigatória: rosto ou movimento da boca nunca liberam o microfone sozinhos.
- Para usar a confirmação pela câmera, cadastre o rosto depois de cadastrar a voz, com boa iluminação e olhando para a webcam.

## Testes
- `python -m core.lab3d.selftest`
- Verificação de sintaxe Python (`py_compile`) dos módulos alterados.
