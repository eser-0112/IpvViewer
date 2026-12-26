# SPDX-License-Identifier: AGPL-3.0-only
"""Testes com um .ipv sintético (montado aqui, sem arquivos de ninguém).

Rodar:  python3 -m unittest discover -s tests -v   (precisa de PYTHONPATH=src)
"""
import os
import struct
import sys
import unittest
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from ipv_viewer.ipv import ArquivoIPV, ErroIPV  # noqa: E402


def png(w, h, linhas):
    """Codificador PNG RGBA mínimo. linhas: lista de listas de (r,g,b,a)."""
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    cru = b"".join(b"\0" + b"".join(bytes(p) for p in l) for l in linhas)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(cru)) + chunk(b"IEND", b""))


def texto(s):
    return struct.pack(">H", len(s)) + s.encode()


def bloco(camada, tam, x, y, trechos, png_bytes, pw, ph):
    campos = struct.pack(">9i", *camada, *tam, x, y, pw, ph, 0)
    return (b"RPNG" + struct.pack(">ii", 45, 0) + b"\x04" + campos + b"\xff\xff\xff\x00"
            + struct.pack(">I", 2 * len(trechos)) + struct.pack(">%dH" % len(trechos), *trechos)
            + struct.pack(">I", len(png_bytes)) + png_bytes)


def ipv(w, h, blocos, animacao=0):
    cab = (b"\x01\x00\x01\x00\x00\x00\x00\x1d" + struct.pack(">d", 1.7e9) + struct.pack(">II", w, h)
           + texto("projeto") + texto("ibisPaint X") + texto("ver.14.1.2") + texto("teste T1")
           + b"\0" * 11 + b"\x01" + bytes([animacao]) + b"\0\0")
    return cab + b"".join(blocos) + b"\0" * 8 + texto("12345678-1234-1234-1234-123456789abc")


R, G, B, K = (255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255), (0, 0, 0, 255)
T = (0, 0, 0, 0)


