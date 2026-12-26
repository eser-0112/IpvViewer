# O formato .IPV do ibisPaint X, explicado

Este documento conta **como o arquivo `.ipv` do ibisPaint X é organizado por dentro** e **como eu consegui descobrir isso** sem ter nenhuma documentação oficial. Foi escrito para quem nunca mexeu com "engenharia reversa": os termos difíceis são explicados no caminho e há um glossário no final.

> **Aviso importante.** Isto é engenharia reversa, não documentação oficial. As seções 1 a 12 vêm da análise de **5 arquivos** (duas versões do app: 13.1.19 e 14.1.2, os dois feitos num Samsung SM-A256E); a seção 13 confere o resultado em mais 20 arquivos. O que está marcado como **confirmado** foi testado e bate com os arquivos. O que está marcado como **palpite** pode estar errado. Outras versões do app ou outros aparelhos podem ter diferenças.

---

## 1. O resumo em 30 segundos

- O `.ipv` é o **arquivo de projeto** do ibisPaint X: guarda o desenho inteiro, com camadas, histórico e a gravação dos traços.
- Dentro dele há **imagens PNG**, mas elas **não são imagens normais**. Cada PNG é uma "caixa" com os pixels pintados de uma camada, **empilhados um atrás do outro, de cabeça pra baixo**. Se você abrir esse PNG direto, parece um rabisco sem sentido.
- Junto de cada PNG existe uma **lista de números** do tipo "pula 4, pinta 5, pula 8, pinta 10...". Essa lista diz **onde** cada pixel da caixa devia ficar na camada.
- Com a lista + o PNG de cabeça pra baixo, dá pra **remontar a camada exatamente como ela era** (testei: diferença de zero pixels).
- O arquivo inteiro é uma **fila de registros**, e no último deles fica a **tabela de camadas** (seção 11).
- Um byte do cabeçalho costuma dizer se é **animação**, mas **ele erra**: o que resolve é também procurar os ajustes de animação (seção 11).

---

## 2. Antes de começar: o que é "olhar dentro de um arquivo"?

Todo arquivo de computador é só uma **fila enorme de números de 0 a 255**. Cada número é um **byte**. Um programa decide uma "receita": "os 4 primeiros bytes são a largura, os próximos 4 são a altura, depois vem um texto..." e assim por diante. Sem a receita, o arquivo parece lixo.

Engenharia reversa é **descobrir a receita olhando só o resultado**. É como receber um bolo e tentar descobrir os ingredientes e a ordem do preparo, provando e comparando com outros bolos.

Para ler os bytes usamos o **hexadecimal**: em vez de escrever 0 a 255, escrevemos de `00` a `ff` (dois caracteres por byte). Por exemplo, `00 00 01 e0` é o número 480.

Dois detalhes que aparecem o tempo todo:

- **Big-endian**: números que ocupam vários bytes são escritos "do maior pro menor", como lemos: `00 00 01 e0` = 480 (e não 0xe0010000). Esse arquivo usa sempre esse jeito.
- **Textos com tamanho na frente**: um texto vem como `00 0b` (tamanho = 11) seguido de 11 letras (`ibisPaint X`).

---

## 3. O mapa do arquivo

De forma simplificada, o arquivo é assim, de cima pra baixo:

| Parte | O que tem | Estado |
|---|---|---|
| Cabeçalho | datas, tamanho do desenho, nome do app, versão, aparelho, modo (animação/desenho) | confirmado |
| Registros da caneta | os pontos (x, y, tempo) de cada traço | traços na seção 16 |
| Blocos de imagem (`RPNG`) | uma imagem por camada/quadro/recorte, no formato "caixa" | **confirmado** (o grosso deste documento) |
| Final do arquivo | nome do projeto, um UUID (código único), um texto curto que parece ser o nome do autor (no teste era `eu`), e tabelas de camadas e ajustes (palpite) | só olhei por cima |

### 3.1 O cabeçalho (confirmado)

| Posição (hex) | Tamanho | O que é |
|---|---|---|
| `0x00` | 8 bytes | começo sempre igual nos 4 arquivos (`01 00 01 00 00 00 00 1d`); não sei a função |
| `0x08` | 8 bytes | data de criação, como número decimal de 8 bytes (segundos desde 1970) |
| `0x10` | 4 bytes | **largura** do desenho em pixels |
| `0x14` | 4 bytes | **altura** do desenho em pixels |
| `0x18` | 2 + texto | ID do projeto (ex.: `E1WJJDEVYP`) |
| em seguida | 3 textos | `ibisPaint X`, a versão (`ver.14.1.2`) e o aparelho (`samsung SM-A256E`) |
| depois do aparelho | 11 bytes `00`, um `01` e **o byte de modo** | **1 = animação, 0 = desenho** |

