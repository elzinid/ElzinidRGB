"""Janela para acertar cada conector: ordem das cores e LEDs por ventoinha."""
import customtkinter as ctk

from .panel import BORDA, CAMPO, CARTAO, DESTAQUE, FRACO, FUNDO, TEXTO, TIPOS

CORES = (("Vermelho", "#E5322D"), ("Verde", "#23A847"), ("Azul", "#2F6BFF"))


class Acertar(ctk.CTkToplevel):
    def __init__(self, painel):
        super().__init__(painel, fg_color=FUNDO)
        self.p, self.app, self.L = painel, painel.app, painel.cfg["leds"]
        self.title("Acertar ventoinhas e fitas")
        self.geometry("480x620")
        self.resizable(False, False)
        self.transient(painel)
        self.after(250, painel._icone.__func__, self)
        self.protocol("WM_DELETE_WINDOW", self.fechar)
        self.alvo, self.vistas = None, []
        self.topo = ctk.CTkFrame(self, fg_color=CARTAO, corner_radius=14)
        self.topo.pack(fill="x", padx=16, pady=(16, 10))
        self.msg = ctk.CTkLabel(self.topo, text="", font=painel.f(14, True), text_color=TEXTO, wraplength=410, justify="left")
        self.msg.pack(anchor="w", padx=16, pady=(12, 8))
        self.linha = ctk.CTkFrame(self.topo, fg_color="transparent")
        self.botoes = [ctk.CTkButton(self.linha, text=n, width=96, height=34, corner_radius=10, fg_color=c, hover_color=c,
                                     text_color="#FFFFFF", font=painel.f(13, True), command=lambda i=i: self.viu(i))
                       for i, (n, c) in enumerate(CORES)]
        self.botoes.append(painel.botao(self.linha, "Nada", lambda: self.viu(None), width=70, height=34))
        for b in self.botoes:
            b.pack(side="left", padx=(0, 8))
        lista = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=BORDA,
                                       scrollbar_button_hover_color=FRACO)
        lista.pack(fill="both", expand=True, pady=(0, 10))
        n = 0
        for dev, zonas in self.L["zonas"].items():
            tipo = self.L["tipos"].get(dev, "")
            for zona, ajustavel in zonas:
                n += 1
                self.cartao(lista, dev, zona, tipo in ("MOTHERBOARD", "COOLER", "CASE") and ajustavel,
                            "Placa-mãe" if tipo == "MOTHERBOARD" else TIPOS.get(tipo, "Aparelho"))
        self.dizer("Clique em Acertar cores no conector com a cor errada. Só ele vai acender." if n else
                   "Nenhum aparelho encontrado ainda. Escolha uma cor no painel e abra esta janela de novo.")

    def dizer(self, texto, perguntar=False):
        self.msg.configure(text=texto)
        self.linha.pack(anchor="w", padx=16, pady=(0, 14)) if perguntar else self.linha.pack_forget()

    def ajuste(self, dev, zona):
        return self.L["conectores"].setdefault(f"{dev}|{zona}", {})

    def cartao(self, pai, dev, zona, tem_volta, tipo):
        c = self.p.cartao(pai, zona, f"{tipo}: {dev}")
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(2, 12))
        self.p.botao(l, "Acertar cores", lambda: self.comecar(dev, zona), width=120).pack(side="left")
        if not tem_volta:
            return
        num = ctk.CTkLabel(l, text="", width=66, font=self.p.f(), text_color=TEXTO)

        def mudar(d):
            a = self.ajuste(dev, zona)
            a["leds"] = max(1, min(100, a.get("leds", self.L["leds_por_ventoinha"]) + d))
            num.configure(text=f'{a["leds"]} LEDs')
            self.app.save()
            self.alvo = None
            self.dizer("Ajuste até ver um LED vermelho no fim da volta verde, em cada ventoinha deste conector. "
                       "Só verde? Diminua.")
            self.app.testar_conector(dev, zona, "medir")
        self.p.botao(l, "+", lambda: mudar(1), width=34).pack(side="right")
        num.pack(side="right", padx=4)
        self.p.botao(l, "−", lambda: mudar(-1), width=34).pack(side="right")
        atual = self.L["conectores"].get(f"{dev}|{zona}", {}).get("leds", self.L["leds_por_ventoinha"])
        num.configure(text=f"{atual} LEDs")

    def comecar(self, dev, zona):
        self.alvo, self.vistas = (dev, zona), []
        self.perguntar()

    def perguntar(self):
        self.dizer(f"{self.alvo[1]}: que cor acendeu agora?" + (" (1 de 2)" if not self.vistas else " (2 de 2)"), True)
        self.app.testar_conector(*self.alvo, len(self.vistas))

    def viu(self, i):
        if self.alvo is None:
            return
        zona = self.alvo[1]
        if i is None:
            self.alvo = None
            self.dizer(f"Então não há luz ligada em {zona}. Tente outro conector da lista.")
            return
        if i in self.vistas:
            self.vistas = []
            self.perguntar()
            self.msg.configure(text="As duas respostas foram iguais. Vamos de novo: que cor acendeu agora? (1 de 2)")
            return
        self.vistas.append(i)
        if len(self.vistas) < 2:
            self.perguntar()
            return
        a, b = self.vistas
        ordem = [a, b, 3 - a - b]
        self.ajuste(*self.alvo)["ordem"] = ordem
        self.alvo = None
        self.app.save()
        self.app.apply_leds()
        self.dizer(f"Pronto! {zona} " + ("já estava com as cores certas." if ordem == [0, 1, 2] else "agora mostra as cores certas."))

    def fechar(self):
        self.destroy()
        self.app.apply_leds()
