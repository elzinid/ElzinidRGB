"""Periféricos > Mouse: o DPI dos Logitech, gravado no próprio mouse."""
import logging
import threading

import customtkinter as ctk

from . import mouse

log = logging.getLogger("rgbhub.mouse")
PRONTOS = (400, 800, 1600, 3200)
MENOR, MAIOR, PASSO = 100, 6400, 50
VIGIA = 4000        # ms entre uma leitura e outra, só com a aba na tela


class AbaMouse:
    """`p` é o Painel, de onde vêm as peças e a configuração."""

    def __init__(self, p, pai):
        from .panel import FRACO, TEXTO
        self.p, self.pai = p, pai
        self._ocupado, self._pedido, self._nome = False, None, None
        esq, dir_ = p.colunas(pai)
        c = p.cartao(esq, "Mouse")
        self.titulo = c.winfo_children()[-1]            # vira o nome do modelo quando ele responde
        self.estado = ctk.CTkLabel(c, text="Procurando o mouse...", font=p.f(12), text_color=FRACO, anchor="w", height=20)
        self.estado.pack(fill="x", padx=16)
        self.numero = ctk.CTkLabel(c, text="-", font=p.f(44, True), text_color=TEXTO, height=60)
        self.numero.pack(pady=(10, 0))
        ctk.CTkLabel(c, text="DPI", font=p.f(13), text_color=FRACO, height=18).pack(pady=(0, 10))
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=12, pady=(0, 10))
        l.grid_columnconfigure(tuple(range(len(PRONTOS))), weight=1, uniform="dpi")
        self.botoes = {}
        for i, v in enumerate(PRONTOS):
            b = self.botoes[v] = p.botao(l, str(v), lambda v=v: self._escolher(v), width=90, height=38, border_width=2)
            b.grid(row=0, column=i, padx=3, sticky="ew")
        self.s_dpi = p.deslizante(c, "Ajustar", MENOR, MAIOR, 1600, lambda v: self._escolher(round(v / PASSO) * PASSO), "")
        self.s_dpi.configure(number_of_steps=(MAIOR - MENOR) // PASSO)
        c = p.cartao(dir_, "Fica gravado no mouse", "O DPI vai para a memória do próprio mouse. Continua valendo com o app fechado, "
                                                    "depois de reiniciar e até em outro PC.\n\nNão precisa do G HUB. Se ele "
                                                    "estiver aberto, pode trocar o DPI por cima.")
        ctk.CTkFrame(c, fg_color="transparent", height=8).pack()
        self._espera = pai.after(VIGIA, self._vigiar)
        pai.bind("<Map>", lambda e: self._vigiar())     # olha na hora em que a aba aparece

    def _escolher(self, v):
        self._mostrar(v)
        self._pedido = v
        self._falar()

    def _falar(self):
        """Uma conversa por vez: aplica o último pedido, se houver, e lê como o mouse está."""
        if self._ocupado:
            return
        self._ocupado, v, self._pedido = True, self._pedido, None

        def worker():
            nome = dpi = erro = None
            try:
                with mouse.Mouse() as m:
                    nome = self._nome or m.nome()
                    if v:
                        m.por_dpi(v)
                        log.info("DPI %s", v)
                    dpi = m.dpi()
            except Exception as e:
                erro = e
                if v:
                    log.warning("DPI %s: %s", v, e)
            self.p.app.ui_q.put(lambda: self._respondeu(v, nome, dpi, erro))
        threading.Thread(target=worker, daemon=True).start()

    def _respondeu(self, v, nome, dpi, erro):
        self._ocupado = False
        if not self.pai.winfo_exists():
            return
        if self._pedido:
            return self._falar()
        if nome:
            self._nome = nome
            self.titulo.configure(text=nome)
        if erro is None:
            self.estado.configure(text="Conectado")
            self._mostrar(dpi)
            if v:
                self.p.app.status_var.set(f"Mouse em {dpi} DPI, gravado na memória dele")
        else:
            self.estado.configure(text="O mouse está dormindo ou desligado. Mexa nele." if mouse.plugado() else
                                  "Nenhum mouse Logitech encontrado.")
            if v:
                self.p.app.status_var.set(f"Não consegui mudar o DPI agora: {erro}")

    def _vigiar(self):
        if not self.pai.winfo_exists():
            return
        self.pai.after_cancel(self._espera)
        self._espera = self.pai.after(VIGIA, self._vigiar)
        if self.pai.winfo_ismapped():
            self._falar()

    _na_tela = 0

    def _mostrar(self, dpi):
        from .panel import CAMPO, DESTAQUE
        if dpi == self._na_tela:
            return
        self._na_tela = dpi
        self.numero.configure(text=str(dpi or "-"))
        for v, b in self.botoes.items():
            b.configure(border_color=DESTAQUE if v == dpi else CAMPO)
        if dpi:
            self.s_dpi.mostrar(dpi)