Sobre o byte de modo: nos primeiros arquivos, o de animação tinha `1` e os dois desenhos `0`. Depois apareceu uma **animação com `0`**, então esse byte sozinho não serve (veja 11.4).

---

## 4. As camadas: o truque principal

### 4.1 O que parecia estar errado

Quando extraí os PNGs de dentro do arquivo, muitos pareciam **rabiscos de linhas horizontais**, mesmo sendo PNGs perfeitamente válidos. Eles não tinham nada a ver com o desenho.

A explicação é que **esses PNGs não são a camada em si**. O app usa o formato PNG como uma "caixa de compressão": ele pega só os pixels que foram pintados, junta todos em fila e embrulha a fila num PNG. Para saber onde cada pixel mora de verdade, é preciso a **lista de trechos** que fica antes do PNG.

### 4.2 A receita em 4 passos

Para cada camada o arquivo guarda:

1. **A caixa**: o menor retângulo que contém tudo o que foi pintado na camada (tamanho `largura x altura` e posição `x, y`).
2. **A lista de trechos**: números que alternam **"quantos pixels vazios"**, **"quantos pixels pintados"**, **"vazios"**, **"pintados"**... andando pela caixa linha por linha. A soma de todos os números dá exatamente `largura x altura` (isso serve de conferência).
3. **O PNG**: os pixels pintados, um atrás do outro, em ordem. Como não sobra um retângulo certinho, o fim vem com alguns **pixels de enchimento** transparentes.
4. **Um detalhe que enganou muito**: tanto a lista quanto a fila de pixels andam **de baixo pra cima** (a primeira linha é a de baixo). O PNG é gravado com as linhas **na ordem inversa**, ou seja, **de cabeça pra baixo**. E a posição `y` também conta **a partir de baixo** da tela.

### 4.3 Exemplo de brinquedo

Imagine uma caixa de 4 x 3 com este desenho (`X` = pintado, `.` = vazio):

```
linha de cima:   . X X .
linha do meio:   X X X X
linha de baixo:  . X X .
```

Andando **de baixo pra cima**, linha por linha, a sequência fica:

```
(baixo)  . X X .   X X X X   . X X .  (cima)
```

Contando os grupos: 1 vazio, 2 pintados, 1 vazio, 4 pintados, 1 vazio, 2 pintados, 1 vazio.
A **lista de trechos** é então `1, 2, 1, 4, 1, 2, 1` (soma = 12 = 4 x 3).

Os 8 pixels pintados, em ordem, são `a b | c d e f | g h`. Para guardá-los num PNG de 3 de largura, o app faz:

```
linha A:  a b c
linha B:  d e f
linha C:  g h (enchimento)
```

e grava o PNG com **as linhas na ordem C, B, A** (de cabeça pra baixo). Por isso, quem abre o PNG vê `g h _ / d e f / a b c`, que não parece nada com o desenho.

Para desfazer, o programa:

1. vira o PNG de cabeça pra baixo (volta para A, B, C);
2. lê os pixels em fila: `a b c d e f g h` (ignora o enchimento);
3. caminha pela lista `1, 2, 1, 4, 1, 2, 1`: pula 1 posição, coloca 2 pixels, pula 1, coloca 4, e assim por diante;
4. vira o resultado de novo, porque a caixa foi montada de baixo pra cima.

### 4.4 Exemplo real (o pontinho preto do arquivo de teste)

No arquivo de 100 x 100 com 4 camadas, o pontinho preto tem:

- caixa de **14 x 14** (196 posições), no ponto `x = 45, y = 48`;
- lista de trechos: `4, 5, 8, 10, 3, 110, 1, 12, 2, 12, 2, 11, 4, 9, 3, 0`, que soma **196** (exatamente 14 x 14);
- pixels pintados (os trechos de posição ímpar): 5 + 10 + 110 + 12 + 12 + 11 + 9 + 0 = **169**;
- PNG de **16 x 11 = 176** pixels, ou seja, **7 pixels de enchimento** (169 + 7 = 176).

