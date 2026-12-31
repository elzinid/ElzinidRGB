"""Paleta de cores do painel: 60 cores com nome e mais as que a pessoa criar."""
from tkinter import colorchooser

import customtkinter as ctk
from PIL import Image, ImageDraw

# 12 por linha: vivas quentes a verdes, azuis a rosas, suaves, brancos e tons de pele/terra, profundas
CORES = [
    ("#FF003C", "Carmim"), ("#FF2020", "Vermelho"), ("#FF4500", "Laranja-fogo"), ("#FF6A00", "Laranja"),
    ("#FF9500", "Tangerina"), ("#FFC400", "Âmbar"), ("#FFEE00", "Amarelo"), ("#C8FF00", "Limão"),
    ("#7CFF00", "Verde-limão"), ("#00FF00", "Verde neon"), ("#21E05A", "Verde"), ("#00FF9D", "Menta neon"),

    ("#00FFD5", "Turquesa"), ("#00D5FF", "Ciano"), ("#00A2FF", "Azul-céu"), ("#2060FF", "Azul"),
    ("#0000FF", "Azul puro"), ("#5A3CFF", "Índigo"), ("#8000FF", "Violeta"), ("#9B30FF", "Roxo"),
    ("#D000FF", "Púrpura"), ("#FF00E5", "Magenta"), ("#FF2FA0", "Rosa"), ("#FF0060", "Framboesa"),

    ("#FF9E9E", "Coral claro"), ("#FFB38A", "Pêssego"), ("#FFD66E", "Damasco"), ("#FFF09A", "Baunilha"),
    ("#D8FF9A", "Pistache"), ("#A0FFB4", "Verde-pastel"), ("#9AFFE4", "Menta"), ("#9AE4FF", "Azul-bebê"),
    ("#9AB8FF", "Lavanda azul"), ("#BBA0FF", "Lilás"), ("#E6A0FF", "Orquídea"), ("#FFA0D8", "Chiclete"),

    ("#FFFFFF", "Branco"), ("#D9EEFF", "Branco gelo"), ("#B3DBFF", "Branco frio"), ("#FFF0DC", "Branco suave"),
    ("#FFDDB0", "Branco quente"), ("#FFC68A", "Luz de vela"), ("#FFB000", "Ouro"), ("#E08A3C", "Bronze"),
    ("#D9603B", "Terracota"), ("#FF7F6E", "Salmão"), ("#E8788A", "Rosé"), ("#F0B8C8", "Quartzo"),

    ("#B00020", "Rubi"), ("#A02800", "Ferrugem"), ("#B07000", "Mostarda"), ("#8A9A00", "Oliva"),
    ("#2E9A00", "Floresta"), ("#009A5C", "Esmeralda"), ("#009A9A", "Petróleo"), ("#006CB0", "Oceano"),
    ("#1A3CB0", "Safira"), ("#5A1FB0", "Ametista"), ("#96109A", "Uva"), ("#B01060", "Vinho rosado"),
]
APAGADO = "#000000"
NOMES = {**dict(CORES), APAGADO: "Apagado"}
COLUNAS, LARG, ALT, BOLA = 12, 36, 29, 23       # em pontos da tela
MAX_MINHAS = 11
S = 4                                           # desenha maior e reduz: bordas lisas


def guardar(minhas, cor):
    """A cor criada vai para a frente da fila; as da paleta não precisam."""
    if cor in NOMES:
        return
    if cor in minhas:
        minhas.remove(cor)
    minhas.insert(0, cor)
    del minhas[MAX_MINHAS:]


