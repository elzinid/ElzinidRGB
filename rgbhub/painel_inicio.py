"""Início: temperaturas e uso do PC."""
import logging
import os
import threading

import customtkinter as ctk
from PIL import Image, ImageDraw

from . import meu_pc, pc

log = logging.getLogger("rgbhub.pc")
VIGIA = 2000        # ms entre uma leitura e outra, só com a aba na tela
LIMITES = {"cpu": (75, 88), "gpu": (75, 85), "ssd": (68, 80), "ram": (80, 93)}      # atenção e demais
NOMES = {"cpu": "Processador", "gpu": "Placa de vídeo", "ssd": "SSD", "ram": "Memória"}


def estado(peca, v):
    """(palavra, cor) para o valor medido: branco está bem, vermelho pede atenção."""
    from .panel import DESTAQUE, TEXTO
    a, b = LIMITES[peca]
    if peca == "ram":
        return ("Quase cheia", DESTAQUE) if v >= b else ("Bastante uso", DESTAQUE) if v >= a else ("Tranquila", TEXTO)
    return ("Quente demais", DESTAQUE) if v >= b else ("Quente", DESTAQUE) if v >= a else ("Normal", TEXTO)


def _anel(parte, cor, lado):
    """Medidor em arco, aberto embaixo. parte de 0 a 1, ou None sem medida."""
    from .panel import BORDA
    S = lado * 4
    img, e = Image.new("RGBA", (S, S), (0, 0, 0, 0)), S // 12
    d = ImageDraw.Draw(img)
    d.arc((e, e, S - e, S - e), 135, 405, fill=BORDA, width=e)
    if parte:
        d.arc((e, e, S - e, S - e), 135, 135 + 270 * min(1, max(0.02, parte)), fill=cor, width=e)
    return ctk.CTkImage(img.resize((lado * 2, lado * 2), Image.LANCZOS), size=(lado, lado))