Essa conta fechou em **todas as 4 camadas** do arquivo de teste e nas **152 camadas** do desenho grande. Foi essa conferência que me deu certeza de que a lista era mesmo o que eu achava.

### 4.5 A estrutura do bloco `RPNG`

Cada imagem de camada começa com o rótulo `RPNG` escrito no arquivo. Depois dele:

| Parte | Tamanho | Significado |
|---|---|---|
| `RPNG` | 4 bytes | rótulo |
| (?) | 4 + 4 + 1 bytes | não entendi (vi `45`, `0` e `4` ou `0`) |
| 9 números | 36 bytes | largura da área de origem, altura da área de origem, **largura da caixa**, **altura da caixa**, **x**, **y** (de baixo pra cima), largura do PNG, altura do PNG, pixels de enchimento |
| marcador | 4 bytes | `ff ff ff 00` ou `00 00 00 00` (não entendi a diferença) |
| tamanho da lista | 4 bytes | em bytes (2 bytes por número) |
| lista de trechos | N bytes | os números "pula / pinta" |
| tamanho do PNG | 4 bytes | quantos bytes tem o PNG |
| o PNG | variável | começa com `89 50 4e 47` ("PNG") |

---

## 5. Camadas atuais, estados antigos e recortes

O desenho grande que analisei tinha **152 blocos `RPNG`**, mas só **7 camadas** no desenho. O resto eu interpretei assim (**palpite**):

- **Camadas atuais**: o último grupo de blocos que têm o tamanho da tela inteira. Nos dois desenhos funcionou.
- **Estados antigos**: blocos do tamanho da tela inteira que aparecem antes, no meio do histórico.
- **Recortes**: blocos menores, que parecem ser o **histórico de desfazer** do app (pedaços de camada guardados antes de cada alteração).

Na época não achei a **tabela de camadas** (nome, ordem de empilhamento, opacidade, se está escondida); ela apareceu depois, veja a seção 11. Por isso a regra "camadas atuais" desta seção começou como um palpite que funcionou; a ordem real de empilhamento vem dessa tabela.

### Animação

Na animação que analisei (480 x 640), os blocos são **os quadros**: 168 imagens, 109 diferentes. Antes de eu decifrar o formato, os quadros pareciam rabisco, como as camadas.

---

## 6. Os pontos da caneta (primeira análise; veja também a seção 16)

Na animação (app 13.1.19), cada ponto de um traço é um registro de **28 bytes**:

| Parte | Tamanho | Significado |
|---|---|---|
| `02 00 03 01 00 00 00 10` | 8 bytes | marcador |
| tempo | 8 bytes | momento do ponto (segundos desde 1970, com casas decimais) |
| x | 4 bytes | posição horizontal (número decimal) |
| y | 4 bytes | posição vertical |
| (?) | 4 bytes | não entendi |

Isso permitiu achar **253.390 pontos** nesse arquivo, de 29/01 a 18/02/2026. Dois problemas impedem de refazer a animação do desenho:

- os pontos incluem **gestos** (zoom e arrastar a tela), então desenhar todos dá uma bagunça;
- falta decifrar **cor, espessura, pincel e a que camada** cada traço pertence.

No app 14.1.2 o registro dos pontos é diferente, e eu não decifrei.

---

## 7. Como eu descobri (a história)

