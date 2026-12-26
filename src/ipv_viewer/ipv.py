# SPDX-License-Identifier: AGPL-3.0-only
"""Leitor de arquivos .ipv do ibisPaint X.

O formato não é documentado: tudo aqui vem de engenharia reversa (veja
docs/FORMATO.md). Este módulo não depende de numpy nem de Pillow. Para ler os
PNGs ele usa o GdkPixbuf (que já vem no GNOME/Flatpak) e, se não houver GTK,
cai para o Pillow.
"""
from __future__ import annotations

import bisect
import hashlib
import io
import re
import struct
from dataclasses import dataclass, field

PNG_SIG = b"\x89PNG\r\n\x1a\n"
MARCADOR_PONTO = b"\x02\x00\x03\x01\x00\x00\x00\x10"


class ErroIPV(Exception):
    """O arquivo não parece (ou não pôde ser lido como) um .ipv."""


# ---------------------------------------------------------------- PNG -> RGBA
try:  # caminho normal: GdkPixbuf (já vem junto com o GTK)
    import gi

    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf

    def decodificar_png(png: bytes):
        """Devolve (largura, altura, bytes RGBA sem linhas de enchimento)."""
        carregador = GdkPixbuf.PixbufLoader.new_with_type("png")
        carregador.write(png)
        carregador.close()
        pb = carregador.get_pixbuf()
        if pb is None:
            raise ErroIPV("PNG inválido")
        if not pb.get_has_alpha() or pb.get_n_channels() != 4:
            pb = pb.add_alpha(False, 0, 0, 0)
        w, h, passo = pb.get_width(), pb.get_height(), pb.get_rowstride()
        px = pb.get_pixels()
        if passo != w * 4:  # tira o enchimento no fim de cada linha
            px = b"".join(px[i * passo:i * passo + w * 4] for i in range(h))
        return w, h, bytes(px)

except (ImportError, ValueError):  # sem GTK: usa Pillow
    from PIL import Image

    def decodificar_png(png: bytes):
        im = Image.open(io.BytesIO(png)).convert("RGBA")
        return im.width, im.height, im.tobytes()


# ------------------------------------------------------------------- modelos
@dataclass
class Cabecalho:
    largura: int
    altura: int
    id_projeto: str
    app: str
    versao: str
    aparelho: str
    criado: float
    modo_animacao: bool | None  # None = não deu pra saber
    uuid: str | None


@dataclass
class Bloco:
    """Um bloco 'RPNG': a imagem de uma camada (ou de um quadro/recorte)."""

    pos: int
    camada: tuple[int, int]  # tamanho da área de origem
    tam: tuple[int, int]     # tamanho da caixa com o conteúdo
    x: int
    y: int                   # conta de baixo pra cima
    trechos: tuple[int, ...]  # vazio, pintado, vazio, pintado...
    png: bytes
    tipo: str = "recorte"    # atual | antigo | recorte | vazia
    repetido: bool = False
    nome: str = ""           # nome da camada, se o usuário renomeou

    @property
    def opacos(self) -> int:
        return sum(self.trechos[1::2])


