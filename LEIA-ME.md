# Jarvis — pacote completo (convívio + atualização 3)

Esta atualização NÃO mexe em microfone, filtro de ruído, configuração de áudio nem no jeito de falar do Jarvis
(só no IDIOMA, a pedido).

## Instalar
1. Feche o Jarvis (Ctrl+Shift+Esc > Detalhes > encerre qualquer `python.exe`/`pythonw.exe` que sobrou).
2. Copie o conteúdo desta pasta para dentro da pasta do Jarvis, **substituindo** os arquivos.
3. Nessa pasta, rode **na ordem**: `python aplicar_convivio.py` (só se NUNCA rodou antes) e depois `python aplicar_v3.py`.
   Os dois fazem backup, validam e restauram sozinhos se algo falhar. Rodar de novo não duplica nada.
4. Abra o Jarvis.

## O que a atualização 3 faz
| Pedido | Solução |
|---|---|
| Memória infinita de quem você apresenta | Rostos nunca expiram. As leituras da apresentação são "âncoras" que o aprendizado automático nunca substitui. Backup a cada pessoa nova/removida (e a cada 10 min), 30 dias. Se o arquivo principal corromper ou sumir, restaura sozinho. Cada pessoa também vai para a memória de longo prazo do Jarvis (*People in their life*): ele sabe quem é "Lu" em qualquer conversa. Para esquecer alguém é preciso CONFIRMAR, e aí a pessoa some também dos backups. |
| Falar sempre em português | Regra [LANGUAGE] reescrita: pt-BR sempre; transcrição ruim não é motivo para trocar de idioma (ele pede para repetir, em português); só muda se você pedir explicitamente ou pedir uma tradução. **Achei `identity.language = Arabic` na memória do Jarvis** (isso entra no prompt toda sessão e define o idioma dos resumos): corrigido para Portuguese (Brazil). |
| Desligar sem repetir | (1) Atalho local: "desliga", "pode desligar", "se desliga", "encerra"... desligam sem depender do modelo. "Desliga a luz / o computador / a música / isso" NÃO desligam o Jarvis. (2) Prompt: "desliga" = o Jarvis, sem perguntar "tem certeza"; "desligar o computador" é outra ferramenta. (3) Prazos curtos (resumo 5 s, tchau 10 s, áudio 6 s) e relógio de segurança de 25 s: antes podia levar quase 1 minuto e parecia que não tinha desligado. |
| Quem está falando (pela câmera) | Você na frente (sozinho ou com outras pessoas) = tudo que ouvir é seu. Só seu pai na frente por 3 s e você fora 6 s = trata pelo nome que você ensinou. Rosto desconhecido e você fora = responde normalmente e, no final, "Quem é você? Não te conheço no meu sistema, pode se apresentar, por favor?" (1 vez por visita). Ninguém na câmera por 15 s = volta a assumir que é você. |

## Escolhas minhas (dá para mudar)
- Conhecidos e desconhecidos podem conversar (hora, clima, música), mas **não** mexem no que é seu: mensagens, agenda,
  arquivos, contas, pagamentos, ações no computador. Nesse caso ele diz gentilmente que só o dono pode pedir isso.
- Quem fala é decidido **pela câmera, não pela voz**: se o seu pai falar de fora da câmera enquanto você está na frente,
  ele trata como você (como você pediu).
- Desligar o reconhecimento de quem fala: "Jarvis, desliga a identificação de quem fala" (`identificar_quem_fala`).
- Se o aviso silencioso de quem fala não funcionar no seu modelo, `nota_silenciosa` = não faz ele falar a nota.
  Veja em `memory/convivio_log.txt` a linha "nota de contexto (ok / não enviada)".

## Arquivos de dados (tudo local)
`memory/convivio.json`, `memory/convivio_rostos.npz`, `memory/convivio_backups/`, `memory/convivio_log.txt`.
Só vetores matemáticos de rosto, nunca fotos.