1. **O que é esse arquivo?** O comando `file` só diz "data". Mas listar os textos legíveis dentro dele mostrou `ibisPaint X`, a versão e o aparelho. Primeira pista: o dono do formato.
2. **Procurar PNGs escondidos.** Todo PNG começa com os mesmos 8 bytes (`89 50 4e 47 0d 0a 1a 0a`). Procurando por eles achei 181 PNGs no primeiro arquivo, e todos abriam. Antes de cada um havia 4 bytes com o **tamanho** dele.
3. **A primeira ideia errada.** Muitos PNGs pareciam rabisco. Achei que fosse uma imagem com a **largura errada** e testei centenas de larguras para ver se alguma alinhava as linhas. Nenhuma funcionou, porque a fila de pixels **não é uma imagem completa**.
4. **A pista que mudou tudo: um arquivo pequeno.** Você criou um desenho de 100 x 100 com 4 camadas simples (um ponto preto, um vermelho, um verde e um anel azul). Com pouca coisa dentro, dá pra **comparar byte a byte**. Isso é o método de toda engenharia reversa: mudar **uma coisa por vez** e ver o que mudou no arquivo.
5. **Os números antes do PNG.** Antes de cada PNG havia números que batiam com o que eu via: o pontinho preto aparecia como `16 x 11` (tamanho do PNG), `45, 48` (posição) e `14 x 14` (tamanho da caixa).
6. **A lista que soma certinho.** A lista `4, 5, 8, 10, 3, 110...` somava **196 = 14 x 14**. Não podia ser coincidência: era uma lista de "pula / pinta" sobre a caixa. Conferi nas outras 3 camadas e nas 152 do desenho grande: sempre a soma bateu.
7. **Achar a ordem dos pixels.** Mesmo sabendo **onde** pintar, os pixels saíam embaralhados. Peguei a imagem final do próprio arquivo (que já vem pronta) como **gabarito** e usei valores raros de transparência nas bordas do pontinho (29, 81, 94, 98...) como "impressões digitais", para achar onde cada pixel do PNG deveria ir. O padrão era saltos de **16** (a largura do PNG) em ordem inversa: o PNG estava de cabeça pra baixo.
8. **A prova.** Aplicando a receita, a composição das 4 camadas ficou **idêntica pixel a pixel** à imagem final guardada no arquivo (diferença zero).
9. **Os arquivos grandes.** Aplicando a mesma receita no desenho da personagem e na animação, os "rabiscos" viraram **camadas e quadros de verdade**: contorno, cores, a foto do rascunho, os quadros da animação.

**Lição:** o que mais ajudou foi um **arquivo de teste mínimo e controlado**, junto com **um gabarito para comparar** (a imagem final que o próprio arquivo guarda).

---

## 8. O que eu ainda não sabia (antes da seção 11)

- A **tabela de camadas**: nomes, ordem de empilhamento, opacidade, modo de mistura, camada escondida.
- Como os **traços** se ligam a cor, espessura, pincel e camada (necessário para refazer a animação do desenho).
- O formato dos pontos no app **14.1.2**.
- O significado dos bytes marcados com "(?)" nas tabelas acima.
- Se o byte de modo (animação/desenho) é mesmo isso em todas as versões do app.
- Se os "recortes" são mesmo o histórico de desfazer.

Se você quiser ajudar a descobrir mais, o melhor caminho é criar **arquivos de teste mínimos**, mudando uma coisa por vez: renomear uma camada, esconder uma camada, mudar a opacidade, mudar a ordem, e comparar com o arquivo anterior.

---

## 9. Código de exemplo

O código abaixo lê um `.ipv` e salva cada camada ou quadro como PNG. Testei em 3 arquivos: no de 4 camadas, a composição reproduz a imagem final do arquivo (diferença zero).

Instalação no CachyOS/Arch (shell fish):

```fish
sudo pacman -S python-pillow python-numpy
python3 ipv_layers.py meu_arquivo.ipv saida
```

Os arquivos saem com nomes como `000_atual.png`, `001_antigo.png` e `002_recorte.png`.

