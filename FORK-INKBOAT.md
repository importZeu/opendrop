# OpenDrop — fork do grupo Ink Boat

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

## Status

- Testado na fonte: matemática de rotação/contraste (`tests/`-style script, sem GTK) e o app congelado
  abre com a interface normal.
- Pendente: rodada de testes do grupo com imagens reais (JPEG, ajuste fino, colagem na planilha).
