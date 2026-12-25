# QR code de pincel do ibisPaint X (`IPBZ`)

Estudo por engenharia reversa de 6 pincéis (5 imagens; uma tem dois QRs). "Confirmado" = confere em todas as amostras; "palpite" = ainda não testado.

## Por fora

| posição | o que é |
|---|---|
| 0 | `IPBZ` |
| 4 | `u32`, parece ser a versão do app que gerou (110200, 120101, 100100, 100000, 90200) — **palpite** |
| 8 | dados comprimidos em DEFLATE cru (sem cabeçalho zlib) |

Leia os bytes crus do QR: converter para texto estraga o conteúdo.

## Por dentro (descomprimido, big-endian)

É um registro no mesmo formato do `.ipv`: tipo `01 00 02 02`, `u32` tamanho, conteúdo e `-(tamanho + 8)` no fim (confirmado). As posições contam do começo do registro.

| posição | tipo | o que é |
|---|---|---|
| 8 | u16 | 2 |
| 14 | u16 | id do material (**palpite**) |
| 18 | u16 | tipo do pincel (**palpite**) |
| 20 | f32 | tamanho |
| 24 | f32 | tamanho máximo (**palpite**) |
| 28, 32 | f32 | desconhecido |
| 36 | f32 | opacidade (**palpite**; há um pincel com 2.0) |
| 40 | f32 | segunda opacidade (**palpite**) |
| 44 | f32 | ângulo em graus |
| 48 | f32 | espaçamento, em fração do tamanho |
| 52 | f32 | fluxo |
| 56 | 4 bytes | marcas, desconhecidas |
| 60 | 24 × f32 | curvas / dinâmica, desconhecidas |
| 156 | u32 = 16 | seguido do UUID do pincel |
| 176 | u32 = 16 | seguido de um hash (repete entre alguns pincéis) |
| 196 | u16 | tamanho do nome |
| 198 | bytes | nome; emojis vêm em CESU-8 |

Depois do nome há mais marcas, alguns números e uma referência de 16 bytes, provavelmente à textura da ponta. Ela não é igual em todos.

## O que o QR não traz

O **desenho da ponta** não está no QR (não há PNG nem `RPNG` dentro). Quem importa o pincel precisa desenhar a ponta por conta própria, então o traço não fica igual ao do ibisPaint.
