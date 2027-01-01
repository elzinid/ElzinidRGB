"""Janela do ElzinidRGB (modo escuro). Só existe enquanto está aberta."""
import os
import sys
from tkinter import Menu, Misc, filedialog

import customtkinter as ctk
from customtkinter.windows.widgets.scaling import CTkScalingBaseClass
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from . import atualizar, autostart, controle, dualsense, efeitos_teclado, modelos
from .config import ROOT
from .base_efeitos import hsv
from .effects import BARRA, CATEGORIAS, EFEITOS_PC, INTROS
from .mais_efeitos import BARRA_PASSANDO, DUAS, MINIATURA
from .painel_controle import AbaControle
from .painel_dualsense import AbaDualSense
from .painel_inicio import AbaInicio
from .painel_mouse import AbaMouse
from .painel_webcam import AbaWebcam
from .painel_teclado import AbaTeclado
from .rolagem import Rolagem
from .painel_teclas import NOME as TECLADO_MAGNETICO, AbaTeclas
from .icones import icone
from .paleta import JanelaCor, Paleta
from .leds import NOMES_EFEITOS, NOMES_FITA, NOMES_SEPARADOS, SEPARADO_PADRAO, TELA
from .versao import VERSAO
from .video import EXT_VIDEO

NOME_APP = "ElzinidRGB"
# vermelho, preto e branco; os cinzas são só o preto mais claro, para separar as camadas
FUNDO, CARTAO, CAMPO, BORDA = "#080808", "#141414", "#212121", "#343434"
TEXTO, FRACO, DESTAQUE, DESTAQUE2 = "#FFFFFF", "#A8A8A8", "#E10A0A", "#B00808"
LATERAL, SOBRE = "#000000", "#FFFFFF"           # SOBRE = texto em cima do vermelho
LARGO, ALTO = (1184, 626), (500, 905)           # espaço que cada layout precisa, na escala 1
ESCALAS = (0.7, 2.6)
DICAS = {"Início": "Temperaturas e uso do computador",
         "Ventoinhas": "Efeito, cor e brilho das ventoinhas e de quem acompanha elas",
         "Periféricos": "Teclado, mouse, controles e webcam",
         "Fitas": "Fitas, barra do monitor e outras luzes",
         "Telinha": "Imagem, GIF ou vídeo no water cooler",
         "Ajustes": "Inicialização, conectores e suporte"}
ABAS = ["Início", "Ventoinhas", "Periféricos", "Fitas", "Telinha", "Ajustes"]
TIPOS = {"KEYBOARD": "Teclado", "KEYPAD": "Teclado", "MOUSE": "Mouse", "MOUSEMAT": "Mousepad", "HEADSET": "Headset",
         "DRAM": "Memória RAM", "GPU": "Placa de vídeo", "COOLER": "Cooler", "LEDSTRIP": "Fita de LED",
         "CASE": "Gabinete", "LIGHT": "Luminária", "SPEAKER": "Caixa de som", "MICROPHONE": "Microfone",
         "GAMEPAD": "Controle", "HEADSET_STAND": "Suporte de headset"}


def recurso(nome):
    return os.path.join(getattr(sys, "_MEIPASS", ROOT), nome)


def _rgb(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)]) / 255.0


def usa_cor(efeito):
    return EFEITOS_PC[efeito][2] if efeito in EFEITOS_PC else efeito != "arco-iris"


def previa(efeito, cor, cor2, w=80, h=12, fundo="#000000", largura=30):
    """Faixa de cor feita com a própria função do efeito."""
    x, c = np.linspace(0, 1, w), _rgb(cor)
    if efeito in EFEITOS_PC:
        func, mem = EFEITOS_PC[efeito][1], {"grupo": BARRA, "cor2": _rgb(cor2), "fundo": _rgb(fundo), "largura": largura / 100}
        if efeito in ("pc-estrelas", "pc-chuva"):
            x = np.linspace(0, 1, 22)
            for t in np.arange(0, 3, 0.1):
                q = func(t, x, c, mem)
            q = np.repeat(q, 6, axis=0)[:w]
        elif efeito in ("pc-ciclo", "pc-batimento"):        # mudam no tempo, não no espaço
            q = np.array([func(t, np.array([0.5]), c, mem)[0] for t in np.linspace(0, 12 if "ciclo" in efeito else 1.2, w)])
        else:
            q = func(2.2 if efeito == "pc-risco" else MINIATURA.get(efeito, 1.1), x, c, mem)
    elif efeito == "respirar":
        q = c * (0.1 + 0.9 * np.sin(x * np.pi) ** 2)[:, None]
    elif efeito == "piscar":
        q = c * ((x * 5).astype(int) % 2 == 0)[:, None]
    elif efeito == "arco-iris":
        q = hsv(x)
    else:
        q = np.broadcast_to(c, (w, 3))
    img = Image.fromarray((np.clip(np.tile(q[None], (h, 1, 1)), 0, 1) * 255).astype(np.uint8)).resize((w * 2, h * 2))
    masc = Image.new("L", img.size, 0)
    ImageDraw.Draw(masc).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), h, fill=255)
    img.putalpha(masc)
    return ctk.CTkImage(img, size=(w, h))


