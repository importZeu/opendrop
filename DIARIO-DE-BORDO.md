<!-- Diário de bordo do fork do OpenDrop — Ink Boat.
     Cópia compartilhável da nota do vault do Obsidian, para o relatório do grupo. -->

# Diário de bordo — tensiometria de gota pendente (fork do OpenDrop)

> [!abstract] Em uma linha
> Em seis dias o OpenDrop do experimento saiu de "só abre PNG, não gira, não copia números" para um
> build próprio (3.7.0, 07.12.26, build `0cbfa5e`) com rotação/contraste por imagem, régua, escala
> calibrável à mão e uma medição de agulha que finalmente concorda com a física — e o caminho até
> aqui tem tantos erros instrutivos quanto acertos.

Esta nota é **material bruto para o relatório individual**: sintomas, hipóteses, o que foi medido,
o que foi revertido e por quê. O guia de uso do programa é outro documento
([FORK-INKBOAT.md](FORK-INKBOAT.md)); aqui interessa o **processo**.

## Contexto do experimento

- Medida: **tensão superficial / interfacial** por gota pendente (perfil Young–Laplace).
- Amostras: fluidos do grupo (esmalte, sabão, nanquim, álcool), fotografados em `_MG_82xx.png`,
  ~5202×3464 px, gota pendurada numa agulha de **0,715 mm**.
- Ferramenta de origem: **OpenDrop** (`jdber1/opendrop`, GPLv3, Python + GTK3), usado no Windows a
  partir de um build congelado (PyInstaller). O grupo entrega o `.exe` para colegas que não programam.
- Restrição prática que guiou todo o trabalho: **o número tem que sair hoje**, para gente que só
  sabe dar duplo clique — não dava para trocar de programa no meio da coleta.

## Linha do tempo (o que entrou em cada build)

| Quando | Build | O que mudou | Por que |
|---|---|---|---|
| 02/12 | 3.5.0 | fork criado; rotação por quartos de volta + slider, contraste, "Apply as new image", JPEG/TIFF/BMP no seletor, `Copy values` em TSV, registro de imagens O(n) | o upstream era só PNG, não girava e obrigava copiar à mão |
| 02–06/12 | 3.5.x | zoom permanente + roda do mouse, pan com `Space`, régua com múltiplas cruzes, nome do arquivo sobre a imagem, regiões **por imagem**, `pixel scale` por imagem, "Exclude area" (reflexo), sessões + `Update`, estatísticas no TSV | cada ajuste do grupo virava um pedido: o que trava o trabalho é sempre o detalhe de interface |
| 07/12 | 3.6.0 | nome do build na janela e na capa | saber qual `.exe` está aberto quando existem três na máquina |
| 07/12 | **3.7.0** | **contraste por imagem** ("Only this image"), **medição da agulha na faixa de linhas inteira**, **pixel scale digitado à mão + "Use on all images"**, capa com data `07.12.26`, versão `3.7.0` e build `0cbfa5e` | fechar as duas pendências e dar uma saída quando a medição automática não é confiável |

Repositório e documentação: <https://github.com/importZeu/opendrop> (branch `feat/rotate-jpeg-copy`).
Build do Windows: 41 módulos compilados como `.pyc` de CPython 3.8 por cima do build congelado
oficial (`tools/build_windows_patch.py`), zip de 77 MB. Não foi preciso montar MSYS2/UCRT64.

## Problemas, causa e contorno

