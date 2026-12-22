"""Aba Teclado: efeitos que rodam dentro do próprio teclado, com cor, velocidade e sentido."""
from tkinter import colorchooser

import customtkinter as ctk
import numpy as np
from PIL import Image, ImageDraw

from . import efeitos_teclado as tec
from .effects import EFEITOS_PC
from .leds import NOMES_EFEITOS, SEPARADO_PADRAO
from .mais_efeitos import DUAS

TECLA, VAO = 8, 3          # pixels, no dobro do tamanho da tela


def _imagem_teclas(q):
    lin, col = q.shape[:2]
    img = Image.new("RGBA", (col * (TECLA + VAO) - VAO, lin * (TECLA + VAO) - VAO), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fundo = np.array([0.05, 0.06, 0.08])
    for y in range(lin):
        for x in range(col):
            c = tuple(int(v * 255) for v in np.maximum(q[y, x], fundo))
            d.rounded_rectangle((x * (TECLA + VAO), y * (TECLA + VAO), x * (TECLA + VAO) + TECLA - 1,
                                 y * (TECLA + VAO) + TECLA - 1), 3, fill=c)
    return ctk.CTkImage(img, size=(img.width // 2, img.height // 2))


class AbaTeclado:
    """Um teclado da família Akko. `p` é o Painel, de onde vêm as peças e a configuração."""

    def __init__(self, p, pai, nome):
        from .panel import CAMPO, CARTAO, CORES, FRACO, _rgb, usa_cor
        self.p, self.nome, self.L = p, nome, p.cfg["leds"]
        self._rgb, self._usa_cor_pc = _rgb, usa_cor
        self.sep = self.L["separados"].setdefault(nome, dict(SEPARADO_PADRAO))
        if self.sep["efeito"] == "arco-iris":           # nome antigo da onda colorida
            self.sep.update(efeito="tec-onda", colorido=True)

        c = self.c_efeito = p.cartao(pai, nome.removeprefix("Teclado "))
        self.sw_luz = p.chave(c, "Luz do teclado", True, self._luz)
        self.sw_luz.place(relx=1.0, x=-16, y=10, anchor="ne")
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(2, 8))
        self.sw_segue = p.chave(l, "Acompanhar as ventoinhas", self._segue(), self._acompanhar)
        self.sw_segue.pack(side="left")
        # os das ventoinhas também servem, mas aqui o teclado todo fica de uma cor só
        self.b_pc = p.botao(l, "", lambda: p._menu_efeitos(self.b_pc, {}, self._efeito), width=180, height=28)
        self.b_pc.configure(border_width=2, border_color=CAMPO)
        self.b_pc.pack(side="right")
        self.cats = self._segmentos(c, list(tec.CATEGORIAS), self._categoria)
        self.cats.pack(fill="x", padx=16, pady=(0, 8))
        self.grade = ctk.CTkFrame(c, fg_color="transparent", width=440, height=194)
        self.grade.pack(padx=10, pady=(0, 8))
        self.grade.grid_propagate(False)
        self.blocos, self._pintado = {}, {}

        c = p.cartao(pai, "Cor")
        self.sw_colorido = p.chave(c, "Colorido", False, self._colorido)
        self.sw_colorido.place(relx=1.0, x=-16, y=10, anchor="ne")
        g = ctk.CTkFrame(c, fg_color="transparent")
        g.pack(fill="x", padx=12)
        self.bolinhas = {}
        for cor in CORES:
            b = ctk.CTkButton(g, text="", width=30, height=30, corner_radius=15, fg_color=cor, hover_color=cor,
                              border_width=3, border_color=CARTAO, command=lambda cor=cor: self._cor(cor))
            b.pack(side="left", padx=3)
            self.bolinhas[cor] = b
        self.b_outra = p.botao(g, "Outra", self._outra_cor, width=56, height=28)
        self.b_outra.pack(side="left", padx=(6, 0))
        self.dica = ctk.CTkLabel(c, text="", font=p.f(12), text_color=FRACO, anchor="w", height=20)
        self.dica.pack(fill="x", padx=16, pady=(2, 6))
        self.qual = self._segmentos(c, ["1ª cor", "2ª cor"], lambda v: self.arrumar(), altura=24)
        self.qual.set("1ª cor")

        c = self.c_ajuste = p.cartao(pai, "Ajuste fino")
        self.s_brilho = p.deslizante(c, "Brilho", 5, 100, self._brilho(), self._novo_brilho)
        p.brilhos[nome] = lambda: self.s_brilho.mostrar(self._brilho())
        self.s_vel = p.deslizante(c, "Velocidade", 1, 5, self.sep.get("vel_teclado", 3), lambda v: self._ajuste("vel_teclado", v), "")
        self.s_vel.configure(number_of_steps=4)
        self.s_vel_pc = p.deslizante(c, "Velocidade", 20, 300, self.sep.get("velocidade", 100), lambda v: self._ajuste("velocidade", v))
        self.l_sentido = ctk.CTkFrame(c, fg_color="transparent")
        ctk.CTkLabel(self.l_sentido, text="Sentido", width=86, anchor="w", font=p.f()).pack(side="left")
        self.seg_sentido = self._segmentos(self.l_sentido, ["-"], self._sentido)
        self.seg_sentido.pack(side="left", fill="x", expand=True, padx=8)
        self._categoria(next((n for n, l in tec.CATEGORIAS.items() if self.sep["efeito"] in l), "Movimento"))
        self.arrumar()

    def _segmentos(self, pai, valores, comando, altura=28):
        from .panel import BORDA, CAMPO, DESTAQUE, DESTAQUE2, TEXTO
        return ctk.CTkSegmentedButton(pai, values=valores, command=comando, font=self.p.f(12), height=altura, fg_color=CAMPO,
                                      unselected_color=CAMPO, unselected_hover_color=BORDA, selected_color=DESTAQUE,
                                      selected_hover_color=DESTAQUE2, text_color=TEXTO, corner_radius=10)

    # ---------- estado ----------
    def _segue(self):
        return self.L["dispositivos"].get(self.nome, True)

    def _brilho(self):
        return self.L["brilhos"].get(self.nome, self.L["brilho"]) if self._segue() else self.sep["brilho"]

    def _aceso(self):
        if not self.L["ligado"]:
            return False
        return self.L["ventoinhas_ligadas"] if self._segue() else self.sep["efeito"] != "desligado"

    def _separar(self):
        """Passa a ter luz própria, sem susto: com o brilho que já estava."""
        if self._segue():
            self.sep["brilho"] = self._brilho()
            self.L["dispositivos"][self.nome] = False

    def _mudou(self):
        self.p.app.save()
        self.p.app.apply_leds()
        self.arrumar()

    # ---------- escolhas ----------
    def _luz(self, v):
        self._separar()
        if v:
            antes = self.sep.pop("antes", "fixo")
            if self.sep["efeito"] in ("desligado", "nao-mexer"):
                self.sep["efeito"] = antes
        elif self.sep["efeito"] != "desligado":
            self.sep["antes"] = self.sep["efeito"] if self.sep["efeito"] != "nao-mexer" else "fixo"
            self.sep["efeito"] = "desligado"
        self._mudou()

    def _acompanhar(self, v):
        if v:
            self.L["dispositivos"][self.nome] = True
        else:
            self._separar()
            if self.sep["efeito"] in ("nao-mexer", "desligado"):    # começa igual ao que estava aceso
                self.sep.update({k: self.L[k] for k in ("efeito", "cor", "cor2", "velocidade")})
                if self.sep["efeito"] == "arco-iris":
                    self.sep.update(efeito="tec-onda", colorido=True)
        self._mudou()

    def _efeito(self, k):
        self._separar()
        self.sep["efeito"] = k
        self._mudou()

    def _ajuste(self, chave, v):
        self._separar()
        self.sep[chave] = v
        self._mudou()

    def _novo_brilho(self, v):
        if self._segue():
            self.L["brilhos"][self.nome] = v
        else:
            self.sep["brilho"] = v
        self._mudou()

    def _colorido(self, v):
        if self.sep["efeito"] not in tec.EFEITOS or self._segue():
            self.sep["efeito"] = "tec-onda"
        self._ajuste("colorido", v)

    def _sentido(self, texto):
        k = self.sep["efeito"]
        self.sep.setdefault("sentidos", {})[k] = tec.sentidos(self.nome, k)[texto]
        self._mudou()

    def _chave_cor(self):
        return "cor2" if self.sep["efeito"] in DUAS and self.qual.get() == "2ª cor" else "cor"

    def _cor(self, cor):
        k = self.sep["efeito"]
        if self._segue() or k in ("nao-mexer", "desligado") or not self._aceita_cor(k):
            self.sep["efeito"] = "fixo"
        self._separar()
        self.sep["colorido"] = False
        self.sep[self._chave_cor()] = cor
        self._mudou()

    def _outra_cor(self):
        r = colorchooser.askcolor(color=self.sep.get(self._chave_cor(), "#FF2020"), parent=self.p, title="Cor do teclado")
        if r and r[1]:
            self._cor(r[1].upper())

    def _aceita_cor(self, k):
        return self._usa_cor_pc(k) if k in EFEITOS_PC else tec.usa_cor(self.nome, k)

    # ---------- desenho ----------
    def _categoria(self, nome):
        from .panel import BORDA, CAMPO, TEXTO
        self.cats.set(nome)
        for b in self.blocos.values():
            b.grid_remove()
        for i, k in enumerate(tec.disponiveis(self.nome, nome)):
            if k not in self.blocos:
                self.blocos[k] = ctk.CTkButton(
                    self.grade, text=tec.EFEITOS[k][0], compound="bottom", width=104, height=58, corner_radius=10,
                    border_width=2, border_color=CAMPO, fg_color=CAMPO, hover_color=BORDA, text_color=TEXTO,
                    font=self.p.f(12), command=lambda k=k: self._efeito(k))
            self.blocos[k].grid(row=i // 4, column=i % 4, padx=3, pady=3)
        self._pintar()

    def _pintar(self):
        from .panel import CAMPO, DESTAQUE
        proprio = self._aceso() and not self._segue()
        for k in tec.disponiveis(self.nome, self.cats.get()):
            colorido = bool(self.sep.get("colorido")) or not tec.usa_cor(self.nome, k)
            jeito = "colorido" if colorido else self.sep["cor"]
            if self._pintado.get(k) != jeito:
                self.blocos[k].configure(image=_imagem_teclas(tec.desenho(k, self._rgb(self.sep["cor"]), colorido)))
                self._pintado[k] = jeito
            self.blocos[k].configure(border_color=DESTAQUE if proprio and k == self.sep["efeito"] else CAMPO)

    def arrumar(self):
        from .panel import CAMPO, CARTAO, CORES, DESTAQUE
        k, segue = self.sep["efeito"], self._segue()
        for sw, v in ((self.sw_luz, self._aceso()), (self.sw_segue, segue), (self.sw_colorido, bool(self.sep.get("colorido")) and not segue)):
            sw.select() if v else sw.deselect()
        self._pintar()
        pc = not segue and k in EFEITOS_PC
        self.b_pc.configure(text=(NOMES_EFEITOS[k].replace("★ ", "") if pc else "Efeitos das ventoinhas") + "  ▾",
                            border_color=DESTAQUE if pc and self._aceso() else CAMPO)
        atual = None if segue or (self.sep.get("colorido") and not pc) else self.sep.get(self._chave_cor(), "#FF2020")
        for cor, b in self.bolinhas.items():
            b.configure(border_color=DESTAQUE if cor == atual else CARTAO)
        self.b_outra.configure(border_width=2 if atual and atual not in CORES else 0, border_color=DESTAQUE)
        self.dica.pack_forget()
        self.qual.pack_forget()
        (self.qual if pc and k in DUAS else self.dica).pack(fill="x", padx=16, pady=(2, 6))
        self.dica.configure(text="As luzes estão desligadas. Ligue em Luzes, lá em cima." if not self.L["ligado"] else
                            "O teclado está igual às ventoinhas. Escolha um efeito para separar." if segue else
                            "Este efeito tem cores próprias. Escolher uma cor muda para Cor fixa." if not self._aceita_cor(k) else
                            "Neste efeito o teclado todo fica da mesma cor." if pc else
                            "Aperte as teclas para ver este efeito." if k in tec.CATEGORIAS["Ao digitar"] else "")
        self.s_brilho.mostrar(self._brilho())
        for w in (self.s_vel.master, self.s_vel_pc.master, self.l_sentido):
            w.pack_forget()
        if segue:
            return
        if pc:
            self.s_vel_pc.mostrar(self.sep.get("velocidade", 100))
            self.s_vel_pc.master.pack(fill="x", padx=16, pady=(2, 8))
        elif k in tec.EFEITOS and k != "fixo":
            self.s_vel.mostrar(self.sep.get("vel_teclado", 3))
            self.s_vel.master.pack(fill="x", padx=16, pady=(2, 8))
        s = tec.sentidos(self.nome, k)
        if s:
            self.seg_sentido.configure(values=list(s))
            n = self.sep.get("sentidos", {}).get(k)
            self.seg_sentido.set(next((t for t, i in s.items() if i == n), list(s)[0]))
            self.l_sentido.pack(fill="x", padx=16, pady=(2, 10))
