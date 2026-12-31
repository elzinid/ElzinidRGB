"""Desenhos do menu lateral, feitos na hora (nenhum arquivo de imagem)."""
import math

import customtkinter as ctk
from PIL import Image, ImageDraw

T = 192             # desenha grande e reduz


def _inicio(d, c):
    d.line([(16, 94), (96, 24), (176, 94)], fill=c, width=15, joint="curve")
    d.line([(42, 84), (42, 168), (150, 168), (150, 84)], fill=c, width=15, joint="curve")
    d.rounded_rectangle((82, 116, 110, 168), 6, fill=c)


def _ventoinhas(d, c):
    d.ellipse((12, 12, 180, 180), outline=c, width=13)
    for k in range(4):
        a = k * math.pi / 2 + 0.3
        x, y = 96 + 36 * math.cos(a), 96 + 36 * math.sin(a)
        d.ellipse((x - 23, y - 23, x + 23, y + 23), fill=c)
    d.ellipse((82, 82, 110, 110), fill=c)


def _perifericos(d, c):
    d.rounded_rectangle((8, 50, 184, 146), 46, outline=c, width=13)
    d.rounded_rectangle((36, 91, 84, 105), 5, fill=c)
    d.rounded_rectangle((53, 74, 67, 122), 5, fill=c)
    d.ellipse((108, 96, 130, 118), fill=c)
    d.ellipse((134, 74, 156, 96), fill=c)


def _fitas(d, c):
    d.rounded_rectangle((8, 60, 184, 132), 18, outline=c, width=13)
    for i in range(3):
        d.ellipse((38 + i * 46, 82, 66 + i * 46, 110), fill=c)


def _telinha(d, c):
    d.ellipse((12, 12, 180, 180), outline=c, width=13)
    d.polygon([(76, 60), (76, 132), (138, 96)], fill=c)


def _ajustes(d, c):
    for y, x in ((44, 122), (96, 66), (148, 112)):
        d.rounded_rectangle((14, y - 6, 178, y + 6), 6, fill=c)
        d.ellipse((x - 21, y - 21, x + 21, y + 21), fill=c)


_DESENHOS = {"Início": _inicio, "Ventoinhas": _ventoinhas, "Periféricos": _perifericos, "Fitas": _fitas, "Telinha": _telinha, "Ajustes": _ajustes}


def icone(nome, cor, lado=20):
    img = Image.new("RGBA", (T, T), tuple(int(cor[i:i + 2], 16) for i in (1, 3, 5)) + (0,))
    _DESENHOS[nome](ImageDraw.Draw(img), cor)
    return ctk.CTkImage(img.resize((T // 2, T // 2), Image.LANCZOS), size=(lado, lado))
