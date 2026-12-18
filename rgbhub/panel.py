"""Janela do ElzinidRGB (modo escuro). Só existe enquanto está aberta."""
import os
import sys
from tkinter import colorchooser, filedialog

import customtkinter as ctk
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from . import atualizar, autostart
from .config import ROOT
from .effects import BARRA, EFEITOS_PC, INTROS, hsv
from .leds import NOMES_EFEITOS, NOMES_SEPARADOS, SEPARADO_PADRAO
from .versao import VERSAO
from .video import EXT_VIDEO

NOME_APP = "ElzinidRGB"
FUNDO, CARTAO, CAMPO, BORDA = "#0E1014", "#171A21", "#222732", "#2C3340"
TEXTO, FRACO, DESTAQUE, DESTAQUE2 = "#EEF1F6", "#98A2B3", "#2BC4A4", "#22A389"
CORES = ["#FFFFFF", "#B3DBFF", "#FF2020", "#FF6A00", "#FFC400", "#21E05A", "#00D5FF", "#2060FF", "#9B30FF", "#FF2FA0"]
ORDEM = ["fixo", "respirar", "piscar", "arco-iris", *EFEITOS_PC]
ABAS = ["Ventoinhas", "Aparelhos", "Telinha", "Ajustes"]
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


def previa(efeito, cor, w=80, h=12):
    """Faixa de cor feita com a própria função do efeito."""
    x, c = np.linspace(0, 1, w), _rgb(cor)
    if efeito in EFEITOS_PC:
        func, mem = EFEITOS_PC[efeito][1], {"grupo": BARRA}
        if efeito in ("pc-estrelas", "pc-chuva"):
            x = np.linspace(0, 1, 22)
            for t in np.arange(0, 3, 0.1):
                q = func(t, x, c, mem)
            q = np.repeat(q, 6, axis=0)[:w]
        elif efeito in ("pc-ciclo", "pc-batimento"):        # mudam no tempo, não no espaço
            q = np.array([func(t, np.array([0.5]), c, mem)[0] for t in np.linspace(0, 12 if "ciclo" in efeito else 1.2, w)])
        else:
            q = func(2.2 if efeito == "pc-risco" else 1.1, x, c, mem)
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
        self.geometry("500x690")
        self.resizable(False, False)
        self.after(250, self._icone)        # o CTk troca o ícone logo depois de abrir
        self._nomes = None
        self._cabecalho()
        self.paginas = {a: ctk.CTkFrame(self, fg_color="transparent") for a in ABAS}
        self._pag_ventoinhas(self.paginas[ABAS[0]])
        self._pag_telinha(self.paginas[ABAS[2]])
        self._pag_ajustes(self.paginas[ABAS[3]])
        ctk.CTkLabel(self, textvariable=app.status_var, text_color=FRACO, anchor="w", font=self.f(12)).pack(
            side="bottom", fill="x", padx=22, pady=(0, 10))
        self.b_atualizar = self.botao(self, "", self._atualizar, principal=True, height=34)
        self.trocar_aba(ABAS[0])
        self.dispositivos(app.leds.device_names or list(self.cfg["leds"]["dispositivos"]))
        self.sincronizar()

    # ---------- peças ----------
    @staticmethod
    def f(tam=13, forte=False):
        return ctk.CTkFont("Segoe UI", tam, "bold" if forte else "normal")

    def _icone(self):
        try:
            self.iconbitmap(recurso("elzinidrgb.ico"))
        except Exception:
            pass

    def cartao(self, pai, titulo, dica=None):
        c = ctk.CTkFrame(pai, fg_color=CARTAO, corner_radius=14)
        c.pack(fill="x", padx=16, pady=(0, 10))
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
        s.set(valor)
        s.pack(side="left", fill="x", expand=True, padx=8)
        s.bind("<ButtonRelease-1>", lambda e: ao_soltar(int(s.get())))
        return s

    def chave(self, pai, texto, ligado, comando):
        s = ctk.CTkSwitch(pai, text=texto, font=self.f(), text_color=TEXTO, progress_color=DESTAQUE,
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
                             fg_color=DESTAQUE if principal else CAMPO, text_color="#06231D" if principal else TEXTO,
                             hover_color=DESTAQUE2 if principal else BORDA, **kw)

    def _cabecalho(self):
        topo = ctk.CTkFrame(self, fg_color="transparent")
        topo.pack(fill="x", padx=20, pady=(14, 8))
        ctk.CTkLabel(topo, text="", image=ctk.CTkImage(self.app.icone, size=(34, 34))).pack(side="left")
        ctk.CTkLabel(topo, text=NOME_APP, font=self.f(22, True), text_color=TEXTO).pack(side="left", padx=10)
        self.sw_luzes = self.chave(topo, "Luzes", self.cfg["leds"]["ligado"], lambda v: self.app.toggle_leds())
        self.sw_luzes.pack(side="right")
        self.abas = ctk.CTkSegmentedButton(self, values=ABAS, command=self.trocar_aba, font=self.f(), height=34,
                                           fg_color=CARTAO, unselected_color=CARTAO, unselected_hover_color=CAMPO,
                                           selected_color=DESTAQUE, selected_hover_color=DESTAQUE2,
                                           text_color=TEXTO, corner_radius=10)
        self.abas.pack(fill="x", padx=16, pady=(0, 12))

    def trocar_aba(self, nome):
        self.abas.set(nome)
        for a, b in self.abas._buttons_dict.items():        # texto escuro na aba clara
            b.configure(text_color="#06231D" if a == nome else TEXTO)
        for p in self.paginas.values():
            p.pack_forget()
        self.paginas[nome].pack(fill="both", expand=True)

    # ---------- ventoinhas ----------
    def _pag_ventoinhas(self, p):
        L = self.cfg["leds"]
        c = self.cartao(p, "Efeito")
        g = ctk.CTkFrame(c, fg_color="transparent")
        g.pack(padx=10, pady=(0, 10))
        self.blocos = {}
        for i, k in enumerate(ORDEM):
            b = ctk.CTkButton(g, text=NOMES_EFEITOS[k].replace("★ ", ""), compound="bottom", width=104, height=50,
                              corner_radius=10, border_width=2, border_color=CAMPO, fg_color=CAMPO, hover_color=BORDA,
                              text_color=TEXTO, font=self.f(12), command=lambda k=k: self._efeito(k))
            b.grid(row=i // 4, column=i % 4, padx=3, pady=3)
            self.blocos[k] = b
        c = self.cartao(p, "Cor")
        g = ctk.CTkFrame(c, fg_color="transparent")
        g.pack(fill="x", padx=12)
        self.bolinhas = {}
        for cor in CORES:
            b = ctk.CTkButton(g, text="", width=30, height=30, corner_radius=15, fg_color=cor, hover_color=cor,
                              border_width=3, border_color=CARTAO, command=lambda cor=cor: self._cor(cor))
            b.pack(side="left", padx=3)
            self.bolinhas[cor] = b
        self.b_outra = self.botao(g, "Outra", self._outra_cor, width=56, height=28)
        self.b_outra.pack(side="left", padx=(6, 0))
        self.dica_cor = ctk.CTkLabel(c, text="", font=self.f(12), text_color=FRACO, anchor="w")
        self.dica_cor.pack(fill="x", padx=16, pady=(2, 4))
        c = self.cartao(p, "Ajuste fino")
        self.deslizante(c, "Brilho", 5, 100, L["brilho"], lambda v: self._led("brilho", v))
        self.s_vel = self.deslizante(c, "Velocidade", 20, 300, L["velocidade"], lambda v: self._led("velocidade", v))

    def _led(self, chave, valor, **kw):
        self.cfg["leds"][chave] = valor
        self.app.save()
        self.app.apply_leds(**kw)

    def _efeito(self, k):
        self.cfg["leds"]["ligado"] = True
        self._led("efeito", k)
        self.sincronizar()

    def _cor(self, cor):
        L = self.cfg["leds"]
        L["ligado"] = True
        if not usa_cor(L["efeito"]):
            L["efeito"] = "fixo"
        self._led("cor", cor)
        self.sincronizar()

    def _outra_cor(self):
        c = colorchooser.askcolor(color=self.cfg["leds"]["cor"], parent=self, title="Cor das ventoinhas")
        if c and c[1]:
            self._cor(c[1].upper())

    # ---------- teclado e barra ----------
    def dispositivos(self, nomes):
        tipos = self.cfg["leds"]["tipos"]
        tipos.update(self.app.leds.device_tipos)
        self.cfg["leds"]["zonas"].update(self.app.leds.device_zonas)
        # a placa-mãe leva as ventoinhas, que têm a própria aba
        nomes = [n for n in nomes if tipos.get(n, "MOTHERBOARD" if "MSI" in n else "") != "MOTHERBOARD"]
        if nomes == self._nomes:
            return
        self._nomes = list(nomes)
        for w in self.paginas[ABAS[1]].winfo_children():
            w.destroy()
        p = self.paginas[ABAS[1]]
        if len(nomes) > 2:
            p = ctk.CTkScrollableFrame(p, fg_color="transparent", scrollbar_button_color=BORDA,
                                       scrollbar_button_hover_color=FRACO)
            p.pack(fill="both", expand=True)
        L = self.cfg["leds"]
        rev = {v: k for k, v in NOMES_SEPARADOS.items()}
        for n in nomes:
            L["dispositivos"].setdefault(n, True)
            sep = L["separados"].setdefault(n, dict(SEPARADO_PADRAO))
            titulo = "Barra do monitor" if "Robobloq" in n else TIPOS.get(tipos.get(n), "Teclado" if "Teclado" in n else n)
            c = self.cartao(p, titulo, n if n != titulo else None)
            corpo = ctk.CTkFrame(c, fg_color="transparent")

            def mudou(**kw):
                self.app.save()
                self.app.apply_leds()

            def segue(v, n=n, corpo=corpo):
                L["dispositivos"][n] = v
                corpo.pack_forget() if v else corpo.pack(fill="x", pady=(4, 4))
                mudou()

            self.chave(c, "Acompanhar as ventoinhas", L["dispositivos"][n], segue).pack(anchor="w", padx=16, pady=(2, 12))
            linha = ctk.CTkFrame(corpo, fg_color="transparent")
            linha.pack(fill="x", padx=16, pady=(0, 6))

            def efeito(v, sep=sep):
                sep["efeito"] = rev[v]
                mudou()
            m = self.menu(linha, list(NOMES_SEPARADOS.values()), NOMES_SEPARADOS.get(sep["efeito"], "Não mexer"), efeito)
            m.pack(side="left")
            bc = ctk.CTkButton(linha, text="", width=44, height=28, corner_radius=10, fg_color=sep["cor"],
                               hover_color=sep["cor"], border_width=2, border_color=BORDA)
            bc.pack(side="right")
            ctk.CTkLabel(linha, text="Cor", font=self.f(), text_color=FRACO).pack(side="right", padx=8)

            def cor(sep=sep, bc=bc, m=m):
                r = colorchooser.askcolor(color=sep["cor"], parent=self, title="Cor")
                if r and r[1]:
                    sep["cor"] = r[1].upper()
                    bc.configure(fg_color=sep["cor"], hover_color=sep["cor"])
                    if sep["efeito"] in ("nao-mexer", "desligado", "arco-iris"):
                        sep["efeito"] = "fixo"
                        m.set(NOMES_SEPARADOS["fixo"])
                    mudou()
            bc.configure(command=cor)

            def brilho(v, sep=sep):
                sep["brilho"] = v
                mudou()
            self.deslizante(corpo, "Brilho", 5, 100, sep["brilho"], brilho)
            if not L["dispositivos"][n]:
                corpo.pack(fill="x", pady=(4, 4))
        if not nomes:
            self.cartao(p, "Nenhum aparelho encontrado", "Aqui aparecem teclado, mouse, memória e outras luzes reconhecidas. "
                        "Se faltar algo, use o relatório na aba Ajustes.")
        self.app.save()

    # ---------- telinha ----------
    def _pag_telinha(self, p):
        T = self.cfg["tela"]
        c = self.cartao(p, "Telinha do water cooler")
        self.foto = ctk.CTkLabel(c, text="")
        self.foto.pack(pady=(4, 4))
        self.nome_arq = ctk.CTkLabel(c, text="", font=self.f(12), text_color=FRACO)
        self.nome_arq.pack(padx=16)
        self.botao(c, "Escolher imagem, GIF ou vídeo", self._arquivo, principal=True, height=38).pack(
            fill="x", padx=16, pady=(8, 10))
        self.sw_tela = self.chave(c, "Tela ligada", T["ligada"], lambda v: self.app.toggle_screen())
        self.sw_tela.pack(anchor="w", padx=16, pady=(0, 14))
        c = self.cartao(p, "Ajustes da tela")
        self.deslizante(c, "Brilho", 5, 100, T["brilho"], self._tela_brilho)
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(0, 12))
        ctk.CTkLabel(l, text="Girar", width=86, anchor="w", font=self.f(), text_color=TEXTO).pack(side="left")
        g = ctk.CTkSegmentedButton(l, values=["0°", "90°", "180°", "270°"], command=self._girar, font=self.f(),
                                   fg_color=CAMPO, unselected_color=CAMPO, unselected_hover_color=BORDA,
                                   selected_color="#3B465A", selected_hover_color="#3B465A", text_color=TEXTO)
        g.set(f'{T["girar"]}°')
        g.pack(side="left", fill="x", expand=True, padx=8)
        self._mostrar_foto()

    def _mostrar_foto(self):
        arq, lado = self.cfg["tela"]["arquivo"], 360
        img = None
        try:
            if arq and not arq.lower().endswith(EXT_VIDEO):
                with Image.open(arq) as im:
                    img = ImageOps.fit(im.convert("RGB"), (lado, lado), Image.LANCZOS)
        except Exception:
            pass
        img = img or Image.new("RGB", (lado, lado), CAMPO)
        if arq.lower().endswith(EXT_VIDEO):
            ImageDraw.Draw(img).polygon([(145, 120), (145, 240), (250, 180)], fill=FRACO)
        masc = Image.new("L", (lado * 2, lado * 2), 0)
        ImageDraw.Draw(masc).ellipse((4, 4, lado * 2 - 5, lado * 2 - 5), fill=255)
        img.putalpha(masc.resize((lado, lado), Image.LANCZOS))
        self.foto.configure(image=ctk.CTkImage(img, size=(180, 180)))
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
        L = self.cfg["leds"]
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

        c = self.cartao(p, "Alguma luz não apareceu?", "Copie o relatório e mande para quem te passou o app. Ele leva só os "
                                                       "modelos dos aparelhos, nada pessoal.")
        self.botao(c, "Copiar relatório", self.app.copiar_relatorio, width=150).pack(anchor="w", padx=16, pady=(2, 14))

        if atualizar.disponivel():
            l = ctk.CTkFrame(p, fg_color="transparent")
            l.pack(side="bottom", fill="x", padx=20)
            ctk.CTkLabel(l, text=f"Versão {VERSAO}", font=self.f(12), text_color=FRACO).pack(side="left")
            self.botao(l, "Procurar atualização", lambda: self.app.procurar_atualizacao(True), width=150,
                       height=26).pack(side="right")
        c = self.cartao(p, "Economia", "Fecha o OpenRGB depois de 3 minutos sem uso.")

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
            self.geometry("500x732")        # espaço para o botão
            self.b_atualizar.pack(side="bottom", fill="x", padx=16, pady=(0, 6), before=self.paginas[self.abas.get()])
        L = self.cfg["leds"]
        self.sw_luzes.select() if L["ligado"] else self.sw_luzes.deselect()
        self.sw_tela.select() if self.cfg["tela"]["ligada"] else self.sw_tela.deselect()
        cor_mudou = getattr(self, "_cor_previa", None) != L["cor"]
        for k, b in self.blocos.items():
            if cor_mudou and (usa_cor(k) or not hasattr(self, "_cor_previa")):
                b.configure(image=previa(k, L["cor"]))
            b.configure(border_color=DESTAQUE if k == L["efeito"] and L["ligado"] else CAMPO)
        self._cor_previa = L["cor"]
        for cor, b in self.bolinhas.items():
            b.configure(border_color=DESTAQUE if cor == L["cor"] else CARTAO)
        self.b_outra.configure(border_width=2 if L["cor"] not in CORES else 0, border_color=DESTAQUE)
        self.dica_cor.configure(text="" if usa_cor(L["efeito"]) else
                                "Este efeito tem cores próprias. Escolher uma cor muda para Cor fixa.")
        self.s_vel.configure(state="normal" if L["efeito"] in EFEITOS_PC else "disabled",
                             progress_color=DESTAQUE if L["efeito"] in EFEITOS_PC else BORDA)