class Testes(unittest.TestCase):
    def test_cabecalho(self):
        a = ArquivoIPV(ipv(4, 4, []))
        c = a.cabecalho
        self.assertEqual((c.largura, c.altura, c.app, c.versao), (4, 4, "ibisPaint X", "ver.14.1.2"))
        self.assertEqual(c.uuid, "12345678-1234-1234-1234-123456789abc")
        self.assertFalse(a.animacao)
        self.assertTrue(ArquivoIPV(ipv(4, 4, [], animacao=1)).animacao)

    def test_camada_cheia_vai_pro_lugar_certo(self):
        # caixa 2x2 em x=1, y=1 (de baixo pra cima) numa tela 4x4; pixels de baixo pra cima: R G / B K
        # as linhas do PNG vêm viradas: primeiro a linha de cima da fila (B K), depois (R G)
        p = png(2, 2, [[B, K], [R, G]])
        a = ArquivoIPV(ipv(4, 4, [bloco((4, 4), (2, 2), 1, 1, (0, 4), p, 2, 2)]))
        self.assertEqual(len(a.blocos), 1)
        self.assertEqual(a.blocos[0].tipo, "atual")
        w, h, px = a.renderizar(a.blocos[0])
        self.assertEqual((w, h), (4, 4))
        pix = lambda x, y: tuple(px[(y * w + x) * 4:(y * w + x) * 4 + 4])
        self.assertEqual(pix(1, 1), B)
        self.assertEqual(pix(2, 1), K)
        self.assertEqual(pix(1, 2), R)
        self.assertEqual(pix(2, 2), G)
        self.assertEqual(pix(0, 0), T)
        self.assertEqual(pix(3, 3), T)

    def test_trechos_transparentes(self):
        # caixa 2x2: trechos vazio1, pintado2, vazio1 -> pintados são o 2º e 3º pixel (de baixo pra cima)
        p = png(2, 1, [[R, G]])
        a = ArquivoIPV(ipv(2, 2, [bloco((2, 2), (2, 2), 0, 0, (1, 2, 1), p, 2, 1)]))
        w, h, px = a.renderizar(a.blocos[0])
        pix = lambda x, y: tuple(px[(y * w + x) * 4:(y * w + x) * 4 + 4])
        # fila bottom-up: [T R] [G T] -> de cima pra baixo: linha0 = G T, linha1 = T R
        self.assertEqual([pix(0, 0), pix(1, 0), pix(0, 1), pix(1, 1)], [G, T, T, R])

    def test_vazia_e_recorte(self):
        p = png(1, 1, [[R]])
        vazio = bloco((4, 4), (1, 1), 0, 0, (1,), png(1, 1, [[T]]), 1, 1)
        recorte = bloco((2, 2), (1, 1), 0, 0, (0, 1), p, 1, 1)
        a = ArquivoIPV(ipv(4, 4, [vazio, recorte]))
        self.assertEqual([b.tipo for b in a.blocos], ["vazia", "recorte"])

    def test_antigo_e_atual(self):
        p = png(1, 1, [[R]])
        b1 = bloco((4, 4), (1, 1), 0, 0, (0, 1), p, 1, 1)
        peq = bloco((2, 2), (1, 1), 0, 0, (0, 1), p, 1, 1)
        a = ArquivoIPV(ipv(4, 4, [b1, peq, b1]))
        self.assertEqual([b.tipo for b in a.blocos], ["antigo", "recorte", "atual"])
        self.assertTrue(a.blocos[2].repetido)

    def test_tabela_de_camadas_vira_quadros(self):
        # pasta 1 = {camada 2 (embaixo), camada 0}; pasta 9 = {camada 8}
        def reg(tipo, c):
            return struct.pack(">II", tipo, len(c)) + c + struct.pack(">i", -(len(c) + 8))

        def linha(ident, pai, pasta):
            c = struct.pack(">iBf", ident, 1, 1.0) + bytes(22) + struct.pack(">i", pai) + bytes(12)
            return reg(0x03000403 if pasta else 0x03000402, c)

        def imagem(ident, cor):
            b = bloco((2, 2), (1, 1), 0, 0, (0, 1), png(1, 1, [[cor]]), 1, 1)
            return reg(0x01000500, bytes(8) + struct.pack(">iIBI", ident, 1, 4, len(b)) + b)

        tabela = (linha(2, 1, False) + linha(0, 1, False) + linha(1, -5, True)
                  + linha(8, 9, False) + linha(9, -5, True))
        ajustes = reg(0x01000604, struct.pack(">II", 1, 12))
        d = (ipv(2, 2, [])[:0] + reg(0x01000100, ipv(2, 2, [])[8:37])
             + reg(0x01000200, texto("ibisPaint X") + texto("v") + texto("a") + bytes(40))
             + imagem(2, R) + imagem(8, B) + imagem(0, G)
             + reg(0x01000600, tabela + ajustes))
        a = ArquivoIPV(d)
        self.assertTrue(a.animacao)
        self.assertEqual(a.fps, 12)
        self.assertEqual([len(q.partes) for q in a.quadros], [2, 1])
        cor = lambda q: tuple(a.renderizar(q)[2][8:12])  # pixel de baixo à esquerda
        self.assertEqual([cor(q) for q in a.quadros], [G, B])  # G fica por cima de R
        self.assertEqual(ArquivoIPV(d, animacao=False).quadros, [])

    def test_nome_recorte_e_multiplicar(self):
        def reg(tipo, c):
            return struct.pack(">II", tipo, len(c)) + c + struct.pack(">i", -(len(c) + 8))

        def linha(ident, marcas, modo, nome, pai, pasta=False):
            c = (struct.pack(">iBfi", ident, marcas, 1.0, modo) + bytes(8) + texto(nome)
                 + bytes(8) + struct.pack(">i", pai) + bytes(12))
            return reg(0x03000403 if pasta else 0x03000402, c)

        def imagem(ident, cor, trechos):
            b = bloco((2, 1), (2, 1), 0, 0, trechos, png(1, 1, [[cor]]), 1, 1)
            return reg(0x01000500, bytes(8) + struct.pack(">iIBBI", ident, 1, 4, 0, len(b)) + b)

        cinza = (128, 128, 128, 255)
        # base pinta só o pixel da esquerda; as de cima pintam só o da direita ou o da esquerda
        tabela = (linha(0, 1, 0, "base", 9) + linha(1, 3, 0, "recorte fora", 9)
                  + linha(2, 3, 2, "sombra", 9) + linha(9, 1, 0, "", -5, True))
        d = (reg(0x01000100, ipv(2, 1, [])[8:37]) + reg(0x01000200, texto("ibisPaint X") + bytes(40))
             + imagem(0, R, (0, 1, 1)) + imagem(1, G, (1, 1)) + imagem(2, cinza, (0, 1, 1))
             + reg(0x01000600, tabela + reg(0x01000604, struct.pack(">II", 1, 12))))
        a = ArquivoIPV(d)
        self.assertEqual([b.nome for b in a.blocos], ["base", "recorte fora", "sombra"])
        px = a.renderizar(a.quadros[0])[2]
        self.assertEqual(tuple(px), (128, 0, 0, 255) + T)

    def test_modos_de_mistura(self):
        from ipv_viewer.ipv import MISTURAS, Quadro, _montar_quadro

        def camada(v):
            b = bloco((1, 1), (1, 1), 0, 0, (0, 1), png(1, 1, [[(v, v, v, 255)]]), 1, 1)
            return ArquivoIPV(ipv(1, 1, [b])).blocos[0]

        baixo, cima = camada(100), camada(200)
        esperado = {0: 200, 1: 255, 2: 78, 5: 157, 9: 222, 13: 100, 17: 200}
        for modo, valor in esperado.items():
            q = Quadro(0, 1, [(baixo, 1.0, False, 0), (cima, 1.0, False, modo)], (1, 1))
            self.assertEqual(tuple(_montar_quadro(q)[2]), (valor,) * 3 + (255,), modo)
        self.assertEqual(sorted(MISTURAS), [1, 2, 5, 9, 13, 17])

    def test_lixo(self):
        with self.assertRaises(ErroIPV):
            ArquivoIPV(b"isto nao e um ipv" * 10)
        with self.assertRaises(ErroIPV):
            ArquivoIPV(b"")


if __name__ == "__main__":
    unittest.main()