```python
#!/usr/bin/env python3
"""Extrai as camadas (ou quadros) de um arquivo .ipv do ibisPaint X.

Uso:  python3 ipv_layers.py arquivo.ipv pasta_de_saida
Precisa de:  pip install pillow numpy
"""
import io
import os
import struct
import sys

import numpy as np
from PIL import Image

PNG_SIG = b"\x89PNG\r\n\x1a\n"


def ler_cabecalho(dados):
    """Largura/altura do canvas e o byte que diz se é animação ou desenho."""
    largura, altura = struct.unpack(">II", dados[0x10:0x18])
    # depois do id vêm 3 textos com tamanho de 2 bytes: app, versão, aparelho
    pos = dados.find(b"ibisPaint") - 2
    textos = []
    for _ in range(3):
        tam = struct.unpack(">H", dados[pos:pos + 2])[0]
        textos.append(dados[pos + 2:pos + 2 + tam].decode("latin-1"))
        pos += 2 + tam
    modo_animacao = None
    if dados[pos + 11] == 1:
        modo_animacao = dados[pos + 12] == 1
    return largura, altura, textos, modo_animacao


def achar_blocos_rpng(dados):
    """Procura todos os blocos 'RPNG' (um por imagem de camada guardada)."""
    blocos = []
    pos = 0
    while True:
        a = dados.find(b"RPNG", pos)
        if a < 0:
            break
        pos = a + 1
        campos = struct.unpack(">9i", dados[a + 13:a + 49])
        larg_camada, alt_camada, larg, alt, x, y = campos[:6]
        q = a + 49                                    # 4 bytes de marcador
        n = struct.unpack(">I", dados[q + 4:q + 8])[0]  # tamanho da lista, em bytes
        if n % 2 or larg <= 0 or alt <= 0:
            continue
        trechos = struct.unpack(">%dH" % (n // 2), dados[q + 8:q + 8 + n])
        if sum(trechos) != larg * alt:                # conferência de segurança
            continue
        r = q + 8 + n
        tam_png = struct.unpack(">I", dados[r:r + 4])[0]
        png = dados[r + 4:r + 4 + tam_png]
        if not png.startswith(PNG_SIG):
            continue
        blocos.append(dict(pos=a, camada=(larg_camada, alt_camada),
                           tam=(larg, alt), x=x, y=y, trechos=trechos, png=png))
    return blocos


def montar_camada(b, imagem_inteira=True):
    """Desfaz o 'empacotamento' e devolve uma imagem RGBA."""
    larg, alt = b["tam"]
    pilha = np.asarray(Image.open(io.BytesIO(b["png"])).convert("RGBA"))
    pixels = pilha[::-1].reshape(-1, 4)               # 1) linhas do PNG de baixo pra cima
    mascara = np.zeros(larg * alt, bool)              # 2) quais posições foram pintadas
    pos = 0
    for i, n in enumerate(b["trechos"]):
        if i % 2 == 1:                                # trechos ímpares = pintado
            mascara[pos:pos + n] = True
        pos += n
    saida = np.zeros((larg * alt, 4), np.uint8)
    saida[mascara] = pixels[:mascara.sum()]           # 3) encaixa os pixels nos buracos
    saida = saida.reshape(alt, larg, 4)[::-1]         # 4) linhas do recorte, de cima pra baixo
    img = Image.fromarray(saida, "RGBA")
    if not imagem_inteira:
        return img
    lw, lh = b["camada"]
    tela = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    tela.alpha_composite(img, (b["x"], lh - b["y"] - alt))   # y conta de baixo pra cima
    return tela


def main(caminho, pasta):
    dados = open(caminho, "rb").read()
    cw, ch, textos, anim = ler_cabecalho(dados)
    print("canvas %dx%d | %s | animação: %s" % (cw, ch, textos, anim))
    blocos = achar_blocos_rpng(dados)
    # "camadas atuais" = último grupo de blocos que têm o tamanho da tela inteira
    k = len(blocos) - 1
    while k >= 0 and blocos[k]["camada"] == (cw, ch):
        k -= 1
    os.makedirs(pasta, exist_ok=True)
    for i, b in enumerate(blocos):
        tela_inteira = b["camada"] == (cw, ch)
        tipo = ("atual" if i > k else "antigo") if tela_inteira else "recorte"
        montar_camada(b, tela_inteira).save(
            os.path.join(pasta, "%03d_%s.png" % (i, tipo)))
    print(len(blocos), "imagens salvas em", pasta)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
```

---

## 10. Glossário

- **Byte**: um número de 0 a 255; é a unidade básica de um arquivo.
- **Hexadecimal**: jeito de escrever bytes com dois caracteres (`00` a `ff`).
- **Big-endian**: números de vários bytes escritos do maior para o menor, como lemos.
- **PNG**: formato de imagem comum, que aceita transparência.
- **Canal alfa**: a "transparência" de cada pixel (0 = invisível, 255 = totalmente visível).
- **Camada**: uma folha transparente do desenho; várias camadas empilhadas formam a imagem final.
- **Caixa (bounding box)**: o menor retângulo que contém tudo o que foi pintado.
- **Engenharia reversa**: descobrir como algo funciona olhando só o resultado.
- **Gabarito**: um resultado que já se sabe estar certo, para comparar com o seu.

---

## 11. Registros, tabela de camadas e quadros

Descoberto depois, com uma animação de 640 x 640 (app 13.1.19, salva por último na 14.0.1) que era aberta como desenho. Os 5174 registros dela cobrem o arquivo do primeiro ao último byte.

### 11.1 O arquivo é uma fila de registros

| Parte | Tamanho | O que é |
|---|---|---|
| tipo | 4 bytes | ex.: `01 00 05 00` |
| tamanho | 4 bytes | tamanho do conteúdo (`n`) |
| conteúdo | `n` bytes | |
| fecho | 4 bytes | o número negativo `-(n + 8)` (confere e permite andar de trás pra frente) |

