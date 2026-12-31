"""O desenho do teclado nas telas de configuração, e qual tecla está embaixo do mouse."""
from functools import lru_cache

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont

from .teclas import LINHAS

LARG, ALT = 16, 6                       # em teclas


def _caber(texto, fonte, espaco):
    if fonte.getlength(texto) <= espaco:
        return texto
    while texto and fonte.getlength(texto + "…") > espaco:
        texto = texto[:-1]
    return texto + "…"


VINHO, CINZA = "#8C0D0D", "#6A6A6A"          # tecla com ajuste próprio e tecla de tipo especial


@lru_cache(4096)
def _peca(t, larg, texto, fundo, baixo, cheio, marcada):
    """Uma tecla pronta. `t` = tamanho em pixels e `cheio` = altura da parte afundada."""
    from .panel import DESTAQUE, FRACO, TEXTO
    img = Image.new("RGBA", (round(larg * t), t), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x1, y1 = img.width - 4, t - 4
    r, g, b = (int(fundo[i:i + 2], 16) for i in (1, 3, 5))
    claro = r * 0.3 + g * 0.59 + b * 0.11 > 140
    d.rounded_rectangle((3, 3, x1, y1), 10, fill=fundo)
    if cheio:
        d.rounded_rectangle((3, y1 - cheio, x1, y1), 6, fill=DESTAQUE)
    if marcada:
        d.rounded_rectangle((3, 3, x1, y1), 10, outline=DESTAQUE if claro else TEXTO, width=5)
    m = (3 + x1) / 2
    d.text((m, 3 + t * (0.28 if baixo else 0.45)), texto, font=_fonte(round(t * 0.27)), fill="#000000" if claro else TEXTO, anchor="mm")
    if baixo:
        num = _fonte(round(t * 0.23))
        d.text((m, 3 + t * 0.63), _caber(baixo, num, x1 - 9), font=num,
               fill="#000000" if claro else TEXTO if cheio else FRACO, anchor="mm")
    return img


@lru_cache(8)
def _fonte(tam):
    return ImageFont.truetype("segoeui.ttf", tam)


def desenhar(tecla, estilo, afundadas=None, marcadas=()):
    """`tecla` = tamanho em pontos da tela. `estilo(posição)` -> (cor de fundo, texto de baixo)."""
    t = tecla * 2
    img = Image.new("RGBA", (LARG * t, ALT * t), (0, 0, 0, 0))
    for y, linha in enumerate(LINHAS):
        x = 0
        for p, texto, larg in linha:
            if p is not None:
                f = min(1, (afundadas or {}).get(p, 0) / 4)
                img.paste(_peca(t, larg, texto, *estilo(p), round(f * (t - 7)) if f > 0.02 else 0, p in marcadas), (round(x), y * t))
            x += larg * t
    return ctk.CTkImage(img, size=(LARG * tecla, ALT * tecla))


def qual(rotulo, e, tecla):
    """Posição da tecla clicada em `rotulo` (o desenho fica no meio dele), ou None."""
    k = tecla * rotulo._get_widget_scaling()
    x = (e.x_root - rotulo.winfo_rootx() - (rotulo.winfo_width() - LARG * k) / 2) / k
    y = (e.y_root - rotulo.winfo_rooty() - (rotulo.winfo_height() - ALT * k) / 2) / k
    if 0 <= y < ALT and x >= 0:
        for p, _, larg in LINHAS[int(y)]:
            if x < larg:
                return p
            x -= larg
    return None