| # | Sintoma que o grupo relatou | Causa real | Contorno |
|---|---|---|---|
| 1 | "só aceita PNG" | filtro do seletor montado só com MIME types; o `GtkFileChooserNative` do Windows casa por **padrão** | filtros por `*.jpg`, `*.jpeg`, `*.tif`… + "All files" |
| 2 | "não consigo girar a imagem" | o canvas não tinha transformação e a análise lê os pixels crus | rotação aplicada **nos pixels**, quartos de volta exatos (`np.rot90`) + resíduo num único `warpAffine` com borda replicada |
| 3 | rotação/zoom deixavam as caixas no lugar errado | as regiões (gota/agulha) são `Rect2` em pixels da imagem | remapeamento das regiões junto com a transformação; caixa fora dos limites não dá erro — o recorte fica vazio e o ajuste "não produz nada" |
| 4 | botões de ajuste cinzas para sempre | sensibilidade avaliada **uma vez**, na construção da barra | reconectar no `bn_images.on_changed` |
| 5 | página Preparation em branco, sem erro | um presenter que lança exceção deixa o painel vazio; build sem console engole o traceback | `try/except` por página + `sys.excepthook` instalado em `app.py` (o `__main__.py` **não** roda no congelado) + log em `%LOCALAPPDATA%\opendrop-error.log` |
| 6 | `pixel scale` mostrando `527.080.959` | campo exibe px/mm, o modelo guarda px/**m** — fator 10⁶ aplicado do lado errado | dividir na leitura, multiplicar na escrita |
| 7 | girar/zoom jogava a tela para a imagem 1 de 47 | `_hdl_acquirer_images_changed` zerava o índice a cada re-render | guardar o índice, limitar à nova contagem, redesenhar |
| 8 | "Analyse não faz nada" (com 1 imagem) | (a) ramo de relatório para `n<=1`; (b) `TypeError` silencioso dentro do done-callback de features — job parado em 0 % com processo ocioso | log em cada callback; comparar tempo de CPU com tempo de parede para separar "travado" de "matemática lenta" |
| 9 | caixas e escala "vazavam" de uma imagem para outra | fábricas guardavam **um** valor; e o setter da propriedade não emitia `notify` (o modelo mudava e a tela não) | valor por índice + restauração **pela propriedade**, nunca pelo atributo privado |
| 10 | linha de contorno seguindo o reflexo dentro da gota | o brilho especular tem aresta tão forte quanto a silhueta | ferramenta **Exclude area** (várias caixas por imagem, preenchidas com a mediana de um anel vizinho) |
| 11 | IFT oscilando entre 0,17 e 6000 mN/m | problema inverso **mal condicionado** nessas gotas (gota quase tão alta quanto larga ⇒ Bond quase não determinado pela forma) | ver "o que foi revertido" abaixo |
| 12 | agulha medida como 228, 359, 510, 788 px na **mesma** agulha | o recorte do ajuste é do tamanho da caixa desenhada (~70 px) e é **mais estreito que o filete** (~56 px de largura real, com halo): a medida virava o halo ou o próprio recorte | medição na faixa de linhas ao longo da **largura inteira** da imagem: limiar na metade do degrau fundo→filete, mediana das larguras linha a linha, descarte de ±20 %, exigência de 60 % das linhas concordando |
| 13 | valor de escala digitado à mão era sobrescrito | o preenchimento automático escrevia a cada mudança de features | o automático só preenche campo **vazio**; digitado o valor, ele fica; `From needle` é o recálculo explícito |

## O que foi medido (e não "achado")

- **Agulha**: 11 imagens do esmalte → 56, 57, 58, 58, 58, 59, 59, 60, 60, 60, 60 px (mediana ~58).
  Com 0,715 mm de diâmetro: **78–84 px/mm**. Antes do conserto: 56, 223, 228, 334, 359, 505, 510,
  788 px no mesmo lote, escalas de até 1102 px/mm.
- **Teste de plausibilidade que denunciou a escala errada**: a gota tem ~322 px de largura. A 78 px/mm
  ela mede 4,1 mm — maior que a agulha de 0,715 mm, como tem de ser. A 386 px/mm (valor "medido" com
  a régua numa leitura errada) a gota mediria 0,83 mm, *menor que a agulha*: impossível.
- **Bond number** nas imagens boas: ≈ 0,30. É a faixa esperada para essas gotas.
- **Validação de referência** para qualquer mudança no cálculo: água ≈ 72 mN/m em
  `example_images/water_in_air00*.png`, exigindo que a escala implícita fique aproximadamente
  constante entre quadros. Trocar o algoritmo sem esse teste foi o que custou mais rodadas.

## O que foi tentado, não se sustentou e foi revertido

1. **Segmentação Otsu na caixa inteira da gota** — validada offline (0,00 px de erro num contorno
   sintético) e pior no dado real: o ajuste ficou visivelmente pior. Revertido a pedido.
2. **Mudar a semente do ajuste** (eixo de simetria, ápice geométrico, raio por círculo aparado,
   limite de Bond, `trf` em vez de `lm`, método do plano selecionado) — cada variante movia o número
   entre 0,17 e 6000 mN/m sem nunca assentar. Tudo revertido para o `master`
   (`opendrop/features/pendant.py` e `opendrop/fit/younglaplace/__init__.py` são os originais).
   Motivo físico: com reflexo interno, pescoço fundido na pipeta e gota pouco deformada, **este
   quadro não determina bem a tensão** — a resposta honesta é essa, não "vou achar outra fórmula".
3. **Sessões com nome/descrição/exportação** — uma rodada de refatoração deixou o app sem abrir
   direito no meio da coleta; revertido (`6a78927`), mantendo só as estatísticas no `Copy values`.
   Lição de método: **não refatorar o que o usuário está usando agora**.

## Decisões de engenharia que se pagaram

- **Instrumentar antes de diagnosticar**: log com marcador de build, dump de cada análise em JSON
  (caixas, limiares, densidades, ápice, contorno bruto) e exceção em toda callback. Sem isso, "não
  funciona" não tem endereço — e o usuário não consegue relatar números.
- **Validar offline com valor conhecido** antes de compilar qualquer mudança de cálculo.
- **UI em código, não no `.ui`**: os templates vão empacotados num `data.gresource` no build
  congelado; editar template não chega no `.exe`. Widgets criados no presenter são atualizáveis só
  com `.pyc`.
- **Contagem de módulos compilados** como teste de build: 41 módulos esperados, 41 compilados. Um
  número menor significa módulo que falhou e `.pyc` antigo no lugar — o build "passa" e o bug fica.
- **`pyflakes` nos módulos alterados** antes de compilar: `ast.parse` só prova sintaxe; nome não
  definido só aparece quando o usuário abre aquela página, sem console.
- **Entregar o artefato, não a intenção**: zip regravado, `.pyc` conferido dentro do zip, commit e
  push. Quem testa é o usuário, clicando.

## Estado em 07.12.2026

- Build **3.7.0** (`0cbfa5e`), commit da capa `638c86b`, branch `feat/rotate-jpeg-copy` publicado.
- Pendências conhecidas:
  - contraste por imagem e a barra nova **não foram testados na tela** por mim — só por compilação e
    inspeção do `.pyc` (quem testa é o dono do experimento);
  - sessões antigas guardam `pixel_scale` inflado: ao reabrir, digitar o valor e usar
    **Use on all images**;
  - a tensão em si continua limitada pela qualidade do quadro (reflexo, pescoço, gota pouco
    deformada) — melhorar isso é trabalho de **aquisição** (iluminação, fundo, distância focal),
    não de código.

## Material para o relatório individual

**O que este trabalho demonstra (com evidência, não adjetivo):**

1. **Método científico aplicado a software**: hipótese → medida → decisão. A medição da agulha foi
   aceita ou rejeitada por *consistência física* (gota maior que a agulha) e por *repetibilidade entre
   11 imagens*, não por "parece certo".
2. **Depuração em sistema sem console**: descobrir que o `sys.excepthook` do `__main__.py` nunca roda
   no build congelado, que página em branco é exceção silenciosa, que job em 0 % com CPU ociosa é
   callback morto.
3. **Reconhecer o limite do instrumento**: o problema inverso da gota pendente é mal condicionado
   quando a gota é pouco deformada; insistir em fórmulas alternativas produzia números plausíveis e
   falsos. Saber parar e reverter é resultado, não fracasso.
4. **Engenharia sob restrição real**: entregar `.exe` de duplo clique para não-programadores,
   atualizável por `.pyc`, com sessão que sobrevive a reinício — e sem parar a coleta do grupo.
5. **Documentação como parte do artefato**: guia de uso, mudanças técnicas, diário de bordo, e a
   regra de que toda alteração entra no registro com versão e data.

**Episódios que rendem parágrafo no relatório** (cada um com sintoma, causa e desfecho):
o fator 10⁶ do pixel scale; o zoom que voltava para a imagem 1; a página em branco por exceção
engolida; o `TypeError` que parava a análise em 0 %; a agulha medida como 788 px e consertada por
medição na faixa inteira; a decisão de reverter todas as tentativas de "melhorar" o ajuste.

**Números citáveis:** 6 dias de iteração · 3 builds entregues (3.5.0, 3.6.0, 3.7.0) · 41 módulos por
build · 11 imagens medidas · agulha 56–60 px ⇒ 78–84 px/mm · Bond ≈ 0,30 · zip de 77 MB.

**O que eu ainda não posso afirmar:** que a tensão medida está correta em valor absoluto — o que se
pode afirmar é que a **calibração** está consistente e reprodutível, e que os quadros com reflexo
forte ou gota pouco deformada não sustentam uma medida confiável.

## Ligações

- Guia de uso do fork: [FORK-INKBOAT.md](FORK-INKBOAT.md)
- Mudanças técnicas: [CHANGES-INKBOAT.md](CHANGES-INKBOAT.md)
- Repositório: <https://github.com/importZeu/opendrop>