O "começo sempre igual" da seção 3.1 é só o tipo e o tamanho do primeiro registro. Há registros dentro de registros.

| Tipo | O que parece ser |
|---|---|
| `01000100` | cabeçalho do projeto |
| `01000200` | uma sessão de edição (app, versão, aparelho) |
| `01000500` | **imagem salva de uma camada**: tempo (8), **id da camada** (4), mais 9 bytes e o bloco `RPNG` |
| `01000600` | **fecho do projeto**: nome, tabela de camadas e ajustes |
| `02xxxxxx`, `03xxxxxx` | traços e operações (traços na seção 16; o resto não decifrado) |

### 11.2 A tabela de camadas (dentro do `01000600`)

Uma entrada por camada ou pasta, **de baixo pra cima**. O tipo é `03000402` (camada) ou `03000403` (pasta), com 47 bytes mais o nome (posições completas nas seções 14 e 15):

| Posição | O que é | Estado |
|---|---|---|
| 0 | id | confirmado |
| 4 | 1 byte de marcas: bit 0 = visível (veja a seção 13) | confirmado |
| 5 | opacidade (decimal de 4 bytes) | confirmado |
| 31 + tamanho do nome | id da pasta onde a camada está (se não for um id da tabela, está no nível de cima) | confirmado |

A imagem atual de uma camada é o **último** `01000500` com o id dela. Juntando o quadro 1 segundo a tabela, o resultado bate com a imagem pronta do arquivo (diferença de no máximo 1 nível de cor por canal).

### 11.3 Quadros da animação

Cada **pasta ou camada solta do nível de cima é um quadro**, e o primeiro da tabela (o de baixo) é o primeiro quadro. No arquivo analisado: 26 camadas, 20 quadros (6 pastas com contorno + cor e 14 com um rascunho).

### 11.4 Como saber se é animação

No fim do `01000600` há um registro `01000604` com os ajustes de animação: o segundo número é a velocidade (**12** quadros por segundo), seguido do que parece ser a pele de cebola (50%, vermelho e verde). O programa considera animação se esse registro existe **ou** se o byte de modo é 1.

Nos arquivos da seção 13, a regra acertou todos (4 animações e 16 desenhos; nenhum desenho tinha o registro). O visualizador mantém a opção "Trocar entre animação e desenho" para casos diferentes.

Nomes, recorte e mistura foram decifrados depois (seção 14), e os traços, na seção 16.

---

## 12. Histórico, datas e o que falta para gravar

Olhando o mesmo arquivo de animação (5174 registros).

### 12.1 A imagem salva por dentro

O conteúdo de um `01000500` é: tempo (8 bytes, decimal, segundos desde 1970), id da camada (4), o número 1 (4), um byte `04`, o tamanho do bloco (4) e o bloco `RPNG`. Há 28 registros desses, 26 com imagem; dois têm id `-1` e não sei para que servem.

### 12.2 Onde está o volume

| Tipo | Quantos | Bytes | Observação |
|---|---|---|---|
| `02000300` | 1199 | 4,6 MB | é a maior parte do arquivo; não decifrado |
| `01000500` | 28 | 1,3 MB | imagens salvas das camadas |
| `02000400` | 108 | 154 KB | contém os outros 108 blocos `RPNG` (**palpite:** histórico de desfazer) |
| `02000100` | 3086 | 160 KB | o tipo mais frequente; não decifrado |

### 12.3 "Voltar no tempo"

Neste arquivo, as 28 imagens salvas têm datas **dentro do mesmo segundo**: foram gravadas juntas. Então não dá para voltar a uma versão antiga da arte só escolhendo uma imagem salva mais velha. Para isso seria preciso decifrar os registros `02` e `03` e redesenhar os traços com o mesmo pincel do ibisPaint. Outros arquivos podem ter imagens de datas diferentes; não testei.

### 12.4 Gravar um `.ipv`

*Escrito antes de existir um gravador; veja as seções 14 e 15.* Cada registro repete o tamanho no fecho, então trocar a imagem de uma camada exige regravar os dois. Não se sabe se o ibisPaint confere o histórico contra as imagens. Para descobrir, ajudam arquivos mínimos feitos no app: uma camada em branco, um único risco e duas camadas.

---

## 13. Conferência com mais 20 arquivos