# código da tabela de camadas -> como a cor de cima (s) se mistura com a de baixo (b)
MISTURAS = {
    1: lambda b, s: min(255, b + s),                       # Adicionar
    2: lambda b, s: (b * s + 127) // 255,                  # Multiplicar
    5: lambda b, s: ((2 * b * s + 127) // 255 if b < 128   # Sobrepor
                     else 255 - (2 * (255 - b) * (255 - s) + 127) // 255),
    9: lambda b, s: b + s - (b * s + 127) // 255,          # Tela
    13: min,                                               # Escurecer
    17: max,                                               # Clarear
}


@dataclass
class Camada:
    """Uma linha da tabela de camadas (no fim do arquivo)."""

    id: int
    visivel: bool      # bit 0 do byte 4 da entrada (docs/FORMATO.md, seção 13)
    opacidade: float
    pai: int           # id da pasta onde está (outro valor = nível de cima)
    pasta: bool
    nome: str = ""     # vazio = o usuário não renomeou
    recorte: bool = False      # bit 1: só pinta onde a camada de baixo tem tinta
    mistura: int = 0           # código do modo de mistura (veja MISTURAS)


@dataclass
class Quadro:
    """Um quadro de animação: uma pasta (ou camada solta) do nível de cima."""

    pos: int
    numero: int
    partes: list  # [(Bloco, opacidade, recorte, mistura)], de baixo pra cima
    tamanho: tuple[int, int]
    tipo: str = "quadro"
    repetido: bool = False


@dataclass
class ImagemPronta:
    """Um PNG comum guardado no arquivo (imagem final, miniaturas...)."""

    pos: int
    png: bytes
    largura: int
    altura: int
    tipo: str = "pronta"
    repetido: bool = False


Item = Bloco | ImagemPronta | Quadro


# ------------------------------------------------------------ leitura do .ipv
def _ler_cabecalho(d: bytes) -> Cabecalho:
    k = d.find(b"ibisPaint", 0, 400)
    if len(d) < 64 or k < 2:
        raise ErroIPV("Isso não parece um arquivo .ipv do ibisPaint X.")
    try:
        criado = struct.unpack(">d", d[8:16])[0]
        largura, altura = struct.unpack(">II", d[0x10:0x18])
        tam = struct.unpack(">H", d[0x18:0x1A])[0]
        id_projeto = d[0x1A:0x1A + tam].decode("latin-1")
        pos = k - 2
        textos = []
        for _ in range(3):
            n = struct.unpack(">H", d[pos:pos + 2])[0]
            textos.append(d[pos + 2:pos + 2 + n].decode("latin-1"))
            pos += 2 + n
    except (struct.error, UnicodeDecodeError) as e:
        raise ErroIPV("Cabeçalho do .ipv ilegível.") from e
    modo = None
    if len(d) > pos + 13 and d[pos + 11] == 1:
        modo = d[pos + 12] == 1
    achado = None
    resto = d[-160:].decode("latin-1")
    m = re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", resto)
    if m:
        achado = m.group(0)
    return Cabecalho(largura, altura, id_projeto, textos[0], textos[1], textos[2],
                     criado, modo, achado)


def _achar_blocos(d: bytes) -> list[Bloco]:
    blocos = []
    pos = 0
    while True:
        a = d.find(b"RPNG", pos)
        if a < 0:
            break
        pos = a + 1
        try:
            campos = struct.unpack(">9i", d[a + 13:a + 49])
            q = a + 49
            n = struct.unpack(">I", d[q + 4:q + 8])[0]
            if n % 2 or n > 4_000_000:
                continue
            lw, lh, bw, bh, x, y = campos[:6]
            if bw <= 0 or bh <= 0 or bw * bh > 100_000_000:
                continue
            trechos = struct.unpack(">%dH" % (n // 2), d[q + 8:q + 8 + n])
            if sum(trechos) != bw * bh:  # conferência: tem que fechar certinho
                continue
            r = q + 8 + n
            tam_png = struct.unpack(">I", d[r:r + 4])[0]
            png = d[r + 4:r + 4 + tam_png]
        except struct.error:
            continue
        if len(png) != tam_png or not png.startswith(PNG_SIG):
            continue
        blocos.append(Bloco(a, (lw, lh), (bw, bh), x, y, trechos, png))
    return blocos


# O arquivo é uma fila de registros: tipo (4), tamanho (4), conteúdo e
# -(tamanho + 8), que serve de conferência e permite andar de trás pra frente.
def _registro(d: bytes, p: int):
    """(tipo, início do conteúdo, tamanho, próxima posição) ou None."""
    if p + 12 > len(d):
        return None
    tipo, n = struct.unpack(">II", d[p:p + 8])
    if p + 12 + n > len(d) or struct.unpack(">i", d[p + 8 + n:p + 12 + n])[0] != -(n + 8):
        return None
    return tipo, p + 8, n, p + 12 + n


def _ler_registros(d: bytes):
    """(camadas, {id: (início, fim) da última imagem salva}, fps ou None)."""
    imagens, final, p = {}, None, 0
    while (r := _registro(d, p)) is not None:
        tipo, ini, n, p = r
        if tipo == 0x01000500 and n >= 12:
            imagens[struct.unpack(">i", d[ini + 8:ini + 12])[0]] = (ini, ini + n)
        elif tipo == 0x01000600:
            final = d[ini:ini + n]
    camadas, fps = [], None
    if final is None:
        return camadas, imagens, fps
    a = 0
    while (a := final.find(b"\x03\x00\x04", a)) >= 0:
        r = _registro(final, a)
        if r is None or r[2] < 47 or final[a + 3] not in (2, 3):
            a += 1
            continue
        c = final[r[1]:r[1] + r[2]]
        ident, visivel, opacidade = struct.unpack(">iBf", c[:9])
        # o nome vem no meio da entrada: o que está depois anda junto com ele
        n = struct.unpack(">H", c[21:23])[0]
        if len(c) < 47 + n:
            a += 1
            continue
        nome = c[23:23 + n].decode("utf-8", "replace")
        modo = struct.unpack(">i", c[9:13])[0]
        pai = struct.unpack(">i", c[31 + n:35 + n])[0]
        camadas.append(Camada(ident, visivel & 1 != 0, min(max(opacidade, 0.0), 1.0),
                              pai, final[a + 3] == 3, nome,
                              visivel & 2 != 0, modo))
        a = r[3]
    # ajustes de animação (quadros por segundo, pele de cebola...)
    a = final.find(b"\x01\x00\x06\x04")
    if a >= 0 and (r := _registro(final, a)) is not None and r[2] >= 8:
        fps = struct.unpack(">I", final[r[1] + 4:r[1] + 8])[0]
        fps = fps if 1 <= fps <= 120 else 12
    return camadas, imagens, fps


def _fim_do_png(d: bytes, p: int) -> int:
    q = p + 8
    while q + 12 <= len(d):
        n = struct.unpack(">I", d[q:q + 4])[0]
        tipo = d[q + 4:q + 8]
        if not tipo.isalpha() or n > len(d) - q - 12:
            return -1
        q += 12 + n
        if tipo == b"IEND":
            return q
    return -1


def _achar_pngs_soltos(d: bytes, ocupados: set[int]) -> list[ImagemPronta]:
    out = []
    p = 0
    while True:
        p = d.find(PNG_SIG, p)
        if p < 0:
            break
        e = _fim_do_png(d, p)
        if e < 0:
            p += 1
            continue
        if p not in ocupados:
            w, h = struct.unpack(">II", d[p + 16:p + 24])
            out.append(ImagemPronta(p, d[p:e], w, h))
        p = e
    return out


def _chave(item: Item) -> bytes:
    h = hashlib.blake2b(digest_size=12)
    h.update(item.png)
    if isinstance(item, Bloco):
        h.update(repr((item.camada, item.tam, item.x, item.y)).encode())
        h.update(struct.pack(">%dH" % len(item.trechos), *item.trechos))
    return h.digest()


class ArquivoIPV:
    """Um arquivo .ipv aberto, com as imagens já separadas por tipo."""

    def __init__(self, dados: bytes, nome: str = "", animacao: bool | None = None):
        """animacao: força o tipo (None = descobrir pelo arquivo)."""
        self.dados = dados
        self.nome = nome
        self.cabecalho = _ler_cabecalho(dados)
        c = self.cabecalho
        self.blocos = _achar_blocos(dados)
        soltos = _achar_pngs_soltos(dados, {self._pos_png(b) for b in self.blocos})
        self.camadas, self._imagens, fps = _ler_registros(dados)
        self.fps = fps or 12
        self._classificar(soltos)
        por_camada = self._blocos_por_camada()
        for camada in self.camadas:
            if camada.id in por_camada:
                por_camada[camada.id].nome = camada.nome
        # o byte do cabeçalho sozinho erra: há animação marcada com 0, mas que
        # tem o registro de ajustes de animação no fim
        if animacao is None:
            animacao = True if fps is not None else c.modo_animacao
        self.animacao = animacao
        self.quadros = self._montar_quadros() if animacao is not False else []
        self.itens: list[Item] = sorted([*self.blocos, *soltos], key=lambda i: i.pos)
        vistos = set()
        for i in self.itens:
            k = _chave(i)
            i.repetido = k in vistos
            vistos.add(k)
        inteiros = {
            _chave(i) for i in self.itens
            if (isinstance(i, Bloco) and i.camada == (c.largura, c.altura)
                and i.tipo != "vazia")
            or (isinstance(i, ImagemPronta) and (i.largura, i.altura) == (c.largura, c.altura))
        }
        self.imagens_inteiras_distintas = len(inteiros)
        if self.animacao is None:
            self.animacao = len(inteiros) >= 3
            self.quadros = self._montar_quadros() if self.animacao else []
        if not self.animacao:
            self.quadros = []
        self.itens.extend(self.quadros)
        self._pontos = None

    @staticmethod
    def _pos_png(b: Bloco) -> int:
        return b.pos + 49 + 8 + 2 * len(b.trechos) + 4

    @classmethod
    def abrir(cls, caminho: str, animacao: bool | None = None) -> "ArquivoIPV":
        with open(caminho, "rb") as f:
            return cls(f.read(), caminho.replace("\\", "/").rsplit("/", 1)[-1], animacao)

    def _classificar(self, soltos):
        c = self.cabecalho
        tela = (c.largura, c.altura)
        # "camadas atuais" = último grupo seguido de blocos do tamanho da tela
        k = len(self.blocos) - 1
        while k >= 0 and self.blocos[k].camada == tela:
            k -= 1
        ultimos = self._blocos_por_camada()
        atuais = {b.pos for b in ultimos.values()}
        for i, b in enumerate(self.blocos):
            if b.opacos == 0:
                b.tipo = "vazia"
            elif b.camada == tela:
                atual = b.pos in atuais if atuais else i > k
                b.tipo = "atual" if atual else "antigo"
            else:
                b.tipo = "recorte"

    def _blocos_por_camada(self) -> dict[int, Bloco]:
        """{id da camada: bloco da última imagem salva}, segundo a tabela."""
        tela = (self.cabecalho.largura, self.cabecalho.altura)
        por_pos = sorted((b.pos, b) for b in self.blocos if b.camada == tela)
        posicoes = [p for p, _ in por_pos]
        saida = {}
        for camada in self.camadas:
            faixa = self._imagens.get(camada.id)
            if camada.pasta or faixa is None:
                continue
            k = bisect.bisect_left(posicoes, faixa[0])
            if k < len(posicoes) and posicoes[k] < faixa[1]:
                saida[camada.id] = por_pos[k][1]
        return saida

    def _montar_quadros(self) -> list[Quadro]:
        tela = (self.cabecalho.largura, self.cabecalho.altura)
        blocos = self._blocos_por_camada()
        if not blocos:  # sem tabela: cada imagem atual é um quadro
            return [Quadro(b.pos, n, [(b, 1.0, False, 0)], tela) for n, b in enumerate(
                (b for b in self.blocos if b.tipo == "atual"), 1)]
        por_id = {c.id: c for c in self.camadas}
        quadros: dict[int, list] = {}
        bases: dict[int, bool] = {}  # por pasta: a camada que serve de base apareceu?
        for camada in self.camadas:  # a tabela vai de baixo (1º quadro) pra cima
            if camada.id < 0:
                continue
            topo, visivel, opacidade, vistos = camada, camada.visivel, camada.opacidade, set()
            while topo.pai in por_id and topo.pai not in vistos:
                vistos.add(topo.pai)
                topo = por_id[topo.pai]
                visivel = visivel and topo.visivel
                opacidade *= topo.opacidade
            partes = quadros.setdefault(topo.id, [])
            aparece = visivel and camada.id in blocos
            if camada.pasta:
                continue
            if not camada.recorte:
                bases[camada.pai] = aparece
            elif not bases.get(camada.pai, False):  # base escondida leva o recorte junto
                aparece = False
            if aparece:
                partes.append((blocos[camada.id], opacidade, camada.recorte,
                               camada.mistura))
        return [Quadro(min((p[0].pos for p in partes), default=0), n, partes, tela)
                for n, partes in enumerate(quadros.values(), 1)]

    # -- informações extras
    def pontos_de_caneta(self):
        """(quantidade, primeiro_instante, ultimo_instante) dos pontos da caneta.

        Só entendi esse registro no app 13.x; em outras versões pode dar 0.
        """
        if self._pontos is None:
            d, n, t0, t1, p = self.dados, 0, None, None, 0
            while True:
                p = d.find(MARCADOR_PONTO, p)
                if p < 0 or p + 24 > len(d):
                    break
                t = struct.unpack(">d", d[p + 8:p + 16])[0]
                if 1.4e9 < t < 2.5e9:
                    n += 1
                    t0 = t if t0 is None else min(t0, t)
                    t1 = t if t1 is None else max(t1, t)
                p += 28
            self._pontos = (n, t0, t1)
        return self._pontos

    # -- montagem das imagens
    def renderizar(self, item: Item, tela_inteira: bool | None = None):
        """Devolve (largura, altura, bytes RGBA) da imagem do item."""
        if isinstance(item, ImagemPronta):
            return decodificar_png(item.png)
        if isinstance(item, Quadro):
            return _montar_quadro(item)
        if tela_inteira is None:
            tela_inteira = item.tipo in ("atual", "antigo")
        return _montar_camada(item, tela_inteira)


def _montar_quadro(q: Quadro):
    w, h = q.tamanho
    saida = bytearray(w * h * 4)
    base = b""  # alfa da última camada sem recorte
    for bloco, opacidade, recorte, mistura in q.partes:
        misturar = MISTURAS.get(mistura)
        px = _montar_camada(bloco, True)[2]
        forca = round(opacidade * 255)
        alfa = px[3::4]
        if not recorte:
            base = alfa
        # anda só onde a camada tem tinta (o resto é transparente)
        for m in re.finditer(rb"[^\x00]+", alfa):
            for i in range(m.start() * 4, m.end() * 4, 4):
                sa = (px[i + 3] * forca + 127) // 255
                if recorte:
                    sa = (sa * base[i // 4] + 127) // 255
                if misturar and sa and saida[i + 3]:
                    # sobre tinta, a cor é a mistura; sobre o vazio, a própria cor
                    da = saida[i + 3]
                    cor = bytes((px[i + k] * (255 - da) + misturar(saida[i + k], px[i + k]) * da + 127) // 255
                                for k in range(3))
                    oa = sa + (da * (255 - sa) + 127) // 255
                    for k in range(3):
                        saida[i + k] = min(255, (cor[k] * sa + saida[i + k] * (oa - sa) + oa // 2) // oa)
                    saida[i + 3] = oa
                    continue
                if sa == 255:
                    saida[i:i + 4] = px[i:i + 4]
                elif sa:
                    da = (saida[i + 3] * (255 - sa) + 127) // 255
                    oa = sa + da
                    for k in range(3):
                        saida[i + k] = (px[i + k] * sa + saida[i + k] * da + oa // 2) // oa
                    saida[i + 3] = oa
    return w, h, bytes(saida)


def _montar_camada(b: Bloco, tela_inteira: bool):
    bw, bh = b.tam
    w, h, px = decodificar_png(b.png)
    if b.opacos > w * h:
        raise ErroIPV("PNG menor do que a lista de trechos pede.")
    # 1) as linhas do PNG estão de cabeça pra baixo: vira de volta e lê em fila
    linhas = [px[i * w * 4:(i + 1) * w * 4] for i in range(h)]
    fila = b"".join(reversed(linhas))
    # 2) encaixa os pixels pintados nos lugares dados pela lista de trechos
    caixa = bytearray(bw * bh * 4)  # linhas de baixo pra cima
    pos = lido = 0
    for i, n in enumerate(b.trechos):
        if i & 1 and n:
            caixa[pos * 4:(pos + n) * 4] = fila[lido * 4:(lido + n) * 4]
            lido += n
        pos += n
    # 3) a caixa foi montada de baixo pra cima: vira pra ficar de cima pra baixo
    linhas_caixa = [bytes(caixa[r * bw * 4:(r + 1) * bw * 4]) for r in range(bh)][::-1]
    if not tela_inteira:
        return bw, bh, b"".join(linhas_caixa)
    lw, lh = b.camada
    tela = bytearray(lw * lh * 4)
    topo = lh - b.y - bh  # o y do arquivo conta de baixo pra cima
    for j, linha in enumerate(linhas_caixa):
        dy = topo + j
        if not 0 <= dy < lh:
            continue
        x0, x1 = max(b.x, 0), min(b.x + bw, lw)
        if x1 <= x0:
            continue
        tela[(dy * lw + x0) * 4:(dy * lw + x1) * 4] = linha[(x0 - b.x) * 4:(x1 - b.x) * 4]
    return lw, lh, bytes(tela)