def _desenhar(cores, atual, anel, fundo):
    linhas = -(-len(cores) // COLUNAS)
    img = Image.new("RGB", (COLUNAS * LARG * S, linhas * ALT * S), fundo)
    d = ImageDraw.Draw(img)
    for i, c in enumerate(cores):
        x, y = (i % COLUNAS * LARG + LARG / 2) * S, (i // COLUNAS * ALT + ALT / 2) * S
        if c == atual:
            d.ellipse([v * 1.0 for v in (x - 14 * S, y - 14 * S, x + 14 * S, y + 14 * S)], fill=anel)
            d.ellipse((x - 11.8 * S, y - 11.8 * S, x + 11.8 * S, y + 11.8 * S), fill=fundo)
        r = (BOLA / 2 - (1.5 if c == atual else 0)) * S
        d.ellipse((x - r, y - r, x + r, y + r), fill=c)
    img = img.resize((COLUNAS * LARG * 2, linhas * ALT * 2), Image.LANCZOS)
    return ctk.CTkImage(img, size=(COLUNAS * LARG, linhas * ALT))


class Paleta(ctk.CTkFrame):
    """ao_escolher(cor) recebe "#RRGGBB". As cores criadas ficam em cfg["minhas_cores"], para todas as abas."""

    def __init__(self, pai, painel, ao_escolher, titulo="Cor", dona=None):
        super().__init__(pai, fg_color="transparent")
        from .panel import CARTAO, DESTAQUE, FRACO
        self.p, self.ao_escolher, self.titulo, self.dona = painel, ao_escolher, titulo, dona or painel
        self.minhas = painel.cfg.setdefault("minhas_cores", [])
        self._cores, self._feito, self.atual = (DESTAQUE, CARTAO), {}, None
        self.grade = self._faixa(self, lambda: [c for c, _ in CORES])
        self.grade.pack(padx=2)
        l = ctk.CTkFrame(self, fg_color="transparent", height=32)
        l.pack(fill="x", padx=2, pady=(2, 0))
        self.b_outra = painel.botao(l, "+ Criar cor", self._criar, width=84, height=26)
        self.b_outra.pack(side="right", padx=(0, 6))
        self.b_apagar = painel.botao(l, "Apagar", lambda: self.ao_escolher(APAGADO), width=70, height=26)
        self.nome = ctk.CTkLabel(l, text="", font=painel.f(12), text_color=FRACO, anchor="w")
        self.nome.pack(side="left", padx=(6, 0))
        self.linha = self._faixa(self, lambda: self.minhas)

    def _faixa(self, pai, cores):
        r = ctk.CTkLabel(pai, text="", cursor="hand2")

        def qual(e):
            z = r._get_widget_scaling()
            # a imagem fica no meio do rótulo
            w, h = COLUNAS * LARG, -(-len(cores()) // COLUNAS) * ALT
            x = (e.x - (e.widget.winfo_width() - w * z) / 2) / z
            y = (e.y - (e.widget.winfo_height() - h * z) / 2) / z
            i = int(y // ALT) * COLUNAS + int(x // LARG)
            return cores()[i] if 0 <= x < w and 0 <= y < h and i < len(cores()) else None

        def clicar(e):
            c = qual(e)
            if c:
                self.ao_escolher(c)

        def esquecer(e):
            c = qual(e)
            if c in self.minhas:
                self.minhas.remove(c)
                self.p.app.save()
                self.marcar(self.atual)
                self.p.sincronizar()
        r.bind("<Button-1>", clicar)
        r.bind("<Motion>", lambda e: self._dizer(qual(e) or self.atual))
        r.bind("<Leave>", lambda e: self._dizer(self.atual))
        r.bind("<Button-3>", esquecer)
        return r

    def pode_apagar(self, sim):
        """Para a cor de fundo, que também pode ser nenhuma."""
        if sim:
            self.b_apagar.pack(side="right", padx=(0, 6))
        else:
            self.b_apagar.pack_forget()

    def _dizer(self, cor):
        t = "" if not cor else NOMES.get(cor) or f"Sua cor {cor}" + ("  (botão direito apaga)" if cor in self.minhas else "")
        if self.nome.cget("text") != t:
            self.nome.configure(text=t)

    def _criar(self):
        r = colorchooser.askcolor(color=self.atual or "#FFFFFF", parent=self.dona, title=self.titulo)
        if r and r[1]:
            cor = r[1].upper()
            guardar(self.minhas, cor)
            self.ao_escolher(cor)
            self.p.sincronizar()            # as outras abas também mostram a cor nova

    def marcar(self, cor):
        """Mostra qual está em uso (None = nenhuma). Só redesenha o que mudou."""
        self.atual = cor
        for r, cores in ((self.grade, [c for c, _ in CORES]), (self.linha, list(self.minhas))):
            feito = (cor if cor in cores else None, tuple(cores))
            if cores and self._feito.get(r) != feito:
                r.configure(image=_desenhar(cores, cor, *self._cores))
                self._feito[r] = feito
        if self.minhas:
            self.linha.pack(padx=2)
        else:
            self.linha.pack_forget()
        self._dizer(cor)


class JanelaCor(ctk.CTkToplevel):
    """A mesma paleta numa janelinha, para os cartões da aba Fitas."""

    def __init__(self, painel, cor, ao_escolher):
        from .panel import CARTAO
        super().__init__(painel, fg_color=CARTAO)
        self.title("Escolher cor")
        self.resizable(False, False)
        self.transient(painel)

        def escolher(c):
            self.destroy()
            ao_escolher(c)
        pal = Paleta(self, painel, escolher, dona=self)
        pal.pack(padx=12, pady=12)
        pal.marcar(cor)
        self.geometry(f"+{painel.winfo_rootx() + 20}+{painel.winfo_rooty() + 220}")
        self.after(260, lambda: self.winfo_exists() and painel._icone_em(self))
        self.after(50, lambda: self.winfo_exists() and (self.lift(), self.focus_force()))
        self.bind("<Escape>", lambda e: self.destroy())