Vinte projetos diferentes (16 desenhos e 4 animações), comparando a imagem montada pelo programa com a imagem pronta que o próprio arquivo guarda.

- A leitura dos registros chega até o fim nos 20.
- Os 16 desenhos batem com a imagem pronta (diferença de no máximo 4 níveis de cor por canal), e o mesmo vale para o quadro 1 das 4 animações.
- **O byte 4 da tabela é um conjunto de marcas**, não um sim/não. Vi os valores `0`, `1`, `32` e `33`:
  - bit 0 (`0x01`): camada ou pasta **visível**. Pasta escondida esconde o que está dentro, e a opacidade da pasta também passa para dentro.
  - bit 5 (`0x20`): **camada de texto** (todas as que conferi com esse bit eram texto).
  - Antes, qualquer valor diferente de zero contava como visível, e um texto escondido (`32`) aparecia na tela.
- O número na posição **17** vale `0x80000000` quando não há nada. O valor `-4` apareceu em imagens importadas (conferi visualmente em duas; para o resto é **palpite**). Em animações há valores positivos que parecem ser o id de outra camada (significado desconhecido).
- A entrada com id `-1`, opacidade 0,5 e sem pasta não é uma camada de verdade.

Nenhum desses arquivos tinha modo de mistura diferente do normal ou recorte visível. Isso ficou para a seção 14.

## 14. Nome, recorte, bloqueio e mistura

Dois arquivos feitos de propósito (100×100, com uma coisa diferente por camada) resolveram vários campos.

Entrada de camada (tipo `0x03000402`), posições em bytes, `N` = tamanho do nome:

| posição | tipo | o que é |
|---|---|---|
| 0 | i32 | id da camada |
| 4 | u8 | marcas: bit 0 visível, bit 1 **recorte**, bit 3 bloqueio de transparência (**provável**), bit 5 camada vetorial (texto é vetor) |
| 5 | f32 | opacidade |
| 9 | i32 | modo de mistura (tabela abaixo) |
| 21 | u16 | N |
| 23 | N bytes | nome em UTF-8 (vazio se nunca foi renomeada) |
| 31 + N | i32 | id da pasta (`-5` = nível de cima) |

Ou seja, a entrada tem `47 + N` bytes, e a pasta **não** fica numa posição fixa: ler sempre na 31 quebrava em camada renomeada.

Modos de mistura (**confirmados** com um arquivo feito no app, uma camada por modo):

| código | modo no ibisPaint |
|---|---|
| 0 | Normal |
| 1 | Adicionar |
| 2 | Multiplicar |
| 5 | Sobrepor |
| 9 | Tela |
| 13 | Escurecer |
| 17 | Clarear |

Os códigos dos demais modos não foram testados.

### Registro de imagem de camada (`0x01000500`)

`f64` hora, `i32` id, `u32` (1 ou `0xff01`), `u8` 4, `u8` 0, **`u32` tamanho na posição 18**, bloco `RPNG`. O conteúdo tem `22 + tamanho` bytes, sem nada no fim. Gravar o tamanho um byte antes faz o ibisPaint falhar com "Can't read data for N byte". O leitor daqui não percebe, porque acha o bloco pela palavra `RPNG`.

### Gravação (experimental)

