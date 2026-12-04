# JARVIS — presença proativa (v21)

- A câmera integrada é iniciada pelo fluxo já existente quando o JARVIS abre.
- A detecção de presença roda localmente e usa o detector OpenCV de face frontal **somente para detectar presença**, sem identificar quem é a pessoa.
- Nenhuma imagem, rosto, vetor biométrico ou nome é armazenado por esse módulo.
- O primeiro rosto detectado estabelece a presença inicial sem cumprimento.
- Após 5 minutos sem detectar presença e ao detectar retorno, pode emitir um cumprimento breve, desde que o JARVIS esteja acordado, conectado e não esteja falando.
- Após 20 minutos de ausência, usa um cumprimento de retorno mais longo.
- Há um intervalo de 15 minutos entre cumprimentos e um prazo de 60 segundos para o cumprimento pendente, para evitar interrupções.
- A câmera e a detecção ficam ativas somente enquanto o JARVIS está aberto. A webcam deve ser desligada pelo controle de câmera ou ao fechar o programa.

**Privacidade:** este módulo não faz reconhecimento/identificação biométrica de pessoas privadas. Os cumprimentos são neutros, sem afirmar que reconheceu a identidade de alguém.
