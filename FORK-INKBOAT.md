# OpenDrop — fork do grupo Ink Boat

Diário de bordo do trabalho (sintomas, causas, o que foi revertido e os números):
[`DIARIO-DE-BORDO.md`](DIARIO-DE-BORDO.md).

Documentação do experimento — montagem, cada item do aparato, tintas, fotos e as duas medidas
(tensão por gota pendente e densidade de área da mancha): <https://github.com/importZeu/ink-boat>.

Fork de [jdber1/opendrop](https://github.com/jdber1/opendrop) (GPLv3) com três mudanças de
fluxo de trabalho pedidas pelo grupo, pensadas para quem usa o `.exe` do Windows e planilhas:

1. **Rotação das imagens** (90°, ajuste fino de 1° e 0,1°) com **“Apply as new image”**.
2. **Contraste** (−/+, 0,20× a 4,00×) também aplicável como nova imagem.
3. **Copiar valores** da tabela de resultados como TSV (cola direto em Excel, LibreOffice Calc,
   Google Sheets) — agora incluindo o nome do arquivo de cada imagem.
4. **JPEG e outros formatos** aparecem no seletor de arquivos (antes só PNG era listado).

## Como usar no app

Na página **Preparation**, abaixo da barra de ferramentas:

| Controle | Efeito |
|---|---|
| `↺ 90°` / `↻ 90°` | gira o lote inteiro em quartos de volta (sem reamostragem, sem perda) |
| **slider `Angle`** | rotação contínua de −180° a +180°, passo 0,1° — a imagem acompanha o arrasto (render coalescido, ~15 fps) |
| `− 1°` / `+ 1°`, `− 0.1°` / `+ 0.1°` | ajuste fino por clique, mantido para quem quer precisão pontual |
| `Reset` | desfaz o que **ainda não foi aplicado** |
| `Contrast −` / `+` | muda o contraste em passos de 0,10× (a leitura de borda usa os pixels) |
| `Zoom +` | amplia em 1,5× em torno da região da gota (ou do centro), **permanente**: recorta e reescala os pixels; o pixel scale é multiplicado pelo mesmo fator |
| `Reset zoom` | desfaz o zoom (imagem, regiões e pixel scale voltam ao estado anterior); fica **cinza** depois de “Apply as new image”, porque aí o zoom já virou pixel |
| **roda do mouse** sobre a imagem | zoom só de visualização (instantâneo, não mexe nos pixels); `Reset view` volta ao enquadramento |
| **segurar `Space` + arrastar** | move (pan) a imagem ampliada, sem desenhar nada; o cursor vira mãozinha |
| **`Ruler`** | liga a cruz de referência: clique na imagem para pôr o centro, segure e arraste para esticar os braços; o comprimento aparece em px |
| **`Shift` + clique** (ou `Ctrl`) | adiciona **outra** régua, com cor própria; clique simples reposiciona a última, `Clear` apaga todas |
| etiqueta no canto da imagem | nome do arquivo em tratamento (`12/47 — water_in_air012.jpg`) |
| **Apply as new image** | grava a rotação/contraste **nos pixels**: passa a ser a “nova imagem”, e imagens carregadas depois recebem a mesma correção |

Os controles só ficam ativos depois que imagens são carregadas (antes disso aparecem desabilitados).

### Pixel scale automático (a partir da agulha)

Na página Preparation, ao lado de **Pixel scale (px/mm)** há o botão **From needle**: preenche
`px/mm = (diâmetro da agulha detectado na imagem, em px) / (diâmetro da agulha informado, em mm)`.
O preenchimento é automático enquanto o campo estiver vazio — se você digitar um valor à mão, ele é
respeitado; o botão continua disponível para recalcular quando quiser (passe o mouse para ver o
diâmetro detectado em px).

> [!note] Correção de unidade (build 3.5.0+)
> O campo mostrava px/mm mas lia o valor interno (px/m) multiplicando por 1000: um `527,08 px/mm`
> aparecia como `527080959`. Era só a leitura — o valor gravado pelo botão já estava em px/m, então
> as tensões calculadas antes disso continuam válidas. Se você viu o número gigante, clique em
> **From needle** de novo depois de atualizar o build.

Na página **Analysis**, botão **Copy values** acima da tabela copia todas as linhas com cabeçalho,
uma linha por imagem (`Image`, `Time [s]`, `IFT [mN/m]`, `Volume [mm^3]`, `Surface area [mm^2]`,
`Bond number`, `Worthington number`), com os mesmos algarismos mostrados na tela.

### Por que a rotação é feita no carregador

O ajuste é aplicado aos pixels que entram na análise (não à visualização): o preview, a extração de
bordas e o ajuste Young–Laplace usam a mesma imagem rotacionada. As regiões de interesse (gota e
agulha) são remapeadas junto, então não é preciso redesenhá-las ao girar.

## Gerar o build do Windows

O `.exe` distribuído pelo upstream é um congelado PyInstaller (Python 3.8, pacote como `.pyc` solto
em `opendrop/lib/opendrop/`). Para atualizá-lo com este código, sem precisar da toolchain GTK/MSYS2:

```bash
# Python 3.8 (o mesmo do build congelado)
uv python install 3.8

# 1. descompacte OpenDrop-3.3.2-Windows.zip em alguma pasta; a raiz tem opendrop/opendrop.exe
# 2. compile os módulos alterados para .pyc dentro dessa cópia:
uv run --python 3.8 python tools/build_windows_patch.py <repo> <pasta-do-build>
# 3. compacte a pasta de novo e distribua
```

`tools/build_windows_patch.py` lista os módulos alterados; os templates `.ui` não são tocados
(ficam dentro de `data.gresource`), por isso a interface nova é criada em código.

## Pixel scale digitado à mão (build 3.7.0)

Se a medição da agulha não for confiável, o campo **Pixel scale (px/mm)** na página de parâmetros
físicos aceita o valor digitado — `79`, por exemplo — e ele **não é mais sobrescrito** pela medição
automática. O preenchimento automático só age quando o campo daquela imagem está vazio.

- **Use on all images**: aplica o valor do campo a todas as imagens do lote de uma vez (é o caso de
  40–50 fotos da mesma montagem). Imagens com valor próprio continuam com o seu.
- **From needle**: recalcula explicitamente a partir do filete medido (`diâmetro em px ÷ 0,715 mm`).

## Contraste por imagem (build 3.7.0)

- `−` / `+` mudam o contraste de **todas** as imagens (global).
- **Only this image** ligado: `−`/`+` mexem só na imagem da tela, e o rótulo mostra
  `1.50× (this image)`; as demais seguem o global.
- Desligar **Only this image** devolve a imagem da tela ao valor global.

## Medição da agulha (build 3.7.0)

A largura passa a ser medida na faixa de linhas da caixa ao longo da **largura inteira da imagem**
(limiar na metade entre fundo e filete, mediana das larguras linha a linha, descarte de ±20% e
exigência de 60% das linhas concordando). Antes, quando o recorte era mais estreito que o filete, a
medida virava o halo em volta da agulha: na mesma agulha saíam 56, 228, 359, 510 e 788 px.

## Status

- Testado na fonte: matemática de rotação/contraste (`tests/`-style script, sem GTK) e o app congelado
  abre com a interface normal.
- Pendente: rodada de testes do grupo com imagens reais (JPEG, ajuste fino, colagem na planilha).