O editor em Zig ([IPAINTV](https://github.com/eser-0112/IPAINTV-editor-de-arquivos-IPV-)) grava o estado final: cabeçalho, sessão, uma imagem por camada, um registro vazio de id `-1`, a imagem composta sobre branco e o bloco do fim (com a tabela). Quando há traços de pincel para contar, grava também um histórico (seção 16). Depois da correção do tamanho na posição 18, arquivos gravados assim abriram no ibisPaint, inclusive um projeto real com 16 camadas e 3 pastas.

No visualizador, os quadros da animação são montados com o recorte (bit 1) e os modos da tabela acima. Num desenho com uma camada de cada, a montagem com os dois fica muito mais perto da imagem pronta do arquivo do que sem eles (sobram 28 pixels diferentes, contra 589).

---

## 15. Entrada de pasta e o que um gravador precisa escrever

### Entrada de pasta (`0x03000403`)

Começa igual à de camada: id, marcas, opacidade, modo (0), `ffffffff` na 13, `80000000` na 17 e o nome. Depois do nome:

| posição (`N` = tamanho do nome) | valor |
|---|---|
| 23 + N | `ffffffff` |
| 27 + N | `00000200` |
| 31 + N | id da pasta de fora (`-5` = nível de cima) |
| 35 + N | 0 |
| 39 + N | id de um filho (o último de cima) |
| 43 + N | 1 |

A pasta vem **depois** (acima) de tudo que está dentro dela. Pastas podem ficar dentro de pastas; numa animação, a pasta do nível de cima é o quadro.

Na entrada de camada, depois do nome vêm: `ffffffff`, 0, id da pasta, 0, `80000000`, `ffffffff`.

Antes da primeira entrada há dois `u32`: a quantidade de entradas e a quantidade + 1.

### Bloco `RPNG`, campo a campo

`"RPNG"`, `u32` 45, `u32` 0, `u8` 0 e então, todos `u32`: largura e altura da tela, largura e altura da caixa pintada, x, y (contado de baixo), largura e altura do PNG, pixels de sobra no PNG, 0, tamanho em bytes da lista de trechos. Seguem a lista (pares `u16` pula/pinta), o tamanho do PNG e o PNG.

### Imagem composta

Também é um `0x01000500`: `f64` hora, `ffffffff`, `u32` 0, `u8` 0, `u8` 0, `u32` tamanho e um PNG comum, opaco (sobre branco).

### O que ainda é copiado de um arquivo real

Sessão (`0x01000200`) e boa parte do fecho (`0x01000600`) têm campos não decifrados; o gravador parte de um modelo e troca só o que conhece (datas, tamanho, título, ids, fps, quadro selecionado).

---

## 16. Traços e o replay (timelapse)

Descoberto com arquivos mínimos (um desenho com 2 traços, reaberto depois para mais 1) e **testado no ibisPaint**: arquivos alterados de propósito e arquivos gerados do zero.

### 16.1 O replay redesenha pelos traços

O ibisPaint não toca um vídeo guardado: ele **refaz o desenho** a partir dos registros do histórico. Espelhar os pontos de um arquivo faz o replay desenhar espelhado; traços inventados, com outra cor e outro tamanho, são aceitos. Trocar só as imagens das camadas não muda o que o replay mostra.

Um arquivo **sem** histórico abre e pode ser editado, mas o replay falha com `Need 0x03000600 chunk but not appeared`. O `03000600` é uma foto da pilha de camadas (duas listas de entradas `03000402`, mais entradas `03000603`).

### 16.2 O registro do traço (`02000300`)

Cabeçalho do conteúdo (40 bytes):

| posição | tipo | o que é |
|---|---|---|
| 0 | f64 | início do traço (segundos desde 1970) |
| 8 | f64 | fim do traço |
| 16 | u32 | 0 |
| 20 | u32 | 1 |
| 24 | u32 | `00007000` ou `00007080` (diferença desconhecida) |
| 28 | 4 bytes | cor RGBA |
| 32 | u32 | 1 |
| 36 | u32 | quantidade de pontos |

Depois vêm os pontos, **28 bytes** cada: `02 00 03 01 00 00 00 10`, `f64` tempo, `f32` x, `f32` y (pixels da tela) e `i32` -24 (o fecho do registro).

Por fim, um rabicho de 526 bytes com os ajustes do pincel. Na caneta, o **tamanho** é o `f32` logo depois de `01 01 00 02 02 00 00 01 70 00 02` + `00 00 00 00 27 22 00 00 00 01`. Na borracha o trecho começa com `00 03 00 00 00 03`, seguido do tamanho. O resto do rabicho não foi decifrado.

É o mesmo ponto de 28 bytes da seção 6: o que faltava era o cabeçalho com cor e quantidade.

Num projeto real havia 166 traços com outro cabeçalho (posições 16 a 27 = `00000001 00000003 00005000`), provavelmente borracha ou outra ferramenta.

### 16.3 Outros tipos vistos no histórico

| tipo | o que parece ser |
|---|---|
| `02000400` | balde |
| `03000300` | mudança de cor |
| `02000500`, `02000600`, `02000800` | transformações e formas (**palpite**) |

### 16.4 O que o gravador do IPAINTV põe no histórico

Só os traços de tinta do pincel feitos desde que o desenho foi aberto, usando um arquivo real como modelo para o que não foi decifrado. O replay no ibisPaint funcionou e o arquivo continuou editável. Balde, borracha, formas, texto e traços anteriores não aparecem no replay, e animações saem sem histórico. Cada traço guarda uma espessura só.
