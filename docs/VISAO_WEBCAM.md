# Visão contínua da webcam — JARVIS

## O que mudou

- O JARVIS tenta ativar a webcam automaticamente quando inicia no modo Gemini Live.
- A webcam permanece aberta em segundo plano; a imagem **não substitui o HUD** e não aparece como vídeo na interface.
- O programa mantém em memória apenas o quadro mais recente, comprimido.
- O quadro só é enviado ao Gemini quando o JARVIS recebe uma solicitação de análise visual pela conversa. Exemplo: “JARVIS, o que estou segurando?” ou “identifique este objeto”.
- “JARVIS, desligue a câmera” chama `close_camera`, encerra a captura e libera o dispositivo.
- “JARVIS, ligue/ative a câmera” chama `open_camera`.
- Ao fechar a janela do JARVIS, a captura é encerrada.

## Requisitos e limitações

- A visão funciona no **Gemini Live**. O Economy Brain não recebe imagens e, por isso, não inicia a webcam.
- O Windows pode pedir permissão para usar a câmera. Se outro aplicativo estiver usando a webcam em modo exclusivo, feche-o e reinicie o JARVIS.
- A webcam ativa não significa análise automática contínua: para evitar enviar vídeo sem necessidade e consumir a cota da API, o JARVIS analisa um quadro quando você pede para olhar/identificar algo.
- A câmera pode ter um LED físico que acende enquanto o dispositivo está ativo. Não tente ocultar ou contornar esse indicador.
- Se a câmera não iniciar, confira **Configurações do Windows → Privacidade e segurança → Câmera** e permita o acesso a aplicativos da área de trabalho.

## Teste rápido

1. Abra o JARVIS usando Gemini Live.
2. Confira no log do JARVIS a mensagem `Visão da webcam ativa em segundo plano`.
3. Mostre um objeto para a webcam e pergunte: “O que estou segurando?”
4. Diga “desligue a câmera”; o log deve informar `Webcam desligada`.
5. Diga “ative a câmera” para reabrir.

## Observação sobre arquivos de configuração

Este pacote atualizado não inclui chaves de API, tokens OAuth, bancos de dados locais ou perfis de voz privados. Copie os arquivos pessoais da pasta `config` e os bancos de dados de sua instalação antiga para a nova pasta, sem sobrescrever os arquivos de código atualizados.


## Ajustes de rastreamento (15/11/2026)
- Os gestos 3D reutilizam a webcam que o JARVIS já mantém aberta.
- O ponteiro 3D usa o quadro completo da webcam, sem margem e sem espelhamento adicional; cima/baixo seguem a posição da mão na imagem.
- A resposta do ponteiro foi acelerada e a simulação não é mais desacelerada durante o rastreamento.
- A captura foi ajustada para 640x480 visando reduzir carga e latência. A detecção foi flexibilizada para ambientes escuros; iluminação física ainda pode ser necessária se a câmera não captar informação suficiente.