class Painel(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app.root, fg_color=FUNDO)
        self.app, self.cfg = app, app.cfg
        self.title(NOME_APP)
        self._alvo = None                   # grupo de ventoinhas sendo editado; None = todas
        self._pares, self._atrasadas = [], set()
        self._abrir_no_tamanho()
        self.after(250, self._icone)        # o CTk troca o ícone logo depois de abrir
        self._nomes = None
        self.teclados = []                  # abas de teclado montadas
        self._esqueleto()
        self.paginas = {a: ctk.CTkFrame(self.corpo, fg_color="transparent") for a in ABAS}
        self._pag_ventoinhas(self.paginas["Ventoinhas"])
        self._pag_perifericos(self.paginas["Periféricos"])
        self._pag_telinha(self.paginas["Telinha"])
        self._pag_ajustes(self.paginas["Ajustes"])
        self.inicio = AbaInicio(self, self.paginas["Início"])
        self.trocar_aba(ABAS[0])
        self.dispositivos(app.leds.device_names or list(self.cfg["leds"]["dispositivos"]))
        self._montar()
        self.sincronizar()

    # ---------- peças ----------
    @staticmethod
    def f(tam=13, forte=False):
        return ctk.CTkFont("Segoe UI", tam, "bold" if forte else "normal")

    def _icone(self):
        self._icone_em(self)

    @staticmethod
    def _icone_em(janela):
        try:
            janela.iconbitmap(recurso("elzinidrgb.ico"))
        except Exception:
            pass

    def cartao(self, pai, titulo, dica=None):
        c = ctk.CTkFrame(pai, fg_color=CARTAO, corner_radius=14)
        c.pack(fill="x", padx=10, pady=(0, 12))
        ctk.CTkLabel(c, text=titulo, font=self.f(14, True), text_color=TEXTO, anchor="w").pack(
            fill="x", padx=16, pady=(10, 0 if dica else 4))
        if dica:
            ctk.CTkLabel(c, text=dica, font=self.f(12), text_color=FRACO, anchor="w", justify="left",
                         wraplength=430).pack(fill="x", padx=16, pady=(0, 4))
        return c

    def deslizante(self, pai, texto, de, ate, valor, ao_soltar, sufixo="%"):
        """Mostra o valor enquanto arrasta e só aplica ao soltar."""
        l = ctk.CTkFrame(pai, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(2, 8))
        ctk.CTkLabel(l, text=texto, width=86, anchor="w", font=self.f(), text_color=TEXTO).pack(side="left")
        num = ctk.CTkLabel(l, text=f"{valor}{sufixo}", width=46, anchor="e", font=self.f(), text_color=FRACO)
        num.pack(side="right")
        s = ctk.CTkSlider(l, from_=de, to=ate, progress_color=DESTAQUE, button_color=TEXTO, fg_color=CAMPO,
                          button_hover_color="#FFFFFF", height=16,
                          command=lambda v: num.configure(text=f"{int(v)}{sufixo}"))
        def mostrar(v):
            s.set(v)
            num.configure(text=f"{v}{sufixo}")
        s.mostrar = mostrar
        s.set(valor)
        s.pack(side="left", fill="x", expand=True, padx=8)
        s.bind("<ButtonRelease-1>", lambda e: ao_soltar(int(s.get())))
        return s

    def chave(self, pai, texto, ligado, comando):
        s = ctk.CTkSwitch(pai, text=texto, width=10, font=self.f(), text_color=TEXTO, progress_color=DESTAQUE,
                          fg_color=CAMPO, button_color=TEXTO, button_hover_color="#FFFFFF")
        s.select() if ligado else s.deselect()
        s.configure(command=lambda: comando(bool(s.get())))
        return s

    def menu(self, pai, valores, atual, comando, largura=150):
        m = ctk.CTkOptionMenu(pai, values=valores, command=comando, width=largura, font=self.f(), fg_color=CAMPO,
                              button_color=CAMPO, button_hover_color=BORDA, text_color=TEXTO,
                              dropdown_fg_color=CAMPO, dropdown_hover_color=BORDA, dropdown_text_color=TEXTO,
                              dropdown_font=self.f())
        m.set(atual)
        return m

    def botao(self, pai, texto, comando, principal=False, **kw):
        return ctk.CTkButton(pai, text=texto, command=comando, font=self.f(13, principal), corner_radius=10,
                             fg_color=DESTAQUE if principal else CAMPO, text_color=SOBRE if principal else TEXTO,
                             hover_color=DESTAQUE2 if principal else BORDA, **kw)

    def _esqueleto(self):
        """Menu lateral (janela larga) ou abas em cima (estreita); o resto é igual nos dois."""
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        lat = self.lateral = ctk.CTkFrame(self, fg_color=LATERAL, corner_radius=0, width=204)
        lat.pack_propagate(False)
        marca = ctk.CTkFrame(lat, fg_color="transparent")
        marca.pack(fill="x", padx=16, pady=(20, 22))
        ctk.CTkLabel(marca, text="", image=ctk.CTkImage(self.app.icone, size=(32, 32))).pack(side="left")
        ctk.CTkLabel(marca, text=NOME_APP, font=self.f(19, True), text_color=TEXTO).pack(side="left", padx=10)
        self.itens = {}
        for a in ABAS:
            b = ctk.CTkButton(lat, text="  " + a, anchor="w", height=42, corner_radius=12, font=self.f(14, True),
                              fg_color="transparent", hover_color=CAMPO, command=lambda a=a: self.trocar_aba(a))
            b.icones = icone(a, FRACO), icone(a, SOBRE)
            b.pack(fill="x", padx=12, pady=3)
            self.itens[a] = b
        ctk.CTkLabel(lat, text=f"Versão {VERSAO}", font=self.f(12), text_color=FRACO).pack(side="bottom", pady=14)

        corpo = self.corpo = ctk.CTkFrame(self, fg_color="transparent")
        corpo.grid(row=0, column=1, sticky="nsew")
        topo = ctk.CTkFrame(corpo, fg_color="transparent")
        topo.pack(fill="x", padx=16, pady=(14, 8))
        self.sw_luzes = self.chave(topo, "Luzes", self.cfg["leds"]["ligado"], lambda v: self.app.toggle_leds())
        self.sw_luzes.pack(side="right")
        self.marca_topo = ctk.CTkFrame(topo, fg_color="transparent")
        ctk.CTkLabel(self.marca_topo, text="", image=ctk.CTkImage(self.app.icone, size=(34, 34))).pack(side="left")
        ctk.CTkLabel(self.marca_topo, text=NOME_APP, font=self.f(22, True), text_color=TEXTO).pack(side="left", padx=10)
        self.titulo = ctk.CTkFrame(topo, fg_color="transparent")
        self.t_nome = ctk.CTkLabel(self.titulo, text="", font=self.f(24, True), text_color=TEXTO, anchor="w", height=30)
        self.t_nome.pack(anchor="w")
        self.t_dica = ctk.CTkLabel(self.titulo, text="", font=self.f(13), text_color=FRACO, anchor="w", height=18)
        self.t_dica.pack(anchor="w")
        self.lugar_abas = ctk.CTkFrame(corpo, fg_color="transparent", height=1)
        self.lugar_abas.pack(fill="x")
        self.abas = ctk.CTkSegmentedButton(self.lugar_abas, values=ABAS, command=self.trocar_aba, font=self.f(), height=34,
                                           fg_color=CARTAO, unselected_color=CARTAO, unselected_hover_color=CAMPO,
                                           selected_color=DESTAQUE, selected_hover_color=DESTAQUE2,
                                           text_color=TEXTO, corner_radius=10)
        rodape = ctk.CTkFrame(corpo, fg_color="transparent")
        rodape.pack(side="bottom", fill="x")
        ctk.CTkLabel(rodape, textvariable=self.app.status_var, text_color=FRACO, anchor="w", font=self.f(12)).pack(
            side="bottom", fill="x", padx=18, pady=(0, 10))
        self.b_atualizar = self.botao(rodape, "", self._atualizar, principal=True, height=34)

    def trocar_aba(self, nome):
        self.abas.set(nome)
        for a, b in self.abas._buttons_dict.items():        # texto de cima do vermelho na aba aberta
            b.configure(text_color=SOBRE if a == nome else TEXTO)
        for a, b in self.itens.items():
            b.configure(fg_color=DESTAQUE if a == nome else "transparent", text_color=SOBRE if a == nome else TEXTO,
                        hover_color=DESTAQUE2 if a == nome else CAMPO, image=b.icones[a == nome])
        self.t_nome.configure(text=nome)
        self.t_dica.configure(text=DICAS[nome])
        for p in self.paginas.values():
            p.pack_forget()
        if str(self.paginas[nome]) in self._atrasadas:
            self._escalar(self.paginas[nome])
        self.paginas[nome].pack(fill="both", expand=True)

    # ---------- tamanho ----------
    def colunas(self, pai):
        """Duas partes: lado a lado na janela larga, uma embaixo da outra na estreita."""
        g = ctk.CTkFrame(pai, fg_color="transparent", height=1)
        g.pack(fill="x", anchor="n")
        par = g, ctk.CTkFrame(g, fg_color="transparent", height=1), ctk.CTkFrame(g, fg_color="transparent", height=1)
        self._pares.append(par)
        self._por_colunas(*par)
        return par[1:]

    def _por_colunas(self, g, e, d):
        g.grid_columnconfigure(0, weight=1, uniform="metade" if self.largo else "")
        g.grid_columnconfigure(1, weight=1 if self.largo else 0, uniform="metade" if self.largo else "")
        e.grid(row=0, column=0, sticky="new")
        d.grid(row=0 if self.largo else 1, column=1 if self.largo else 0, sticky="new")

    def _medida(self, w, h):
        """(largo?, escala) que deixa tudo o maior possível sem cortar, para uma janela de w x h."""
        extra = (54 if len(self._grupos()) > 1 else 0) + (42 if self.app.atualizacao else 0)
        minhas = 29 if self.cfg.get("minhas_cores") else 0
        largo = min(w / LARGO[0], h / (LARGO[1] + extra))
        alto = min(w / ALTO[0], h / (ALTO[1] + extra + minhas))
        e = max(largo, alto)
        return largo >= alto, max(ESCALAS[0], min(ESCALAS[1], int(e * 40) / 40))

    def _abrir_no_tamanho(self):
        """Um tamanho só, o maior que fica bem na tela: esticar à mão fazia tudo tremer."""
        z = self._get_window_scaling()
        w, h = self.winfo_screenwidth() / z * 0.85, self.winfo_screenheight() / z * 0.85
        self.largo, self.escala = self._medida(w, h)
        base = LARGO if self.largo else ALTO
        self.tam = int(min(w, base[0] * self.escala)), int(min(h, (base[1] + 20) * self.escala))
        x, y = (self.winfo_screenwidth() - self.tam[0] * z) / 2, (self.winfo_screenheight() - self.tam[1] * z) / 2 - 40
        self.geometry(f"{self.tam[0]}x{self.tam[1]}+{int(x)}+{max(0, int(y))}")
        self.resizable(False, False)
        self.largo, self.escala = self._medida(*self.tam)
        ctk.set_widget_scaling(self.escala)

    def _set_scaling(self, widget, janela):
        """O CTk devolveria a janela ao tamanho antigo a cada mudança de escala; aqui quem manda é a pessoa."""
        if janela == self._get_window_scaling():
            CTkScalingBaseClass._set_scaling(self, widget, janela)
        else:
            super()._set_scaling(widget, janela)

    def _arranjar(self):
        """Layout e escala que cabem na janela: mudam se aparecer a faixa de grupos ou o botão de atualizar."""
        largo, escala = self._medida(*self.tam)
        if largo != self.largo:
            self.largo = largo
            self._montar()
        if escala != self.escala:
            self.escala = escala
            self._escalar()
            if hasattr(self, "inicio"):
                self.inicio.tamanho()                   # a foto do PC não cresce sozinha com o resto

    def _escalar(self, pagina=None):
        """Muda o tamanho de tudo. As abas escondidas esperam a vez de aparecer: recalcular todas levaria
        segundos. pagina: só esta, que ficou para depois."""
        aberta = self.paginas[self.abas.get()]
        if pagina is None:
            ctk.ScalingTracker.widget_scaling = self.escala
            self._atrasadas = {str(p) for p in self.paginas.values() if p is not aberta}
            fora = tuple(p + "." for p in self._atrasadas)
            for janela in list(ctk.ScalingTracker.window_widgets_dict):
                if janela is not self and janela.winfo_exists():
                    ctk.ScalingTracker.update_scaling_callbacks_for_window(janela)
        self._atrasadas.discard(str(pagina))
        z = ctk.ScalingTracker.get_window_dpi_scaling(self)
        original = Misc.update_idletasks
        Misc.update_idletasks = lambda w: None      # o CTk redesenharia a janela inteira no meio do caminho
        try:
            for muda in list(ctk.ScalingTracker.window_widgets_dict.get(self, ())):
                nome = str(muda.__self__) + "."
                if nome.startswith(str(pagina) + ".") if pagina else not nome.startswith(fora):
                    muda(self.escala * z, self._get_window_scaling())
        finally:
            Misc.update_idletasks = original

    def _montar(self):
        """Põe cada peça no lugar do layout atual."""
        for w in (self.marca_topo, self.titulo, self.abas):
            w.pack_forget()
        if self.largo:
            self.lateral.grid(row=0, column=0, sticky="ns")
            self.titulo.pack(side="left", padx=2)
        else:
            self.lateral.grid_forget()
            self.marca_topo.pack(side="left")
            self.abas.pack(fill="x", padx=10, pady=(0, 12))
        self._pares = [p for p in self._pares if p[0].winfo_exists()]
        for p in self._pares:
            self._por_colunas(*p)
        self._cor_previa.clear()
        self.grade.configure(height=280 if self.largo else 224)
        for b in self.blocos.values():
            b.configure(height=64 if self.largo else 50)
        self._pintar_blocos()
        for t in [*self.teclados, self.controle, self.dualsense, self.inicio]:
            t.tamanho()
        self._mostrar_foto()

    # ---------- ventoinhas ----------
    def _pag_ventoinhas(self, p):
        L = self.cfg["leds"]
        p, dir_ = self.colunas(p)
        self.faixa = ctk.CTkFrame(p, fg_color=CARTAO, corner_radius=14)
        self.seg = ctk.CTkSegmentedButton(self.faixa, values=["Todas"], command=self._escolher_grupo, font=self.f(12),
                                          height=28, fg_color=CAMPO, unselected_color=CAMPO,
                                          unselected_hover_color=BORDA, selected_color=DESTAQUE,
                                          selected_hover_color=DESTAQUE2, text_color=TEXTO, corner_radius=10)
        self.seg.pack(side="left", padx=(16, 0), pady=8)
        self.sw_passar = self.chave(self.faixa, "Passar entre grupos", L["passar_grupos"],
                                    lambda v: self._led("passar_grupos", v))
        self.sw_passar.pack(side="right", padx=(0, 16))
        c = self.c_efeito = self.cartao(p, "Efeito")
        self.sw_vent = self.chave(c, "Luz das ventoinhas", L["ventoinhas_ligadas"], lambda v: self.app.toggle_ventoinhas())
        self.sw_vent.place(relx=1.0, x=-16, y=10, anchor="ne")
        self.cats = ctk.CTkSegmentedButton(c, values=list(CATEGORIAS), command=self._categoria, font=self.f(12), height=28,
                                           fg_color=CAMPO, unselected_color=CAMPO, unselected_hover_color=BORDA,
                                           selected_color=DESTAQUE, selected_hover_color=DESTAQUE2,
                                           text_color=TEXTO, corner_radius=10)
        self.cats.pack(fill="x", padx=16, pady=(0, 8))
        self.grade = ctk.CTkFrame(c, fg_color="transparent", width=440, height=224)
        self.grade.pack(fill="x", padx=12, pady=(0, 10))
        self.grade.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="bloco")
        self.grade.grid_propagate(False)            # as categorias têm tamanhos diferentes; a tela não pula
        self.blocos, self._cor_previa, self.brilhos = {}, {}, {}
        self._categoria(next(c for c, l in CATEGORIAS.items() if L["efeito"] in l))
        c = self.cartao(dir_, "Cor")
        self.paleta = Paleta(c, self, self._cor, "Cor das ventoinhas")
        self.paleta.pack(fill="x", padx=12)
        self.dica_cor = ctk.CTkLabel(c, text="", font=self.f(12), text_color=FRACO, anchor="w")
        self.dica_cor.pack(fill="x", padx=16, pady=(2, 4))
        self.qual = ctk.CTkSegmentedButton(c, values=["1ª cor", "2ª cor"], command=lambda v: self.sincronizar(),
                                           font=self.f(12), height=24, fg_color=CAMPO, unselected_color=CAMPO,
                                           unselected_hover_color=BORDA, selected_color=DESTAQUE,
                                           selected_hover_color=DESTAQUE2, text_color=TEXTO, corner_radius=10)
        self.qual.set("1ª cor")             # só aparece nos efeitos de duas cores, no lugar da dica
        c = self.cartao(dir_, "Ajuste fino")
        self.deslizante(c, "Brilho", 5, 100, L["brilho"], self._brilho_geral)
        self.s_vel = self.deslizante(c, "Velocidade", 20, 300, L["velocidade"], lambda v: self._led("velocidade", v))
        self.s_larg = self.deslizante(c, "Largura", 10, 80, L["largura"], self._largura)     # só na Barra passando

    def _grupos(self):
        return modelos.grupos(self.cfg["leds"]["conectores"])

    def mostrar_grupos(self):
        """A faixa só aparece com dois grupos ou mais."""
        g = self._grupos()
        if self._alvo not in g or len(g) < 2:
            self._alvo = None
        self.seg.configure(values=["Todas", *(f"Grupo {i + 1}" for i in range(len(g)))])
        self.seg.set(f"Grupo {g.index(self._alvo) + 1}" if self._alvo else "Todas")
        if len(g) > 1:
            self.faixa.pack(fill="x", padx=10, pady=(0, 12), before=self.c_efeito)
        else:
            self.faixa.pack_forget()
        self._arranjar()

    def _escolher_grupo(self, v):
        self._alvo = None if v == "Todas" else self._grupos()[int(v.split()[1]) - 1]
        self._categoria(next(c for c, l in CATEGORIAS.items() if self._luz()["efeito"] in l))
        self.sincronizar()

    def _luz(self):
        """De onde ler efeito e cores: do grupo escolhido, se ele tiver luz própria, ou do geral."""
        L = self.cfg["leds"]
        return (L["conectores"].get(self._alvo, {}).get("luz") if self._alvo else None) or L

    def _editar(self):
        """Onde gravar efeito e cores. Em "Todas", os grupos voltam a seguir a luz geral."""
        L = self.cfg["leds"]
        if self._alvo:
            return L["conectores"][self._alvo].setdefault("luz", {k: L[k] for k in ("efeito", "cor", "cor2", "fundo")})
        for a in L["conectores"].values():
            a.pop("luz", None)
        return L

    def _aplicar(self):
        self.app.save()
        self.app.apply_leds()
        self.sincronizar()

    def _categoria(self, nome):
        self.cats.set(nome)
        for b in self.blocos.values():
            b.grid_forget()             # e não grid_remove: o CTk traria de volta ao mudar a escala
        for i, k in enumerate(CATEGORIAS[nome]):
            if k not in self.blocos:
                self.blocos[k] = ctk.CTkButton(
                    self.grade, text=NOMES_EFEITOS[k].replace("★ ", ""), compound="bottom", width=104, height=64 if self.largo else 50,
                    corner_radius=10, border_width=2, border_color=CAMPO, fg_color=CAMPO, hover_color=BORDA,
                    text_color=TEXTO, font=self.f(12), command=lambda k=k: self._efeito(k))
            self.blocos[k].grid(row=i // 4, column=i % 4, padx=3, pady=3, sticky="ew")
        self._pintar_blocos()

    def _pintar_blocos(self):
        L = self.cfg["leds"]
        ligado, largura, L = L["ligado"] and L["ventoinhas_ligadas"], L["largura"], self._luz()
        fundo = L.get("fundo", "#000000")
        for k in CATEGORIAS[self.cats.get()]:
            b, cor = self.blocos[k], (L["cor"], L["cor2"] if k in DUAS else "") if usa_cor(k) else "-"
            if k == BARRA_PASSANDO:
                cor += (fundo, largura)
            if self._cor_previa.get(k) != cor:
                b.configure(image=previa(k, L["cor"], L["cor2"], *((104, 18) if self.largo else (80, 12)), fundo, largura))
                self._cor_previa[k] = cor
            b.configure(border_color=DESTAQUE if ligado and k == L["efeito"] else CAMPO)

    def _led(self, chave, valor, **kw):
        self.cfg["leds"][chave] = valor
        self.app.save()
        self.app.apply_leds(**kw)

    def _brilho_geral(self, v):
        self._led("brilho", v)
        for mostrar in self.brilhos.values():       # quem não tem brilho próprio vai junto
            mostrar()

    def _largura(self, v):
        self._led("largura", v)
        self._pintar_blocos()

    def _efeito(self, k):
        self.cfg["leds"].update(ligado=True, ventoinhas_ligadas=True)
        self._editar()["efeito"] = k
        self._aplicar()

    def _chave_cor(self):
        """Qual das cores as bolinhas estão mudando."""
        if self._luz()["efeito"] == BARRA_PASSANDO and self.qual.get() == "Fundo":
            return "fundo"
        return "cor2" if self._luz()["efeito"] in DUAS and self.qual.get() == "2ª cor" else "cor"

    def _cor(self, cor):
        self.cfg["leds"].update(ligado=True, ventoinhas_ligadas=True)
        chave, L = self._chave_cor(), self._editar()
        if not usa_cor(L["efeito"]):
            L["efeito"] = "fixo"
            self._categoria("Clássicos")
        L[chave] = cor
        self._aplicar()

    # ---------- teclado e barra ----------
    def dispositivos(self, nomes):
        tipos = self.cfg["leds"]["tipos"]
        tipos.update(self.app.leds.device_tipos)
        self.cfg["leds"]["zonas"].update(self.app.leds.device_zonas)
        # a placa-mãe leva as ventoinhas, que têm a própria aba
        nomes = [n for n in nomes if tipos.get(n, "MOTHERBOARD" if "MSI" in n else "") != "MOTHERBOARD"]
        for n in [n for n in nomes if dualsense.NOME_OPENRGB in n]:      # tem aba própria, que fala direto com ele
            self.cfg["leds"]["dispositivos"][n] = False
            self.cfg["leds"]["separados"].pop(n, None)
            nomes.remove(n)
        if nomes == self._nomes:
            return
        self._nomes = list(nomes)
        self.brilhos = {}
        teclados = [n for n in nomes if tipos.get(n) in ("KEYBOARD", "KEYPAD") or efeitos_teclado.conhece(n)]
        self._pag_teclado(self.perifericos["Teclado"], teclados)
        nomes = [n for n in nomes if n not in teclados]
        p = self.paginas["Fitas"]
        for w in p.winfo_children():
            w.destroy()
        rodape = ctk.CTkFrame(p, fg_color="transparent")
        rodape.pack(side="bottom", fill="x", padx=20, pady=(4, 8))
        ctk.CTkLabel(rodape, text="Fita do app MR Star?", font=self.f(12), text_color=FRACO).pack(side="left")
        bf = self.botao(rodape, "Procurar fita Bluetooth", None, width=180)

        def procurar():
            bf.configure(state="disabled", text="Procurando...")
            self.app.procurar_fita(lambda: bf.winfo_exists() and bf.configure(state="normal", text="Procurar fita Bluetooth"))
        bf.configure(command=procurar)
        bf.pack(side="right")
        if len(nomes) > 2:
            p = Rolagem(p)
            p.pack(fill="both", expand=True)
        L = self.cfg["leds"]
        lados = self.colunas(p)
        for i, n in enumerate(nomes):
            L["dispositivos"].setdefault(n, True)
            self._aparelho(lados[i % 2], n, tipos.get(n))
        if not nomes:
            self.cartao(p, "Nenhum aparelho encontrado", "Aqui aparecem mouse, memória e outras luzes reconhecidas. "
                        "Se faltar algo, use o relatório na aba Ajustes.")
        self.app.save()

    def _pag_perifericos(self, p):
        """Um botão para cada periférico; o escolhido ocupa o resto da aba."""
        self.perifericos = {n: ctk.CTkFrame(p, fg_color="transparent") for n in ("Teclado", "Mouse", "Controles", "Webcam")}
        self.seg_perif = ctk.CTkSegmentedButton(p, values=list(self.perifericos), command=self._periferico, font=self.f(13, True),
                                                height=32, fg_color=CARTAO, unselected_color=CARTAO, unselected_hover_color=CAMPO,
                                                selected_color=BORDA, selected_hover_color=BORDA, text_color=TEXTO,
                                                corner_radius=10)
        self.seg_perif.pack(anchor="w", padx=10, pady=(0, 10))
        c = self.perifericos["Controles"]
        self.controles = {n: ctk.CTkFrame(c, fg_color="transparent") for n in (controle.NOME, dualsense.NOME)}
        self.seg_controle = ctk.CTkSegmentedButton(c, values=list(self.controles), command=self._controle, font=self.f(12), height=28,
                                                   fg_color=CAMPO, unselected_color=CAMPO, unselected_hover_color=BORDA,
                                                   selected_color=DESTAQUE, selected_hover_color=DESTAQUE2, text_color=TEXTO,
                                                   corner_radius=10)
        self.controle = AbaControle(self, self.controles[controle.NOME])
        self.dualsense = AbaDualSense(self, self.controles[dualsense.NOME])
        self._no_pc, self._qual_controle = None, None
        self._ver_controles()
        c.bind("<Map>", lambda e: self._ver_controles())
        self.mouse = AbaMouse(self, self.perifericos["Mouse"])
        c = Rolagem(self.perifericos["Webcam"])
        c.pack(fill="both", expand=True)
        self.webcam = AbaWebcam(self, c)
        self.teclas = None                  # só existe com o teclado magnético ligado
        self._periferico("Teclado")

    def _periferico(self, nome):
        self.seg_perif.set(nome)
        for f in self.perifericos.values():
            f.pack_forget()
        self.perifericos[nome].pack(fill="both", expand=True)

    def _ver_controles(self):
        """Mostra o controle que está no PC. A escolha entre eles só aparece quando há mais de um."""
        c = self.perifericos["Controles"]
        if not c.winfo_exists():
            return
        if self._espera_controles:
            self.after_cancel(self._espera_controles)
        self._espera_controles = self.after(2000, self._ver_controles)
        if self._no_pc is not None and not c.winfo_ismapped():
            return
        no_pc = [n for n, sim in ((dualsense.NOME, self.app.dualsense.modelo), (controle.NOME, controle.nome())) if sim]
        if no_pc == self._no_pc:
            return
        novos = [n for n in no_pc if n not in (self._no_pc or [])]
        self._no_pc = no_pc
        if novos or self._qual_controle not in no_pc:       # o que acabou de chegar vem para a frente
            self._controle((novos or no_pc or [self._qual_controle or dualsense.NOME])[0])
        else:
            self._controle(self._qual_controle)

    _espera_controles = None

    def _controle(self, nome):
        self._qual_controle = nome
        for w in (self.seg_controle, *self.controles.values()):
            w.pack_forget()
        if len(self._no_pc) > 1:
            self.seg_controle.set(nome)
            self.seg_controle.pack(anchor="w", padx=10, pady=(0, 10))
        self.controles[nome].pack(fill="both", expand=True)

    def _pag_teclado(self, p, nomes):
        """Akko e parentes têm efeitos próprios; os outros teclados usam o cartão comum."""
        for w in p.winfo_children():
            w.destroy()
        self.teclados = []
        antiga, self.teclas = self.teclas, None
        if len(nomes) > 1 or TECLADO_MAGNETICO in nomes:
            p = Rolagem(p)
            p.pack(fill="both", expand=True)
        for n in nomes:
            self.cfg["leds"]["dispositivos"].setdefault(n, True)
            if efeitos_teclado.conhece(n):
                self.teclados.append(AbaTeclado(self, p, n))
                if n == TECLADO_MAGNETICO:
                    self.teclas = AbaTeclas(self, p, self.teclados[-1], antiga)
                    self.teclados.append(self.teclas)
            else:
                self._aparelho(p, n, "KEYBOARD")
        if not nomes:
            self.cartao(p, "Nenhum teclado encontrado", "O teclado precisa estar ligado pelo cabo USB. Se ele não aparecer, "
                        "use o relatório na aba Ajustes.")

    def _aparelho(self, p, n, tipo):
        """Cartão de um aparelho: brilho sempre à mão; separado, também efeito, cor e velocidade."""
        L, fita = self.cfg["leds"], n in self.cfg["leds"]["fitas"]
        sep = L["separados"].setdefault(n, dict(SEPARADO_PADRAO))
        titulo = "Barra do monitor" if "Robobloq" in n else TIPOS.get(tipo, "Teclado" if "Teclado" in n else n)
        c = self.cartao(p, titulo, n if n != titulo else None)
        basicos = NOMES_FITA if tipo == "LEDSTRIP" and not fita else NOMES_SEPARADOS

        def segue():
            return L["dispositivos"][n]

        def brilho():
            return L["brilhos"].get(n, L["brilho"]) if segue() else sep["brilho"]

        def mudou():
            self.app.save()
            self.app.apply_leds()
            arrumar()

        def acompanhar(v):
            if not v:                                   # separa sem susto: começa igual ao que estava aceso
                sep["brilho"] = brilho()
                if sep["efeito"] == "nao-mexer":
                    sep.update({k: L[k] for k in ("efeito", "cor", "cor2", "velocidade")})
            L["dispositivos"][n] = v
            mudou()

        def novo_brilho(v):
            if segue():
                L["brilhos"][n] = v
            else:
                sep["brilho"] = v
                if sep["efeito"] in ("nao-mexer", "desligado"):
                    sep["efeito"] = "fixo"
            mudou()

        def igualar():
            L["brilhos"].pop(n, None)
            mudou()

        def efeito(k):
            sep["efeito"] = k
            mudou()

        def cor(chave):
            def escolheu(c):
                sep[chave] = c
                if sep["efeito"] in ("nao-mexer", "desligado", TELA) or not usa_cor(sep["efeito"]):
                    sep["efeito"] = "fixo"
                mudou()
            JanelaCor(self, sep.get(chave, "#FF2020"), escolheu)

        def velocidade(v):
            sep["velocidade"] = v
            mudou()

        def adianto(v):
            L["fita_adianto"] = v
            self.app.save()
            self.app.leds.adiantar_fita(v)

        def inverter(v):
            sep["inverter"] = v
            mudou()
            self.app.testar_tela()

        alto = ctk.CTkFrame(c, fg_color="transparent")
        alto.pack(fill="x", padx=16, pady=(2, 8))
        self.chave(alto, "Acompanhar as ventoinhas", segue(), acompanhar).pack(side="left")
        if fita:
            self.botao(alto, "Remover", lambda: self.app.remover_fita(n), width=76, height=26).pack(side="right")
        b_igual = self.botao(alto, "Igualar brilho", igualar, width=106, height=26)
        s_brilho = self.deslizante(c, "Brilho", 5, 100, brilho(), novo_brilho)
        self.brilhos[n] = lambda: s_brilho.mostrar(brilho())

        corpo = ctk.CTkFrame(c, fg_color="transparent")         # só quando está separado
        linha = ctk.CTkFrame(corpo, fg_color="transparent")
        linha.pack(fill="x", padx=16, pady=(0, 6))
        ctk.CTkLabel(linha, text="Efeito", width=86, anchor="w", font=self.f(), text_color=TEXTO).pack(side="left")
        b_efeito = self.botao(linha, "", None, width=170, height=28)
        b_efeito.configure(command=lambda: self._menu_efeitos(b_efeito, basicos, efeito))
        b_efeito.pack(side="left", padx=8)
        amostras = [ctk.CTkButton(linha, text="", width=36, height=28, corner_radius=10, border_width=2, border_color=BORDA,
                                  command=lambda k=k: cor(k)) for k in ("cor", "cor2")]
        s_vel = self.deslizante(corpo, "Velocidade", 20, 300, sep.get("velocidade", 100), velocidade)
        lados = ctk.CTkFrame(corpo, fg_color="transparent")     # só para a barra acompanhando a tela
        self.chave(lados, "Inverter lados", bool(sep.get("inverter")), inverter).pack(side="left")
        self.botao(lados, "Testar lados", self.app.testar_tela, width=110, height=26).pack(side="right")

        junto = ctk.CTkFrame(c, fg_color="transparent")         # só para a fita que acompanha
        if fita:
            self.deslizante(junto, "Adiantar", 0, 500, L["fita_adianto"], adianto, sufixo=" ms")
            self.botao(junto, "Testar sincronia", self.app.testar_sincronia, width=130, height=26).pack(
                anchor="e", padx=16, pady=(0, 10))

        def arrumar():
            for w in (corpo, junto, b_igual, lados, s_vel.master, *amostras):
                w.pack_forget()
            s_brilho.mostrar(brilho())
            if segue():
                if n in L["brilhos"]:
                    b_igual.pack(side="right", padx=(0, 6))
                if fita:
                    junto.pack(fill="x", pady=(0, 8))
                return
            k = sep["efeito"]
            b_efeito.configure(text={**NOMES_EFEITOS, **basicos}.get(k, "Não mexer").replace("★ ", "") + "  ▾")
            for chave, b in list(zip(("cor", "cor2"), amostras))[::-1]:
                if chave == "cor" or k in DUAS:
                    v = sep.get(chave, "#FF2020")
                    b.configure(fg_color=v, hover_color=v)
                    b.pack(side="right", padx=(6, 0))
            if k in EFEITOS_PC:
                s_vel.master.pack(fill="x", padx=16, pady=(2, 8))
            if k == TELA:
                lados.pack(fill="x", padx=16, pady=(0, 8))
            corpo.pack(fill="x", pady=(0, 8))
        arrumar()

    def _menu_efeitos(self, botao, basicos, escolher):
        """Os do próprio aparelho em cima; os outros, por categoria."""
        estilo = dict(tearoff=0, bg=CAMPO, fg=TEXTO, activebackground=BORDA, activeforeground=TEXTO, bd=0, relief="flat",
                      font=("Segoe UI", round(10 * max(1, self.escala))))
        m = Menu(self, **estilo)
        for k, nome in basicos.items():
            m.add_command(label=nome, command=lambda k=k: escolher(k))
        if basicos:
            m.add_separator()
        for cat, chaves in CATEGORIAS.items():
            s = Menu(m, **estilo)
            for k in chaves:
                if k in EFEITOS_PC:
                    s.add_command(label=NOMES_EFEITOS[k].replace("★ ", ""), command=lambda k=k: escolher(k))
            m.add_cascade(label=cat, menu=s)
        m.tk_popup(botao.winfo_rootx(), botao.winfo_rooty() + botao.winfo_height())
        m.grab_release()

    # ---------- telinha ----------
    def _pag_telinha(self, p):
        T = self.cfg["tela"]
        p, dir_ = self.colunas(p)
        c = self.cartao(p, "Telinha do water cooler")
        self.foto = ctk.CTkLabel(c, text="")
        self.foto.pack(pady=(4, 4))
        self.nome_arq = ctk.CTkLabel(c, text="", font=self.f(12), text_color=FRACO)
        self.nome_arq.pack(padx=16)
        self.botao(c, "Escolher imagem, GIF ou vídeo", self._arquivo, principal=True, height=38).pack(
            fill="x", padx=16, pady=(8, 10))
        self.sw_tela = self.chave(c, "Tela ligada", T["ligada"], lambda v: self.app.toggle_screen())
        self.sw_tela.pack(anchor="w", padx=16, pady=(0, 14))
        c = self.cartao(dir_, "Ajustes da tela")
        self.deslizante(c, "Brilho", 5, 100, T["brilho"], self._tela_brilho)
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(0, 12))
        ctk.CTkLabel(l, text="Girar", width=86, anchor="w", font=self.f(), text_color=TEXTO).pack(side="left")
        g = ctk.CTkSegmentedButton(l, values=["0°", "90°", "180°", "270°"], command=self._girar, font=self.f(),
                                   fg_color=CAMPO, unselected_color=CAMPO, unselected_hover_color=BORDA,
                                   selected_color=DESTAQUE, selected_hover_color=DESTAQUE2, text_color=TEXTO)
        g.set(f'{T["girar"]}°')
        g.pack(side="left", fill="x", expand=True, padx=8)
        self._mostrar_foto()

    def _mostrar_foto(self):
        arq, lado = self.cfg["tela"]["arquivo"], 600
        img = None
        try:
            if arq and not arq.lower().endswith(EXT_VIDEO):
                with Image.open(arq) as im:
                    img = ImageOps.fit(im.convert("RGB"), (lado, lado), Image.LANCZOS)
        except Exception:
            pass
        img = img or Image.new("RGB", (lado, lado), CAMPO)
        if arq.lower().endswith(EXT_VIDEO):
            ImageDraw.Draw(img).polygon([(242, 200), (242, 400), (417, 300)], fill=FRACO)
        masc = Image.new("L", (lado * 2, lado * 2), 0)
        ImageDraw.Draw(masc).ellipse((4, 4, lado * 2 - 5, lado * 2 - 5), fill=255)
        img.putalpha(masc.resize((lado, lado), Image.LANCZOS))
        self.foto.configure(image=ctk.CTkImage(img, size=(300, 300) if self.largo else (180, 180)))
        nome = os.path.basename(arq) if arq else "Nenhum arquivo escolhido"
        self.nome_arq.configure(text=nome if len(nome) < 56 else nome[:53] + "...")

    def _arquivo(self):
        f = filedialog.askopenfilename(parent=self, title="Imagem, GIF ou vídeo para a telinha", filetypes=[
            ("Imagens, GIFs e vídeos", "*.gif *.png *.jpg *.jpeg *.bmp *.webp *.mp4 *.mov *.mkv *.webm *.avi *.m4v"),
            ("Todos os arquivos", "*.*")])
        if f:
            self.cfg["tela"].update(arquivo=os.path.normpath(f), ligada=True)
            self.app.save()
            self._mostrar_foto()
            self.sincronizar()
            self.app.apply_screen()

    def _tela_brilho(self, v):
        self.cfg["tela"]["brilho"] = v
        self.app.save()
        self.app.screen.set_brightness(v)

    def _girar(self, v):
        self.cfg["tela"]["girar"] = int(v.rstrip("°"))
        self.app.save()
        self.app.apply_screen()

    # ---------- ajustes ----------
    def _pag_ajustes(self, p):
        L, pagina = self.cfg["leds"], p
        p, dir_ = self.colunas(p)
        c = self.cartao(p, "Ao iniciar", "O efeito toca nas luzes quando o programa abre.")
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(2, 8))
        rev = {v[0]: k for k, v in INTROS.items()}

        def intro(v):
            L["inicializacao"] = rev[v]
            self.app.save()
        self.menu(l, list(rev), INTROS.get(L["inicializacao"], INTROS["nenhuma"])[0], intro, 200).pack(side="left")

        def ver():
            L["ligado"] = True
            self.app.save()
            self.sincronizar()
            self.app.apply_leds(intro=L["inicializacao"])
        self.botao(l, "Ver agora", ver, width=100).pack(side="left", padx=10)
        if getattr(sys, "frozen", False):
            def auto(v):
                try:
                    autostart.definir(v)
                    self.app.status_var.set("Vai abrir com o Windows" if v else "Não abre mais com o Windows")
                except Exception as e:
                    self.app.status_var.set(f"Não consegui mudar o início automático: {e}")
                    sw.select() if autostart.ativo() else sw.deselect()
            sw = self.chave(c, "Abrir junto com o Windows", autostart.ativo(), auto)
            sw.pack(anchor="w", padx=16, pady=(0, 14))

        c = self.cartao(p, "Cores erradas ou efeito torto?", "Cada modelo de ventoinha e fita é diferente. "
                                                             "Acerte cada conector uma vez e o app lembra.")
        self.botao(c, "Acertar ventoinhas e fitas", self._acertar, width=210).pack(anchor="w", padx=16, pady=(2, 14))

        c = self.cartao(dir_, "Alguma luz não apareceu?", "Copie o relatório e mande para quem te passou o app. Ele leva só os "
                                                       "modelos dos aparelhos, nada pessoal.")
        self.botao(c, "Copiar relatório", self.app.copiar_relatorio, width=150).pack(anchor="w", padx=16, pady=(2, 14))

        if atualizar.disponivel():
            l = ctk.CTkFrame(pagina, fg_color="transparent")
            l.pack(side="bottom", fill="x", padx=20)
            ctk.CTkLabel(l, text=f"Versão {VERSAO}", font=self.f(12), text_color=FRACO).pack(side="left")
            self.botao(l, "Procurar atualização", lambda: self.app.procurar_atualizacao(True), width=150,
                       height=26).pack(side="right")
        c = self.cartao(dir_, "Economia", "Fecha o OpenRGB depois de 3 minutos sem uso.")

        def fechar(v):
            L["fechar_openrgb"] = v
            self.app.save()
        self.chave(c, "Fechar o OpenRGB quando não precisar", L.get("fechar_openrgb", True), fechar).pack(
            anchor="w", padx=16, pady=(2, 14))

    def _atualizar(self):
        self.b_atualizar.configure(state="disabled", text="Atualizando... o app vai reabrir sozinho")
        self.app.atualizar()

    def _acertar(self):
        from .acertar import Acertar
        Acertar(self)

    # ---------- estado ----------
    def sincronizar(self):
        nova = self.app.atualizacao
        if nova:
            self.b_atualizar.configure(state="normal", text=f"Atualizar para a versão {nova['versao']}")
            self.b_atualizar.pack(fill="x", padx=10, pady=(0, 6))
        self.mostrar_grupos()
        L = self.cfg["leds"]
        self.sw_luzes.select() if L["ligado"] else self.sw_luzes.deselect()
        self.sw_vent.select() if L["ligado"] and L["ventoinhas_ligadas"] else self.sw_vent.deselect()
        self.sw_tela.select() if self.cfg["tela"]["ligada"] else self.sw_tela.deselect()
        for t in [*self.teclados, self.controle, self.dualsense, self.inicio]:
            t.arrumar()
        L = self._luz()
        self._pintar_blocos()
        barra = L["efeito"] == BARRA_PASSANDO
        if not barra and self.qual.get() == "Fundo":
            self.qual.set("1ª cor")
        cores = ["1ª cor", "2ª cor"] + ["Fundo"] * barra
        if self.qual.cget("values") != cores:
            self.qual.configure(values=cores)
            self.qual.grid_columnconfigure(2, weight=int(barra), minsize=0)      # sem isso sobra um vão no fim
        self.s_larg.master.pack_forget()
        if barra:
            self.s_larg.master.pack(fill="x", padx=16, pady=(2, 8))
        chave = self._chave_cor()
        self.paleta.pode_apagar(chave == "fundo")
        atual = L.get(chave, "#000000")
        self.paleta.marcar(atual if usa_cor(L["efeito"]) else None)
        sai, entra = (self.dica_cor, self.qual) if L["efeito"] in DUAS else (self.qual, self.dica_cor)
        sai.pack_forget()
        entra.pack(fill="x", padx=16, pady=(4, 6) if entra is self.qual else (2, 4))
        self.dica_cor.configure(text="" if usa_cor(L["efeito"]) else
                                "Este efeito tem cores próprias. Escolher uma cor muda para Cor fixa.")
        self.s_vel.configure(state="normal" if L["efeito"] in EFEITOS_PC else "disabled",
                             progress_color=DESTAQUE if L["efeito"] in EFEITOS_PC else BORDA)
