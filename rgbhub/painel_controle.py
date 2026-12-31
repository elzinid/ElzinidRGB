"""Periféricos > Controle: as luzes em volta dos analógicos do 8BitDo Ultimate 2."""
import logging
import math
import threading

import customtkinter as ctk
from PIL import Image, ImageDraw

from . import controle
from .painel_teclado import AbaTeclado
from .paleta import Paleta

log = logging.getLogger("rgbhub.controle")
EFEITOS = {"arco-iris": "Arco-íris", "fixo": "Cor fixa", "duas": "Uma cor por lado",
           "degrade": "Degradê", "fogo": "Anel de fogo", "rastro": "Segue o analógico"}
DUAS = ("duas", "degrade", "fogo", "rastro")
DICAS = {"arco-iris": "Este efeito tem cores próprias. Escolher uma cor muda para Cor fixa.",
         "fixo": "Os dois analógicos ficam da mesma cor."}
NOMES_CORES = {"duas": ["Esquerdo", "Direito"], "degrade": ["Em cima", "Embaixo"]}
VIGIA = 4000        # ms entre uma olhada e outra, só com a aba na tela


def _imagem_aneis(e, k=1.0):
    """Os dois anéis de 12 luzes. É ilustrativo nos efeitos que se mexem."""
    ef = e["efeito"]
    if ef == "fogo":
        q = [e["cor"] if i % 12 < 4 else e["cor2"] for i in range(24)]
    elif ef == "rastro":
        q = [e["cor"] if i % 12 in (1, 2, 3) else e["cor2"] for i in range(24)]
    else:
        q = controle.aneis(e)
    S, r, bola = 4, 17, 3.4
    img = Image.new("RGBA", (100 * S, 44 * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, c in enumerate(q):
        a = i % 12 * math.pi / 6
        x, y = (24 if i < 12 else 76) + r * math.sin(a), 22 - r * math.cos(a)
        d.ellipse([v * S for v in (x - bola, y - bola, x + bola, y + bola)], fill=c)
    for x in (24, 76):
        d.ellipse([v * S for v in (x - 9, 13, x + 9, 31)], fill="#3A3A3A")
    return ctk.CTkImage(img.resize((200, 88), Image.LANCZOS), size=(round(100 * k), round(44 * k)))


class AbaControle:
    """`p` é o Painel, de onde vêm as peças e a configuração."""
    _segmentos = AbaTeclado._segmentos

    def __init__(self, p, pai):
        from .panel import BORDA, CAMPO, FRACO, TEXTO
        self.p, self.pai, self.c = p, pai, p.cfg["controle"]
        self.ligado, self.pendente, self._ocupado = None, False, False
        esq, dir_ = p.colunas(pai)
        c = p.cartao(esq, controle.nome() or "Controle")
        self.titulo = c.winfo_children()[-1]        # vira o nome do modelo quando ele é achado
        self.sw_luz = p.chave(c, "Luz do controle", self.c["ligado"], self._luz)
        self.sw_luz.place(relx=1.0, x=-16, y=10, anchor="ne")
        self.estado = ctk.CTkLabel(c, text="Procurando o controle...", font=p.f(12), text_color=FRACO, anchor="w", height=20)
        self.estado.pack(fill="x", padx=16, pady=(0, 8))
        grade = ctk.CTkFrame(c, fg_color="transparent")
        grade.pack(fill="x", padx=12, pady=(0, 12))
        grade.grid_columnconfigure((0, 1, 2), weight=1, uniform="bloco")
        self.blocos, self._pintado = {}, {}
        for i, (k, nome) in enumerate(EFEITOS.items()):
            b = self.blocos[k] = ctk.CTkButton(
                grade, text=nome, compound="bottom", width=130, corner_radius=10, border_width=2, border_color=CAMPO,
                fg_color=CAMPO, hover_color=BORDA, text_color=TEXTO, font=p.f(12), command=lambda k=k: self._mudar(efeito=k))
            b.grid(row=i // 3, column=i % 3, padx=3, pady=3, sticky="ew")

        c = p.cartao(dir_, "Cor")
        self.paleta = Paleta(c, p, self._cor, "Cor do controle")
        self.paleta.pack(fill="x", padx=12)
        self.dica = ctk.CTkLabel(c, text="", font=p.f(12), text_color=FRACO, anchor="w", height=20)
        self.qual = self._segmentos(c, ["1ª cor", "2ª cor"], lambda v: self.arrumar(), altura=24)
        self.qual.set("1ª cor")
        c = p.cartao(dir_, "Ajuste fino")
        self.s_brilho = p.deslizante(c, "Brilho", 5, 100, self.c["brilho"], lambda v: self._mudar(brilho=v))
        self.s_vel = p.deslizante(c, "Velocidade", 1, 15, self.c["velocidade"], lambda v: self._mudar(velocidade=v), "")
        self.tamanho()
        self.arrumar()
        self._espera = pai.after(VIGIA, self._vigiar)
        pai.bind("<Map>", lambda e: self._vigiar())     # olha na hora em que a aba aparece

    # ---------- escolhas ----------
    def _mudar(self, **kw):
        self.c.update({"ligado": True, **kw})
        self.p.app.save()
        self.arrumar()
        self.pendente = True
        self._mandar()

    def _luz(self, v):
        self._mudar(ligado=v)

    def _segunda(self):
        return self.c["efeito"] in DUAS and self.qual.get() == self.qual.cget("values")[1]

    def _cor(self, cor):
        if self.c["efeito"] == "arco-iris":
            self.c["efeito"] = "fixo"
        self._mudar(**{"cor2" if self._segunda() else "cor": cor})

    # ---------- aparelho ----------
    def _mandar(self):
        """Um envio por vez; se a escolha mudar no meio, manda a última no fim."""
        if self._ocupado:
            return
        self._ocupado, self.pendente = True, False
        e = dict(self.c)
        if not e["ligado"]:
            e["efeito"] = "desligado"

        def worker():
            erro = None
            try:
                controle.aplicar(e)
                log.info("Controle: %s", e)
            except Exception as x:
                erro = x
                if controle.conectado():
                    log.exception("Falha no controle")
            self.p.app.ui_q.put(lambda: self._mandou(erro))
        threading.Thread(target=worker, daemon=True).start()

    def _mandou(self, erro):
        self._ocupado = False
        if not self.pai.winfo_exists():
            return
        if self.pendente:
            self._mandar()
        elif erro is None:
            self.p.app.status_var.set("Luz do controle aplicada")
        elif controle.conectado():
            self.p.app.status_var.set(f"FALHA no controle: {erro}")
        else:                                   # dormindo: manda sozinho quando ele acordar
            self.pendente = True
            self._mostrar(False, None)

    def _vigiar(self):
        if not self.pai.winfo_exists():
            return
        self.pai.after_cancel(self._espera)
        self._espera = self.pai.after(VIGIA, self._vigiar)
        if self._ocupado or not self.pai.winfo_ismapped():
            return
        agora = controle.conectado()
        if agora and self.pendente:
            self._mandar()
        elif agora != self.ligado:
            if not agora:
                return self._mostrar(False, None)
            self._ocupado = True

            def worker():
                lig, bat = controle.situacao()

                def pronto():
                    self._ocupado = False
                    if self.pai.winfo_exists():
                        self._mostrar(lig, bat)
                        if self.pendente:
                            self._mandar()
                self.p.app.ui_q.put(pronto)
            threading.Thread(target=worker, daemon=True).start()

    def _mostrar(self, ligado, bateria):
        self.ligado = ligado
        modelo = controle.nome()
        self.titulo.configure(text=modelo or "Controle")
        self.estado.configure(text=("Conectado" + (f", bateria em {bateria}%" if bateria is not None else "")) if ligado else
                              "Nenhum controle encontrado. Por enquanto funciona com o 8BitDo Ultimate 2." if not modelo else
                              "Aperte o botão Home do controle: a mudança entra quando ele ligar." if self.pendente else
                              "Controle desligado ou dormindo. Aperte o botão Home para ligar.")

    # ---------- desenho ----------
    def tamanho(self):
        for b in self.blocos.values():
            b.configure(height=104 if self.p.largo else 78)
        self._pintado.clear()
        self._pintar()

    def _pintar(self):
        from .panel import CAMPO, DESTAQUE
        for k, b in self.blocos.items():
            jeito = "-" if k == "arco-iris" else (self.c["cor"], self.c["cor2"])
            if self._pintado.get(k) != jeito:
                b.configure(image=_imagem_aneis({**self.c, "efeito": k}, 1.2 if self.p.largo else 1.0))
                self._pintado[k] = jeito
            b.configure(border_color=DESTAQUE if self.c["ligado"] and k == self.c["efeito"] else CAMPO)

    def arrumar(self):
        k = self.c["efeito"]
        self.sw_luz.select() if self.c["ligado"] else self.sw_luz.deselect()
        self._pintar()
        if k in DUAS:
            nomes = NOMES_CORES.get(k, ["Cor", "Fundo"])
            if self.qual.cget("values") != nomes:
                i = self.qual.cget("values").index(self.qual.get())
                self.qual.configure(values=nomes)
                self.qual.set(nomes[i])
        self.paleta.pode_apagar(k in DUAS)
        self.paleta.marcar(None if k == "arco-iris" else self.c["cor2" if self._segunda() else "cor"])
        self.dica.pack_forget()
        self.qual.pack_forget()
        self.dica.configure(text=DICAS.get(k, ""))
        (self.qual if k in DUAS else self.dica).pack(fill="x", padx=16, pady=(2, 6))
        self.s_brilho.master.pack_forget()
        self.s_vel.master.pack_forget()
        self.s_brilho.master.pack(fill="x", padx=16, pady=(2, 8))
        if k == "fogo":
            self.s_vel.master.pack(fill="x", padx=16, pady=(2, 8))
