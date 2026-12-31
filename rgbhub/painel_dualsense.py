"""Periféricos > DualSense: a barra de luz e as luzes de jogador do controle do PS5."""
import customtkinter as ctk
import numpy as np
from PIL import Image, ImageDraw

from . import dualsense, dualsense_efeitos as efeitos
from .painel_teclado import AbaTeclado
from .paleta import Paleta

DICAS = {"tela": "Acompanha as cores do que aparece no monitor principal.",
         "ventoinhas": "Faz o mesmo efeito das ventoinhas, junto com elas.",
         "botoes": "Cada botão acende na cor do símbolo dele.",
         "analogicos": "Cada direção tem uma cor. Solto, fica na cor escolhida.",
         "inclinar": "Muda de cor quando você inclina o controle para os lados.",
         "temperatura": "Placa de vídeo: azul fria, verde morna, vermelha quente.",
         "uso": "Processador: verde folgado, amarelo na metade, vermelho no limite.",
         "bateria": "Verde com a bateria cheia, amarela na metade e vermelha no fim."}
SEM_COR = "Este efeito tem cores próprias. Escolher uma cor muda para Cor fixa."
NOMES_CORES = {"som": ["Baixo", "Alto"], "gatilhos": ["Solto", "Apertado"]}
VIGIA = 1000        # ms entre uma olhada e outra


