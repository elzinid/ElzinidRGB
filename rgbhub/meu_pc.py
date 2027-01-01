"""A foto do PC na aba Início, recortada na diagonal. Só a foto: ele não quis cliques, giro nem modelo 3D.

Foto nova: mude CAIXA e CONTORNO aqui e rode ferramentas/meupc/recortar.py."""
import os
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageTk

CAIXA = 30, 710, 1140, 1870                             # onde o PC está na foto
CONTORNO = [(25, 132), (699, 27), (1082, 98), (1066, 903), (1063, 944), (1031, 954), (1003, 937), (764, 1070), (755, 1109),
            (712, 1133), (641, 1113), (608, 1068), (137, 915), (121, 929), (89, 915), (73, 891), (68, 885)]


def arquivo():
    from .panel import recurso
    return recurso(os.path.join("meupc", "diagonal.webp"))


class MeuPC:
    def __init__(self, p, pai, fundo):
        self.p, self.fundo = p, fundo
        self.tela = tk.Label(pai, bd=0, bg=fundo)
        self.tela.pack(expand=True, padx=14, pady=14)

    def tamanho(self, alto):
        alto = round(alto * ctk.ScalingTracker.get_widget_scaling(self.p))
        with Image.open(arquivo()) as f:
            f = f.convert("RGBA")
        f = f.resize((round(f.width * alto / f.height), alto), Image.LANCZOS)
        img = Image.new("RGB", f.size, self.fundo)
        img.paste(f, (0, 0), f)
        self._foto = ImageTk.PhotoImage(img)
        self.tela.configure(image=self._foto)
