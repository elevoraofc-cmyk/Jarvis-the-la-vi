# JARVIS 3D LAB — simulações 3D com controle por gestos

Laboratório 3D com uma identidade visual universal: HUD de metal escuro, aço azulado e ciano aplicado a TODAS as
simulações, sem depender do tema do modelo. O assunto 3D mantém materiais apropriados; a moldura, os painéis, a grade,
os indicadores, a seleção e a lixeira seguem sempre o mesmo design. O Sistema Solar também usa contornos monocromáticos
e nomes visíveis, sem as cores originais dos planetas. Você seleciona, arrasta, gira e descarta objetos com **pinça**.

Nada do JARVIS foi recriado ou removido. Arquivos novos: `core/lab3d/` e `plugins/lab3d.py`
(o loader de plugins já o encontra sozinho). Único arquivo existente alterado:
`actions/screen_processor.py` (ver "Câmera").

## Instalar
```
pip install mediapipe        # (PyQt6, numpy, opencv e pillow já estão no requirements)
```
Na primeira ativação dos gestos o JARVIS baixa o modelo de mãos do MediaPipe (~8 MB) para
`config/models/hand_landmarker.task`. Sem internet: baixe
`https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task`
e salve nesse caminho.

## Simulações de qualquer tema + modelos públicos

O laboratório não fica restrito aos geradores prontos. Peça temas novos normalmente — por exemplo,
"crie uma armadura futurista inspirada em um herói de cinema", "monte um esqueleto humano didático",
"faça um motor específico", "recrie um veículo", "mostre uma estação espacial" ou qualquer outro
objeto/cena. O JARVIS deve pesquisar referências visuais e técnicas, decompor o assunto em partes
reconhecíveis e montar uma cena detalhada com peças selecionáveis. Se não houver um modelo pronto, o modelo de linguagem deve obrigatoriamente construir a cena do zero usando geometria
procedural: pesquisar referências, decompor o assunto em subpeças reconhecíveis, gerar o JSON completo e chamar o
laboratório novamente com essa cena. Não pode responder que não sabe criar do zero nem tratar a lista de geradores como
uma lista de assuntos permitidos. O número e a complexidade das peças devem acompanhar o objeto pedido.

Quando encontrar um modelo 3D público adequado, o JARVIS pode importar **OBJ** ou **ZIP contendo OBJ**
por URL HTTPS direta, depois de verificar a origem e a licença. O arquivo é armazenado em
`config/models/imported/`. Não são suportados ainda GLB/GLTF, FBX, Blender (.blend) ou arquivos que
exijam login/pagamento; nesses casos, o JARVIS deve criar uma versão procedural em vez de fingir
que importou o arquivo. A disponibilidade de um modelo depende da existência de download público,
da licença e da compatibilidade do formato.

## Como usar (voz)
| Você diz | O que acontece |
|---|---|
| "Crie uma simulação do sistema solar" (cidade, floresta tropical, motor de combustão, molécula de água/benzeno…, DNA, prédio, planta baixa de hospital, aeroporto, usina hidrelétrica, pirâmides/Eiffel/Cristo/Coliseu) | abre a simulação |
| "Crie uma representação 3D de [qualquer coisa]" | o JARVIS pesquisa referências e monta uma cena detalhada; importa OBJ/ZIP público compatível quando houver, ou cria geometria procedural aproximada |
| "Quero controlar com as mãos" / "ative o controle gestual" / "observe meus movimentos" | liga os gestos |
| "Desative o controle por gestos" | desliga (nenhum processamento) |
| "Selecione Marte", "aumente o tamanho", "rotacione 90 graus", "mova para a direita" | comandos por voz |
| "Remova o objeto selecionado" / "desfaça a última exclusão" | lixeira / desfazer |
| "Modo rotação / escala / 2D / 3D", "selecione o componente" | modos |
| "Reinicie a simulação", "encerre a simulação" | |

## Gestos
* **Pinça sobre um objeto** → seleciona só aquele objeto (uma árvore = tronco + copa; um planeta = só o planeta).
  Mova a mão: ele acompanha, **sem pular** (a posição é ancorada no momento da pinça). Abra os dedos: solta e fica ali.
* **Pinça no espaço vazio** → gira a visão. Pinça rápida no vazio → limpa a seleção.
* **Duas mãos em pinça**: afastar = amplia, aproximar = reduz, girar as mãos = gira o objeto (ou a visão, sem seleção).
* **Modo 3D**: aproximar/afastar a mão da câmera traz/leva o objeto em profundidade. **Modo 2D**: plano horizontal.
  **ROTAÇÃO**: arrastar gira. **ESCALA**: mão para cima/baixo amplia/reduz.
* Com as mãos na tela a simulação fica em câmera lenta (25%) para ser possível pegar planetas em órbita.
* **Lixeira** (canto inferior direito, em toda simulação): ao levar um objeto até ela a tampa abre e o objeto fica
  vermelho; soltar **dentro** (e ter ficado ali ~0,3 s) o descarta com animação. Sair antes de soltar fecha a
  tampa sem excluir nada. "Desfazer" devolve o objeto **onde ele estava antes de ser arrastado**, com todas as propriedades.

Estabilidade: histerese (fecha a pinça abaixo de 30%, só abre acima de 52% do tamanho da mão), filtro One Euro,
zona morta contra tremor e tolerância de 0,4 s a perdas de rastreio. Limiares em `core/lab3d/gestures.py` e
`interaction.py` (`DEFAULTS` / `DEFAULT_CFG`); podem ser sobrescritos em `config/lab3d.json` → `"gestos": {...}`.

## Câmera
Não existe segunda câmera. O JARVIS já mantém uma câmera aberta (`actions/screen_processor.py`). Foram
acrescentadas só duas funções (`camera_boost`, `latest_bgr_frame`): com os gestos **desativados** o
comportamento é exatamente o original; ativados, a mesma câmera passa a entregar quadros crus (~26/s em vez de ~12/s)
e o JPEG para a visão do Gemini é atualizado com menos frequência.

## Teste
```
python -m core.lab3d.selftest --png saida
```
63 verificações com mãos sintéticas (ruído, perdas de rastreio): seleção, arrasto, soltura, rotação, escala, duas mãos,

## Honestidade técnica
* Motor próprio por software (numpy + QPainter), como o avatar: sem OpenGL, sem dependência nova, offline. Three.js /
  WebGL / React Three Fiber exigiriam embutir um navegador (QtWebEngine) e uma ponte JS para cada quadro de gestos.
  Visual "holograma": faces translúcidas, contornos, sombra de contato (não são sombras projetadas), texturas procedurais
  por face (não são imagens).
* Para locais e construções reais o JARVIS usa a pesquisa na web e monta a cena a partir dos fatos; ela é sempre
  marcada como **aproximada**. Nada é apresentado como modelo oficial.
* Molécula: biblioteca de 9 moléculas com geometria de referência; outras exigem coordenadas informadas (marcadas aproximadas).
* Importação externa: somente OBJ ou ZIP com OBJ via HTTPS; formatos e repositórios sem download público compatível ficam sujeitos a aproximação procedural.
