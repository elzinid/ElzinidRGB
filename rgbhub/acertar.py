"""Janela para acertar cada conector: ordem das cores e LEDs por ventoinha."""
import customtkinter as ctk

from .modelos import CORES_TESTE, MAX_VENTOINHAS, MODELOS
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
        self.sequencia(c, dev, zona)

    def sequencia(self, c, dev, zona):
        """Ventoinhas ligadas uma na outra: modelo, quantidade e teste da ordem."""
        a = self.ajuste(dev, zona)
        nomes = {"Outro modelo": (None, False)}
        for k, m in MODELOS.items():
            nomes[f"{m[0]} em sequência"], nomes[f"{m[0]} em paralelo"] = (k, False), (k, True)
        rev = {v: k for k, v in nomes.items()}
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(0, 10))
        menu = ctk.CTkOptionMenu(l, values=list(nomes), width=220, height=28, corner_radius=10, font=self.p.f(12),
                                 fg_color=CAMPO, button_color=CAMPO, button_hover_color=BORDA, text_color=TEXTO)
        menu.set(rev.get((a.get("modelo"), bool(a.get("paralelo"))), "Outro modelo"))
        menu.pack(side="left")
        num = ctk.CTkLabel(l, text="", width=30, font=self.p.f(), text_color=TEXTO)
        baixo = ctk.CTkFrame(c, fg_color="transparent")

        def testar():
            self.app.save()
            self.alvo = None
            n = a.get("ventoinhas", 1)
            if a.get("paralelo"):
                self.dizer("Em paralelo, todas devem ficar vermelhas. Se só a primeira ficar, elas estão em sequência.")
                self.app.testar_conector(dev, zona, "sequencia")
                return
            cores = ", ".join(f"{i + 1} {CORES_TESTE[i % len(CORES_TESTE)][0]}" for i in range(n))
            self.dizer(f"Cada ventoinha deve ter uma cor, na ordem dos cabos: {cores}. "
                       "Todas vermelhas? Então estão em paralelo.")
            self.app.testar_conector(dev, zona, "sequencia")

        def mudar(d):
            a["ventoinhas"] = max(1, min(MAX_VENTOINHAS, a.get("ventoinhas", 1) + d))
            num.configure(text=str(a["ventoinhas"]))
            testar()

        def passar(v):
            a["passar"] = v
            self.app.save()
            self.app.apply_leds()
        mais = self.p.botao(l, "+", lambda: mudar(1), width=34)
        menos = self.p.botao(l, "−", lambda: mudar(-1), width=34)
        chave = self.p.chave(baixo, "Passar de uma para outra", a.get("passar", True), passar)
        self.p.botao(baixo, "Testar ordem", testar, width=110).pack(side="right")

        def mostrar():
            for w in (mais, num, menos, baixo):
                w.pack_forget()
            if a.get("modelo") in MODELOS:
                num.configure(text=str(a.get("ventoinhas", 1)))
                mais.pack(side="right")
                num.pack(side="right", padx=2)
                menos.pack(side="right")
                baixo.pack(fill="x", padx=16, pady=(0, 12))
                chave.pack_forget() if a.get("paralelo") else chave.pack(side="left")

        def escolher(v):
            if nomes[v][0]:
                a["modelo"], a["paralelo"] = nomes[v]
                a.setdefault("ventoinhas", 1)
                testar()
            else:
                for k in ("modelo", "ventoinhas", "passar", "paralelo", "luz"):
                    a.pop(k, None)
                self.app.save()
                self.app.apply_leds()
            mostrar()
        menu.configure(command=escolher)
        mostrar()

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
        self.app.save()
        self.p.sincronizar()
        self.app.apply_leds()