class AbaInicio:
    """`p` é o Painel, de onde vêm as peças e a configuração."""

    def __init__(self, p, pai):
        from .panel import CAMPO, CARTAO, FRACO, TEXTO
        self.p, self.pai = p, pai
        self._ocupado, self._monitor, self._maior, self._desenho, self._dados = False, None, {}, {}, None
        self.fora = ctk.CTkFrame(pai, fg_color="transparent")
        self.fora.pack(fill="x", padx=4)
        self.figura = None
        if os.path.exists(meu_pc.arquivo()):
            self.c_pc = ctk.CTkFrame(self.fora, fg_color=CARTAO, corner_radius=14)
            self.figura = meu_pc.MeuPC(p, self.c_pc, CARTAO)
        self.lado = ctk.CTkFrame(self.fora, fg_color="transparent")
        self.grade = ctk.CTkFrame(self.lado, fg_color="transparent")
        self.grade.pack(fill="x")
        self.pecas = {}
        for k, nome in NOMES.items():
            c = ctk.CTkFrame(self.grade, fg_color=CARTAO, corner_radius=14)
            c.grid_columnconfigure(1, weight=1)
            anel = ctk.CTkLabel(c, text="-", font=p.f(26, True), text_color=TEXTO, compound="center")
            anel.grid(row=0, column=0, rowspan=4, padx=(12, 10), pady=12)
            t = ctk.CTkLabel(c, text=nome, font=p.f(14, True), text_color=TEXTO, anchor="w", height=20)
            modelo = ctk.CTkLabel(c, text="", font=p.f(12), text_color=FRACO, anchor="w", height=16)
            situacao = ctk.CTkLabel(c, text="", font=p.f(12, True), text_color=FRACO, anchor="w", height=18)
            linhas = ctk.CTkLabel(c, text="\n", font=p.f(12), text_color=FRACO, anchor="w", justify="left", height=34)
            for i, x in enumerate((t, modelo, situacao, linhas)):
                x.grid(row=i, column=1, sticky="ew", padx=(0, 10), pady=(14 if not i else 0, 12 if i == 3 else 0))
            self.pecas[k] = {"cartao": c, "modelo": modelo, "anel": anel, "situacao": situacao, "linhas": linhas}

        c = ctk.CTkFrame(self.lado, fg_color=CARTAO, corner_radius=14)
        c.pack(fill="x", padx=6)
        ctk.CTkLabel(c, text="Computador", font=p.f(14, True), text_color=TEXTO, anchor="w").pack(fill="x", padx=16, pady=(10, 2))
        self.geral = ctk.CTkFrame(c, fg_color="transparent")
        self.geral.pack(fill="x", padx=10, pady=(0, 12))
        self.gerais, self._caixas = {}, []
        for nome in ("Ligado há", "Internet agora", "Espaço livre", "Pico desde que abriu"):
            l = ctk.CTkFrame(self.geral, fg_color=CAMPO, corner_radius=10)
            ctk.CTkLabel(l, text=nome, font=p.f(12), text_color=FRACO, height=18).pack(pady=(10, 0))
            self.gerais[nome] = ctk.CTkLabel(l, text="-", font=p.f(14, True), text_color=TEXTO, height=22)
            self.gerais[nome].pack(pady=(0, 10))
            self._caixas.append(l)
        self.tamanho()
        self._espera = pai.after(VIGIA, self._vigiar)
        pai.bind("<Map>", lambda e: self._vigiar())     # olha na hora em que a aba aparece

    # ---------- leitura ----------
    def _vigiar(self):
        if not self.pai.winfo_exists():
            return
        self.pai.after_cancel(self._espera)
        self._espera = self.pai.after(VIGIA, self._vigiar)
        if self._ocupado or not self.pai.winfo_ismapped() or self.p.state() == "iconic":
            return
        self._ocupado = True

        def worker():
            dados = None
            try:
                if self._monitor is None:
                    self._monitor = pc.Monitor()
                dados = self._monitor.ler()
            except Exception:
                log.exception("Leitura do PC")
            self.p.app.ui_q.put(lambda: self._leu(dados))
        threading.Thread(target=worker, daemon=True).start()

    def _leu(self, dados):
        self._ocupado = False
        if dados and self.pai.winfo_exists():
            self._dados = dados
            self._mostrar()

    # ---------- desenho ----------
    @staticmethod
    def _por(peca, **kw):
        """Só mexe no que mudou: redesenhar à toa faz a janela piscar."""
        kw = {k: v for k, v in kw.items() if peca.cget(k) != v}
        if kw:
            peca.configure(**kw)

    def _medidor(self, k, valor, sufixo, linhas, modelo="", uso=None):
        """Sem temperatura, o medidor mostra o uso, se houver."""
        from .panel import FRACO, TEXTO
        q = self.pecas[k]
        if valor is None and uso is not None:
            valor, sufixo, palavra, cor, linhas = uso, "%", "Em uso", TEXTO, ["Temperatura sem leitura"]
        else:
            palavra, cor = ("Sem leitura", FRACO) if valor is None else estado(k, valor)
        lado = 112 if self.p.largo else 76
        jeito = valor, sufixo, cor, lado
        if self._desenho.get(k) != jeito:
            self._desenho[k] = jeito
            q["anel"].configure(font=self.p.f(26 if self.p.largo else 19, True), image=_anel(None if valor is None else valor / 100, cor, lado),
                                text="-" if valor is None else f"{valor}{sufixo}")
        self._por(q["situacao"], text=palavra, text_color=cor)
        self._por(q["linhas"], text="\n".join((linhas + ["", ""])[:2]))
        self._por(q["modelo"], text=modelo)

    def _mostrar(self):
        d = self._dados
        if not d:
            return
        c, g, s, m = d["cpu"], d["gpu"], d["ssd"], d["ram"]
        self._medidor("cpu", c["temp"], "°", [f"Uso {c['uso']}%"], c["nome"], uso=c["uso"])
        if g:
            linhas = [f"Uso {g['uso']}%" if g["uso"] is not None else ""]
            if g["mem"]:
                linhas.append(f"Memória {g['mem'][0]:.1f} de {g['mem'][1]:.0f} GB".replace(".", ","))
            self._medidor("gpu", g["temp"], "°", linhas, g["nome"])
        else:
            self._medidor("gpu", None, "", ["Só placas NVIDIA"])
        self._medidor("ssd", s["temp"], "°", [f"{s['uso']}% ocupado"], s["nome"])
        self._medidor("ram", m["uso"], "%", [f"{m['usada']:.1f} GB em uso".replace(".", ",")], f"{m['total']:.0f} GB")
        for k, x in (("CPU", c), ("GPU", g), ("SSD", s)):
            if x and x["temp"] is not None:
                self._maior[k] = max(x["temp"], self._maior.get(k, 0))
        r = d["rede"]
        self._por(self.gerais["Ligado há"], text=pc.duracao(d["ligado"]))
        self._por(self.gerais["Internet agora"], text="-" if r is None else
                  f"↓ {r[0]:.1f}   ↑ {r[1]:.1f} Mbps".replace(".", ","))
        self._por(self.gerais["Espaço livre"], text=f"{s['livre']:.0f} GB no {s['nome'].lower().replace('c:', 'C:')}")
        self._por(self.gerais["Pico desde que abriu"], text="   ".join(f"{k} {v}°" for k in ("CPU", "GPU", "SSD") if (v := self._maior.get(k))) or "-")

    def tamanho(self):
        largo = self.p.largo
        if self.figura:
            self.figura.tamanho(424 if largo else 250)
            self.c_pc.grid(row=0, column=0, padx=6, pady=(0, 0 if largo else 12), sticky="nsew")
        ao_lado = bool(largo and self.figura)
        self.lado.grid(row=0 if ao_lado else 1, column=1 if ao_lado else 0, sticky="new")
        for i in (0, 1):
            self.fora.grid_columnconfigure(i, weight=int(i == ao_lado))
        for i in (0, 1):
            self.grade.grid_columnconfigure(i, weight=1, uniform="peca")
            self.geral.grid_columnconfigure(i, weight=1, uniform="geral")
        for i, q in enumerate(self.pecas.values()):
            q["cartao"].grid(row=i // 2, column=i % 2, padx=6, pady=(0, 12), sticky="nsew")
        for i, l in enumerate(self._caixas):
            l.grid(row=i // 2, column=i % 2, padx=4, pady=4, sticky="ew")
        self._desenho.clear()
        self._mostrar()

    def arrumar(self):
        """O painel chama nas mudanças de configuração; aqui nada depende dela."""
