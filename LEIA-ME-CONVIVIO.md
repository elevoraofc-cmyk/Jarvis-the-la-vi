# Jarvis: percebe quando você sai/volta e conhece as pessoas da casa (v2)

Não mexe em voz, microfone, respostas nem configuração de áudio.

## Atualizar (quem já aplicou a v1) — 1 minuto
1. Feche o Jarvis.
2. Copie o conteúdo desta pasta para dentro da pasta do Jarvis, **substituindo** os arquivos (`core/` e `plugins/`).
   Surgiu um arquivo novo: `plugins/convivio_saida.py`.
3. Abra o Jarvis. (Não precisa rodar `aplicar_convivio.py` de novo; se rodar, não duplica nada.)
   Quem NUNCA aplicou: rode `python aplicar_convivio.py` antes de abrir e depois diga "Jarvis, me conheça".
O que você já tinha guardado (seu rosto, as pessoas) continua. As regras antigas são trocadas pelas novas
automaticamente; o que você personalizou (silêncio, horas entre cumprimentos) fica.

## O que mudou
| Antes | Agora |
|---|---|
| Dizia "anotando sua saída" | Ferramenta nova `avisar_saida`, **silenciosa**: ele guarda e não comenta |
| Só considerava que você saiu após 90 s e só falava se ficasse fora 3+ min | Saiu = ~40 s sem ver seu rosto; fala se ficou fora 45 s ou mais |
| Voltou sem avisar = silêncio | Voltou sem avisar = "Já voltou, senhor? Que bom!" (sem perguntar nada) |
| Voltou avisando = pergunta | Igual, e mais natural: "Que bom que voltou, senhor! Como foi?" |
| Exigia 3 leituras do rosto | 2 leituras (você sentou) já bastam |
| Você de lado/olhando pra baixo podia contar como "saiu" | Rosto na câmera que ele não reconhece NÃO conta como saída |
| Limiar de reconhecimento igual para todos | Para você um pouco mais tolerante (luz ruim, ângulo), e ele aprende suas variações |
| Sem registro | `memory/convivio_log.txt`: 1 linha por minuto + SAIU / VOLTOU / FALEI / por que não falou |

## Como testar
1. Diga "vou na academia" (ele não deve comentar nada) e saia do alcance da câmera por 1 minuto.
2. Volte e sente de frente para a câmera. Em poucos segundos ele deve falar.
3. Se ficar mudo, abra `memory/convivio_log.txt` — ele diz o motivo (ex.: "quero falar mas não posso agora: ele está
   falando", "dono cadastrado = NÃO", "VOLTOU" ausente, etc.). Ou peça: "Jarvis, diagnóstico do convívio".

## Ajustes por voz
"Jarvis, desliga as boas-vindas quando eu volto sem avisar" (`saudar_volta_sem_aviso`), "silêncio das 22 às 8"
(`silencio`), "cumprimenta a cada 2 horas" (`horas_entre_saudacoes`).

## Privacidade (igual à v1)
Só o vetor do rosto (128 números), nunca foto; tudo local em `memory/convivio.json` e `memory/convivio_rostos.npz`;
só cadastra quem você apresenta; rosto desconhecido é ignorado e nada dele é guardado.

## Se a câmera não ligar
`python diagnostico_camera.py` (Jarvis fechado). Detalhes por tentativa em `config/camera_diagnostico.txt`.