def _imagem(e, k=1.0):
    """Os dois riscos de luz ao lado do touchpad, com as cores por onde o efeito passa."""
    cores = (efeitos.amostras(e) * 255).astype(np.uint8)
    S = 4
    img = Image.new("RGBA", (76 * S, 30 * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([v * S for v in (20, 1, 56, 27)], 4 * S, fill="#3A3A3A")
    for x in (11, 61):
        for i, c in enumerate(cores.tolist()):
            y = 1 + i * 26 / 40
            d.rectangle([x * S, y * S, (x + 4) * S, (y + 0.65) * S], fill=tuple(c))
    return ctk.CTkImage(img.resize((152, 60), Image.LANCZOS), size=(round(76 * k), round(30 * k)))


class AbaDualSense:
    """`p` é o Painel, de onde vêm as peças e a configuração. Quem fala com o controle é `p.app.dualsense`."""
    _segmentos = AbaTeclado._segmentos

    def __init__(self, p, pai):
        from .panel import BORDA, CAMPO, FRACO, TEXTO
        self.p, self.pai, self.c, self.luz = p, pai, p.cfg["dualsense"], p.app.dualsense
        esq, dir_ = p.colunas(pai)
        c = p.cartao(esq, dualsense.NOME)
        self.titulo = c.winfo_children()[-1]
        self.sw_luz = p.chave(c, "Luz do controle", self.c["ligado"], lambda v: self._mudar(ligado=v))
        self.sw_luz.place(relx=1.0, x=-16, y=10, anchor="ne")
        self.estado = ctk.CTkLabel(c, text="Procurando o controle...", font=p.f(12), text_color=FRACO, anchor="w", height=20)
        self.estado.pack(fill="x", padx=16, pady=(0, 8))
        self.cats = self._segmentos(c, list(efeitos.CATEGORIAS), self._categoria)
        self.cats.pack(fill="x", padx=16, pady=(0, 6))
        grade = ctk.CTkFrame(c, fg_color="transparent")
        grade.pack(fill="x", padx=12, pady=(0, 8))
        grade.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="bloco")
        self.blocos, self._imagens = {}, {}
        for i in range(12):                 # os mesmos 12 botões servem a todas as categorias
            b = ctk.CTkButton(grade, text="", compound="bottom", width=90, corner_radius=10, border_width=2, border_color=CAMPO,
                              fg_color=CAMPO, hover_color=BORDA, text_color=TEXTO, font=p.f(12))
            b.grid(row=i // 4, column=i % 4, padx=3, pady=3, sticky="ew")
            self.blocos[i] = b
        ctk.CTkLabel(c, text="Luzes de jogador (embaixo do touchpad)", font=p.f(12), text_color=FRACO, anchor="w",
                     height=20).pack(fill="x", padx=16)
        self.jogador = self._segmentos(c, list(dualsense.JOGADOR), lambda v: self._mudar(jogador=v))
        self.jogador.pack(fill="x", padx=16, pady=(2, 12))

        c = p.cartao(dir_, "Cor")
        self.paleta = Paleta(c, p, self._cor, "Cor do DualSense")
        self.paleta.pack(fill="x", padx=12)
        self.dica = ctk.CTkLabel(c, text="", font=p.f(12), text_color=FRACO, anchor="w", height=20)
        self.qual = self._segmentos(c, ["1ª cor", "2ª cor"], lambda v: self.arrumar(), altura=24)
        self.qual.set("1ª cor")
        c = p.cartao(dir_, "Ajuste fino")
        self.s_brilho = p.deslizante(c, "Brilho", 5, 100, self.c["brilho"], lambda v: self._mudar(brilho=v))
        self.s_vel = p.deslizante(c, "Velocidade", 20, 300, self.c["velocidade"], lambda v: self._mudar(velocidade=v))
        if self.c["efeito"] not in efeitos.EFEITOS:
            self.c["efeito"] = "fixo"
        self.cats.set(next(n for n, l in efeitos.CATEGORIAS.items() if self.c["efeito"] in l))
        self.tamanho()
        self.arrumar()
        self._vigiar()

    # ---------- escolhas ----------
    def _mudar(self, **kw):
        self.c.update({"ligado": True, **kw})
        self.p.app.save()
        self.luz.mudou()
        self.arrumar()

    def _categoria(self, nome):
        self.cats.set(nome)
        self._pintar()

    def _segunda(self):
        return self.c["efeito"] in efeitos.DUAS and self.qual.get() == self.qual.cget("values")[1]

    def _cor(self, cor):
        if not efeitos.usa_cor(self.c["efeito"]):
            self.c["efeito"] = "fixo"
            self.cats.set("Clássicos")
        self._mudar(**{"cor2" if self._segunda() else "cor": cor})

    # ---------- desenho ----------
    def _vigiar(self):
        if not self.pai.winfo_exists():
            return
        self.pai.after(VIGIA, self._vigiar)
        modelo, bat = self.luz.modelo, self.luz.bateria
        texto = "Controle desligado ou longe. A luz entra sozinha quando ele conectar."
        if modelo:
            texto = "Conectado " + ("por Bluetooth" if self.luz.sem_fio else "pelo cabo")
            if bat:
                texto += f", bateria em {bat[0]}%" + (" (carregando)" if bat[1] and bat[0] < 100 else "")
            extra = self.luz.aviso or self.luz.ef.info
            texto += f" · {extra}" if extra else ""
        if self.estado.cget("text") != texto:
            self.estado.configure(text=texto)
            self.titulo.configure(text=modelo or dualsense.NOME)

    def tamanho(self):
        for b in self.blocos.values():
            b.configure(height=66 if self.p.largo else 60)
        self._imagens.clear()
        self._pintar()

    def _pintar(self):
        from .panel import CAMPO, DESTAQUE
        lista = efeitos.CATEGORIAS[self.cats.get()]
        for i, b in self.blocos.items():
            if i >= len(lista):
                b.grid_remove()
                continue
            k = lista[i]
            jeito = k, *((self.c["cor"], self.c["cor2"]) if efeitos.usa_cor(k) else ())
            if jeito not in self._imagens:
                if len(self._imagens) > 150:
                    self._imagens.clear()
                self._imagens[jeito] = _imagem({**self.c, "efeito": k}, 1.1 if self.p.largo else 1.0)
            b.configure(text=efeitos.EFEITOS[k], image=self._imagens[jeito], command=lambda k=k: self._mudar(efeito=k),
                        border_color=DESTAQUE if self.c["ligado"] and k == self.c["efeito"] else CAMPO)
            b.grid()

    def arrumar(self):
        k = self.c["efeito"]
        self.sw_luz.select() if self.c["ligado"] else self.sw_luz.deselect()
        self.jogador.set(self.c["jogador"])
        self._pintar()
        if k in efeitos.DUAS:
            nomes = NOMES_CORES.get(k, ["1ª cor", "2ª cor"])
            if self.qual.cget("values") != nomes:
                i = self.qual.cget("values").index(self.qual.get())
                self.qual.configure(values=nomes)
                self.qual.set(nomes[i])
        self.paleta.marcar(self.c["cor2" if self._segunda() else "cor"] if efeitos.usa_cor(k) else None)
        self.dica.pack_forget()
        self.qual.pack_forget()
        self.dica.configure(text=DICAS.get(k, "" if efeitos.usa_cor(k) else SEM_COR))
        (self.qual if k in efeitos.DUAS else self.dica).pack(fill="x", padx=16, pady=(2, 6))
        self.s_brilho.master.pack_forget()
        self.s_vel.master.pack_forget()
        self.s_brilho.master.pack(fill="x", padx=16, pady=(2, 8))
        if efeitos.usa_tempo(k):
            self.s_vel.master.pack(fill="x", padx=16, pady=(2, 8))
