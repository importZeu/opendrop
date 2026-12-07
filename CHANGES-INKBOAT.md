# Alterações do fork (Ink Boat) — mudanças técnicas

Fork de `jdber1/opendrop` (GPLv3). Guia de uso: [`FORK-INKBOAT.md`](FORK-INKBOAT.md).
Branch: `feat/rotate-jpeg-copy`.

Este arquivo documenta **o que mudou no código e por quê**, para quem for manter o fork ou
recompilar o `.exe`.

## Build 3.7.0-inkboat (07-12)

| Área | Módulo | Mudança |
|---|---|---|
| Medição da agulha | `features/pendant.py` | `_measure_needle_diameter()`: perfil da faixa de linhas na largura inteira da imagem, limiar na metade do degrau fundo→filete, mediana das larguras com descarte de ±20% e exigência de 60% das linhas; essa medida manda sobre o ajuste de borda, que agora só desenha o filete e serve de reserva. Campo `needle_source` (`medicao`/`ajuste`/`caixa`) para o log |
| Pixel scale manual | `app/ift/services/quantities.py`, `app/ift/services/auto_calibration.py`, `app/ift/physical_parameters/physical_parameters.py` | valor digitado deixa de ser sobrescrito (o automático só preenche campo vazio); `set_pixel_scale_for_all()` + botão **Use on all images**; `pixel_scale_all` entra no estado da sessão |
| Contraste por imagem | `app/common/services/acquisition/_acquirer/image_sequence.py`, `app/common/image_processing/rotation.py`, `app/ift/services/session.py` | `índice → contraste` no acquirer (aplicado por imagem na renderização), botão **Only this image**, `contrast_overrides` salvo na sessão; `Reset`, `Apply as new image`, zoom e novo lote limpam os valores |

## Resumo

| Área | Módulo | Mudança |
|---|---|---|
| Formatos de arquivo | `widgets/file_chooser_button.py`, `app/common/image_acquisition/configurator/local_storage/component.py` | filtros por padrão (`*.jpg`, `*.jpeg`, …) além dos MIME types; filtro “All files”; correção de um MIME type com hífen Unicode |
| Pixels (rotação/contraste/zoom) | `utility/rotation.py` (novo), `app/common/services/acquisition/_acquirer/image_sequence.py` | transformações aplicadas às imagens, não à visualização |
| Controles | `app/common/image_processing/rotation.py` (novo), `.../image_processor/component.py` | barra de rotação/contraste/zoom, slider, roda do mouse, régua |
| ROIs | `app/ift/image_processing/services/image_processing.py` | remapeamento das regiões da gota/agulha junto com a imagem |
| Escala | `app/ift/services/features.py`, `app/ift/physical_parameters/physical_parameters.py` | pixel scale automático pelo diâmetro da agulha detectada |
| Resultados | `app/ift/report/overview/overview.py`, `app/ift/services/analysis.py` | cópia da tabela em TSV com nome do arquivo |
| Desempenho | `app/common/image_processing/plugins/preview/model.py` | registro de imagens em O(n) em vez de O(n²) |
| Build | `tools/build_windows_patch.py` (novo) | recompila os módulos alterados para `.pyc` 3.8 dentro do build congelado |

## Decisões de projeto (e por quê)

1. **Transformar os pixels, não a tela.** O pipeline de IFT lê os tons de cinza das imagens
   (limiar de Canny, ajuste Young–Laplace). Girar/ajustar apenas o canvas deixaria a análise sobre a
   imagem errada — a gota apareceria “torta” para o ajuste e a tensão sairia silenciosamente errada.
   Por isso `ImageSequenceAcquirer` guarda as imagens cruas (`_raw_images`) e re-renderiza a partir
   delas a cada ajuste.
2. **Quartos de volta exatos + resíduo interpolado uma vez.** Rotação múltipla de 90° usa `np.rot90`
   (sem reamostragem, sem perda, troca largura/altura); o resto usa um único `cv2.warpAffine` em
   torno do centro, com `BORDER_REPLICATE` (borda preta criaria aresta falsa no Canny).
3. **“Apply as new image”.** O ajuste vive em dois níveis: *pendente* (visual + análise) e *aplicado*
   (gravado nos pixels). Aplicar permite que um lote carregado depois já entre corrigido, que é o caso
   real de 40–50 imagens do mesmo ensaio.
4. **Zoom em duas modalidades.** A roda do mouse é zoom **de visualização** (`Canvas.zoom`), instantâneo
   e sem consequências metrológicas. O botão `Zoom +` é zoom **de dados**: recorta, reescala para o
   mesmo tamanho (geometria continua afim) e **multiplica o `pixel_scale`** pelo fator — sem isso todo
   IFT sairia errado por um fator fixo.
5. **Slider coalescido.** Arrastar dispara `value-changed` a cada pixel; re-renderizar 50 imagens por
   evento travaria. O modelo guarda o último ângulo e renderiza a cada 60 ms (`GLib.timeout_add`).
6. **Registro de imagens O(n).** O controlador de preview identificava imagens por
   `np.array_equal` par a par — O(n²) por ajuste. Agora compara identidade de objeto (caminho rápido) e
   reconstrói o registro quando o lote realmente mudou.
7. **UI em código, não em templates.** Todos os `.ui` são compilados em `data.gresource`; editar os
   templates exigiria reconstruir o gresource. Os controles novos são criados nos *presenters*/views
   existentes — por isso o build congelado pode ser atualizado só com `.pyc`.
8. **Escala pelo diâmetro da agulha.** `px/mm = diâmetro detectado (px) ÷ diâmetro informado (mm)`.
   A detecção já existia (usada no número de Worthington); foi exposta em
   `PendantFeaturesService.bn_last_features`. O preenchimento automático só ocorre com o campo vazio,
   para não sobrescrever um valor digitado.

## Comportamentos que mudaram

- Botões de ajuste só habilitam **depois** de carregar imagens (antes ficavam cinza para sempre: a
  sensibilidade era avaliada uma única vez, na construção da barra).
- Rotação/zoom remapeiam as regiões da gota e da agulha; regiões fora dos limites não dão erro — o
  recorte fica vazio e o ajuste simplesmente não produz nada.
- O relatório ganhou o nome do arquivo por linha no TSV (via `InputImage.source_path` →
  `PendantAnalysisJob.source_path`).

## Diagnóstico do build congelado

O `.exe` não tem console. Se a barra de ajustes falhar ao ser construída, o traceback vai para
`%TEMP%\opendrop-adjust-bar.log` e o resto da página continua funcionando (as duas partes da barra são
construídas independentemente).

## Verificação

Feito:
- Testes numéricos de rotação/zoom (`np.rot90`, `warpAffine`, remapeamento de `Rect2`): 37 asserções.
- JPEG carregado pelo seletor de arquivos em execução real (diálogo GTK, `Ctrl+L` → caminho → Enter →
  “File selected”, imagem renderizada na página Preparation).
- Build congelado abre e a página Preparation é construída.

Não feito (depende de rodar com telas/interação reais):
- Arrastar o slider, usar a roda do mouse e esticar a régua.
- Rodada completa de análise e colagem do TSV numa planilha.
