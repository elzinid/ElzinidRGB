"""As outras partes da configuração do teclado: função das teclas, cores, macros, opções e calibração."""
import logging
import os
import threading
import time
import tkinter
from tkinter import messagebox

import customtkinter as ctk

from . import acoes_teclado as A, teclas as T
from .config import ROOT
from .desenho_teclado import desenhar
from .paleta import Paleta

log = logging.getLogger("rgbhub.teclas")
TIPOS = {"Normal": T.NORMAL, "Toque e segurar": T.DOIS_USOS, "Liga e desliga": T.TRAVA, "Repete sozinha": T.REPETE,
         "Várias ações": T.VARIAS}
LINHAS_ACAO = {T.NORMAL: ("Faz",), T.SNAP: ("Faz",), T.TRAVA: ("Faz",), T.REPETE: ("Faz",), T.DOIS_USOS: ("Segurando", "Num toque"),
               T.VARIAS: ("1ª ação", "2ª ação", "3ª ação", "4ª ação")}
ESTADOS = ("-", "Toque", "Segura")
MAX_DESENHOS = 5


class Ouvinte:
    """Escuta o que a pessoa digita enquanto grava um atalho ou uma macro."""

    def __init__(self, pai):
        self.w = tkinter.Frame(pai, width=1, height=1, takefocus=1)
        self.w.place(x=-5, y=-5)
        self.f = self.fim = None
        self.w.bind("<KeyPress>", lambda e: self._tecla(e, True))
        self.w.bind("<KeyRelease>", lambda e: self._tecla(e, False))
        self.w.bind("<FocusOut>", lambda e: self.parar())

    def ouvir(self, f, fim):
        self.parar()
        self.w.focus_force()
        self.f, self.fim, self.baixas = f, fim, set()

    def parar(self):
        fim, self.f, self.fim = self.fim, None, None
        if fim:
            fim()

    def _tecla(self, e, apertou):
        k = A.tecla_do_evento(e)
        if self.f and k and apertou != (k in self.baixas):      # o Windows repete a tecla segurada
            self.baixas ^= {k}
            self.f(k, apertou)
        return "break"


class Funcoes:
    """O que cada tecla faz, sozinha ou com o Fn."""

    def __init__(self, a, pai):
        from .panel import FRACO, TEXTO
        self.a, p = a, a.p
        self.ouvinte, self._linhas_de, self.gravando = Ouvinte(pai), None, None
        self.esq, dir_ = p.colunas(pai)
        c = self.cartao = p.cartao(self.esq, "O que a tecla faz")
        self.camada = a.luz._segmentos(c, ["Sozinha", "Com o Fn"], lambda v: a.arrumar())
        self.camada.set("Sozinha")
        self.camada.pack(fill="x", padx=16, pady=(0, 8))
        self.corpo = ctk.CTkFrame(c, fg_color="transparent")
        self.corpo.pack(fill="x", pady=(0, 6))
        c = p.cartao(dir_, "Jeito de funcionar")
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(0, 8))
        ctk.CTkLabel(l, text="Tipo", font=p.f(), text_color=TEXTO).pack(side="left", padx=(0, 8))
        self.m_tipo = p.menu(l, list(TIPOS), "-", self._tipo, 170)
        self.m_tipo.pack(side="left")
        self.b_original = p.botao(l, "Voltar ao original", self._original, width=140, height=28)
        self.b_original.pack(side="right")
        self.dica = ctk.CTkLabel(c, text="", font=p.f(12), text_color=FRACO, anchor="w", justify="left", wraplength=430)
        self.dica.pack(fill="x", padx=16, pady=(0, 10))

    def abrir(self):
        pass

    def _fn(self):
        return self.camada.get() == "Com o Fn"

    def _mapa(self, i):
        return T.FN if self._fn() else T.MAPAS[i]

    def _por(self, i, v):
        for p in self.a.pode():
            self.a.novo[self._mapa(i)][p] = v
        self.a.arrumar()

    def _original(self):
        a = self.a
        for p in a.pode():
            if self._fn():
                a.novo[T.FN][p] = FN_ORIGINAL.get(p, 0)
            else:
                a.soltar_par(p)
                self._limpar(p)
                a.por_tipo(p, T.NORMAL)
                a.novo["mapa0"][p] = T.ORIGINAL[p]
        a.arrumar()

    def _limpar(self, p):
        for m in T.MAPAS[1:]:
            self.a.novo[m][p] = 0
        self.a.novo[T.ETAPAS][p] = 0
        for c in (T.PONTO1, T.TEMPO):
            self.a.novo[c][p] = self.a.lido[c][p]

    def _tipo(self, nome):
        a, tipo = self.a, TIPOS[nome]
        n = a.novo
        for p in a.pode():
            if a.tipo(p) == tipo:
                continue
            a.soltar_par(p)
            self._limpar(p)
            a.por_tipo(p, tipo)
            if tipo == T.DOIS_USOS:
                n["mapa1"][p] = n["mapa0"][p]
                n[T.TEMPO][p] = 20
            if tipo == T.VARIAS:
                n[T.ETAPAS][p] = A.montar_etapas([A.SEGURA, A.SEGURA, A.SEGURA, A.VAZIO])
                if n[T.ACIONA][p] * a.u < 1:            # o fundo precisa de espaço para existir uma metade
                    n[T.ACIONA][p] = n[T.SOLTA][p] = round(3 / a.u)
                n[T.PONTO1][p] = n[T.ACIONA][p] // 2
        a.arrumar()

    def _menu(self, i, botao):
        from .painel_teclas import abrir_menu, novo_menu
        p = self.a.p
        m = novo_menu(p)
        m.add_command(label="Apertar no teclado...", command=lambda: self._capturar(i, botao))
        m.add_command(label="Nada", command=lambda: self._por(i, A.DESLIGADA))
        m.add_separator()
        for g, acoes in A.GRUPOS.items():
            s = novo_menu(p, m)
            for nome, v in acoes.items():
                s.add_command(label=nome, command=lambda v=v: self._por(i, v))
            m.add_cascade(label=g, menu=s)
        s = novo_menu(p, m)
        for modo, texto in enumerate(A.MODOS_MACRO):
            x = novo_menu(p, s)
            for k in range(A.MACROS):
                x.add_command(label=f"Macro {k + 1}", command=lambda k=k, modo=modo: self._por(i, A.macro(k, modo)))
            s.add_cascade(label=texto, menu=x)
        m.add_cascade(label="Macros", menu=s)
        abrir_menu(m, botao)

    def _capturar(self, i, botao):
        juntas = []

        def tecla(k, apertou):
            if apertou and len(juntas) < 3:
                juntas.append(k)
            elif not apertou and juntas:
                self._por(i, A.atalho(juntas))
                self.ouvinte.parar()

        def fim():
            self.gravando = None
            self.a.arrumar()
        botao.configure(text="Aperte agora...")
        self.gravando = i
        self.ouvinte.ouvir(tecla, fim)

    def _montar(self, tipo):
        """As linhas de ação do tipo escolhido."""
        from .panel import FRACO, TEXTO
        if self._linhas_de == tipo:
            return
        self._linhas_de = tipo
        for w in self.corpo.winfo_children():
            w.destroy()
        p, self.botoes, self.celulas = self.a.p, [], []
        varias = tipo == T.VARIAS
        if varias:
            l = ctk.CTkFrame(self.corpo, fg_color="transparent")
            l.pack(fill="x", padx=16)
            for n in ("Soltou", "Subiu", "Fundo", "Metade"):
                ctk.CTkLabel(l, text=n, width=62, font=p.f(11), text_color=FRACO, height=16).pack(side="right", padx=(4, 0))
        for i, texto in enumerate(LINHAS_ACAO[tipo]):
            l = ctk.CTkFrame(self.corpo, fg_color="transparent")
            l.pack(fill="x", padx=16, pady=(0, 6))
            if not varias:
                ctk.CTkLabel(l, text=texto, width=86, anchor="w", font=p.f(), text_color=TEXTO).pack(side="left")
            b = p.botao(l, "-", None, width=150, height=30)
            b.configure(command=lambda i=i, b=b: self._menu(i, b))
            for e in range(3, -1, -1) if varias else ():
                x = p.botao(l, "-", lambda i=i, e=e: self._etapa(i, e), width=62, height=28)
                x.configure(font=p.f(11))
                x.pack(side="right", padx=(4, 0))
                self.celulas.append((i, e, x))
            b.pack(side="left", fill="x", expand=True)
            self.botoes.append(b)
        self.metade = self.tempo = None
        if varias:
            self.metade = self.a.regua(self.corpo, T.PONTO1, "Metade", self._metade)
        if tipo == T.DOIS_USOS:
            self.tempo = p.deslizante(self.corpo, "Segurar por", 50, 1000, 200, self._tempo, " ms")

    def _tempo(self, v):
        for p in self.a.pode():
            self.a.novo[T.TEMPO][p] = round(v / 10)
        self.a.arrumar()

    def _metade(self, v):
        for p in self.a.pode():
            self.a.novo[T.PONTO1][p] = min(round(v / self.a.u), self.a.novo[T.ACIONA][p] - round(0.05 / self.a.u))

    def _etapa(self, i, e):
        sel = self.a.pode()
        if not sel:
            return
        b = bytearray(self.a.novo[T.ETAPAS][sel[0]].to_bytes(4, "little"))
        s = A.ler_etapas(b[i])
        s[e] = (s[e] + 1) % (2 if e == 3 else 3)
        b[i] = A.montar_etapas(s)
        for p in sel:
            self.a.novo[T.ETAPAS][p] = int.from_bytes(b, "little")
        self.a.arrumar()

    def estilo(self, p):
        from .panel import CAMPO
        n = self.a.novo
        if not n:
            return CAMPO, ""
        if self._fn():
            v = n[T.FN][p]
            return (VINHO, A.nome(v)) if v else (CAMPO, "")
        if self.a.tipo(p) in TIPOS.values() and self.a.tipo(p) != T.NORMAL:
            return CINZA, next(k for k, t in TIPOS.items() if t == self.a.tipo(p))
        v = n["mapa0"][p]
        return (CAMPO, "") if v == T.ORIGINAL[p] else (VINHO, A.nome(v))

    def arrumar(self):
        from .panel import CAMPO, DESTAQUE
        a, sel, fn = self.a, self.a.pode(), self._fn()
        n = a.novo
        tipos = {a.tipo(p) for p in sel}
        tipo = tipos.pop() if len(tipos) == 1 and not fn else T.NORMAL
        misto = bool(tipos)
        self._montar(tipo)
        self.m_tipo.configure(state="normal" if sel and not fn else "disabled")
        self.m_tipo.set("vários" if misto and not fn else "-" if not sel or fn else
                        "Snap tap" if tipo == T.SNAP else next(k for k, t in TIPOS.items() if t == tipo))
        self.b_original.configure(state="normal" if sel else "disabled")
        for i, b in enumerate(self.botoes):
            v = {n[self._mapa(i)][p] for p in sel}
            if self.gravando != i:
                texto = "várias" if len(v) > 1 else A.nome(v.pop()) if v else "Escolha uma tecla"
                b.configure(text=texto + ("  ▾" if sel else ""), state="normal" if sel else "disabled")
        for i, e, x in self.celulas:
            s = A.ler_etapas(n[T.ETAPAS][sel[0]].to_bytes(4, "little")[i])[e]
            x.configure(text=ESTADOS[s], fg_color=DESTAQUE if s else CAMPO, text_color="#FFFFFF" if s else "#A8A8A8")
        if self.metade:
            self.metade(sel)
        if self.tempo and sel:
            self.tempo.mostrar(n[T.TEMPO][sel[0]] * 10)
        self.dica.configure(text=
                            "Clique em uma tecla no desenho e escolha o que ela faz." if not a.sel else
                            "Com o Fn segurado, a tecla faz isto. Vale para os 3 perfis." if fn else
                            {T.DOIS_USOS: "Um toque rápido faz uma coisa; segurar faz outra.",
                             T.TRAVA: "Um toque deixa a tecla apertada; outro toque solta.",
                             T.REPETE: "Um toque começa a repetir a tecla; outro toque para.",
                             T.SNAP: "Está em snap tap. Escolher outro tipo desfaz o par.",
                             T.VARIAS: "Até 4 ações conforme a profundidade. Metade: passou do primeiro ponto. Fundo: passou do acionamento. "
                                       "Clique em cada etapa: Toque aperta e solta; Segura fica até a etapa seguinte."}.get(
                                tipo, "Normal: a tecla faz uma coisa só. Pode ser outra tecla, um atalho, música, mouse ou macro."))


FN_ORIGINAL = {
    0: A.acao(0, 0, 53, 0), 1: A.acao(10, 2, 0, 0), 6: A.acao(3, 0, 148, 1), 12: A.acao(3, 0, 138, 1),
    14: A.acao(10, 10, 0, 0), 17: A.acao(10, 3, 0, 0), 18: A.acao(3, 0, 33, 2), 24: A.acao(3, 0, 35, 2),
    28: A.acao(3, 0, 146, 1), 30: A.acao(3, 0, 131, 1), 33: A.acao(8, 0, 4, 0), 36: A.acao(3, 0, 205, 0),
    39: A.acao(8, 0, 4, 1), 42: A.acao(3, 0, 182, 0), 45: A.acao(8, 0, 4, 2), 48: A.acao(3, 0, 181, 0),
    50: A.acao(0, 0, 73, 0), 51: A.acao(8, 0, 4, 3), 52: A.acao(3, 0, 226, 0), 54: A.acao(8, 0, 4, 0),
    57: A.acao(10, 12, 0, 0), 58: A.acao(3, 0, 234, 0), 59: A.acao(10, 11, 0, 0), 60: A.acao(8, 0, 4, 1),
    62: A.acao(0, 0, 70, 0), 64: A.acao(3, 0, 233, 0), 66: A.acao(0, 0, 68, 0), 67: A.acao(13, 3, 1, 0),
    71: A.acao(10, 23, 0, 0), 72: A.acao(0, 0, 69, 0), 73: A.acao(13, 3, 2, 0), 77: A.acao(13, 5, 0, 2),
    79: A.acao(0, 0, 76, 0), 80: A.acao(13, 5, 1, 0), 82: A.acao(13, 2, 1, 0), 83: A.acao(13, 2, 2, 0),
    85: A.acao(13, 1, 4, 0), 86: A.acao(13, 1, 5, 0), 87: A.acao(13, 1, 6, 0), 88: A.acao(13, 1, 7, 0),
    89: A.acao(13, 5, 0, 1),
}


class Cores:
    """Uma cor para cada tecla, em até 5 desenhos guardados no teclado."""

    def __init__(self, a, pai):
        from .panel import FRACO
        self.a, p = a, a.p
        self.desenhos = a.luz.sep.setdefault("desenhos", {})
        esq, dir_ = p.colunas(pai)
        c = p.cartao(esq, "Cor das teclas escolhidas")
        self.paleta = Paleta(c, p, self._cor, "Cor da tecla")
        self.paleta.pack(fill="x", padx=12, pady=(0, 8))
        self.paleta.pode_apagar(True)
        c = p.cartao(dir_, "Desenho")
        self.seg = a.luz._segmentos(c, [str(i + 1) for i in range(MAX_DESENHOS)], lambda v: a.arrumar())
        self.seg.set(str(a.luz.sep.get("sentidos", {}).get("tec-desenho", 0) + 1))
        self.seg.pack(fill="x", padx=16, pady=(0, 8))
        self.b_mostrar = p.botao(c, "Mostrar no teclado", self._mostrar, principal=True, height=34, text_color_disabled=FRACO)
        self.b_mostrar.pack(fill="x", padx=16, pady=(0, 8))
        ctk.CTkLabel(c, text="Escolha as teclas, depois a cor. O teclado só muda ao apertar Mostrar. "
                             "Para voltar a um efeito, escolha outro lá em cima.", font=p.f(12), text_color=FRACO, anchor="w",
                     justify="left", wraplength=430).pack(fill="x", padx=16, pady=(0, 10))

    def abrir(self):
        pass

    def _atual(self):
        return self.desenhos.setdefault(self.seg.get(), {})

    def _cor(self, cor):
        from .paleta import APAGADO
        d = self._atual()
        for p in self.a.sel:
            if cor == APAGADO:
                d.pop(str(p), None)
            else:
                d[str(p)] = cor
        self.a.p.app.save()
        self.a.arrumar()

    def _mostrar(self):
        from .leds import _hex_led
        i, cores = int(self.seg.get()) - 1, {int(p): _hex_led(c) for p, c in self._atual().items()}

        def pronto(_):
            self.a.luz.mostrar_desenho(i)
            if not self.a.luz.L["ligado"]:
                self.a.p.app.status_var.set("Desenho guardado. As luzes estão desligadas: ligue em Luzes, lá em cima")
        self.a.fazer("Pintando...", lambda t: t.por_foto(i, cores), pronto)

    def estilo(self, p):
        return self._atual().get(str(p), "#000000"), ""

    def arrumar(self):
        d = self._atual()
        c = {d.get(str(p)) for p in self.a.sel}
        self.paleta.marcar(c.pop() if len(c) == 1 else None)
        self.b_mostrar.configure(state="normal" if d and self.a.novo and not self.a._ocupado else "disabled")


class Macros:
    """Sequências de teclas e cliques gravadas no teclado."""

    def __init__(self, a, pai):
        from .panel import CAMPO, FRACO, TEXTO
        self.a, p = a, a.p
        self.i, self.eventos, self.vezes, self.guardada, self.lida, self.gravando = 0, [], 1, (1, []), None, False
        self.ouvinte = Ouvinte(pai)
        esq, dir_ = p.colunas(pai)
        c = p.cartao(esq, "Macro")
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(0, 6))
        self.m_qual = p.menu(l, [f"Macro {k + 1}" for k in range(A.MACROS)], "Macro 1", self._escolher, 120)
        self.m_qual.pack(side="left")
        self.b_gravar = p.botao(l, "Gravar teclas", self._gravar, width=120, height=28)
        self.b_gravar.pack(side="right")
        self.b_mouse = p.botao(l, "+ Clique  ▾", self._menu_mouse, width=100, height=28)
        self.b_mouse.pack(side="right", padx=6)
        self.lista = ctk.CTkTextbox(c, height=112, fg_color=CAMPO, text_color=TEXTO, font=p.f(12), wrap="word", state="disabled")
        self.lista.pack(fill="x", padx=16, pady=(0, 6))
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(0, 10))
        self.b_ultimo = p.botao(l, "Tirar o último", lambda: self._mudar(self.eventos[:-1]), width=110, height=28)
        self.b_ultimo.pack(side="left")
        self.b_limpar = p.botao(l, "Limpar", lambda: self._mudar([]), width=80, height=28)
        self.b_limpar.pack(side="left", padx=6)
        self.m_tempo = p.menu(l, ["10 ms", "30 ms", "50 ms", "100 ms", "200 ms"], "Mesmo intervalo", self._tempo, 160)
        self.m_tempo.pack(side="right")

        c = p.cartao(dir_, "Guardar e usar")
        self.s_vezes = p.deslizante(c, "Repetir", 1, 50, 1, self._repetir, "x")
        self.b_guardar = p.botao(c, "Guardar no teclado", self._guardar, principal=True, height=34, text_color_disabled=FRACO)
        self.b_guardar.pack(fill="x", padx=16, pady=(0, 8))
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(0, 8))
        self.m_modo = p.menu(l, list(A.MODOS_MACRO), A.MODOS_MACRO[0], lambda v: None, 150)
        self.m_modo.pack(side="left")
        self.b_usar = p.botao(l, "Pôr nas teclas escolhidas", self._usar, width=180, height=30)
        self.b_usar.pack(side="right")
        self.dica = ctk.CTkLabel(c, text="", font=p.f(12), text_color=FRACO, anchor="w", justify="left", wraplength=430)
        self.dica.pack(fill="x", padx=16, pady=(0, 10))

    def abrir(self):
        if self.lida != self.i and self.a.novo and not self.a._ocupado:
            self._ler()

    def _ler(self):
        i = self.i

        def pronto(b):
            self.lida = i
            try:
                self.vezes, self.eventos = A.ler_macro(b)
                self.estranha = False
            except ValueError:
                self.vezes, self.eventos, self.estranha = 1, [], True
            self.guardada = self.vezes, list(self.eventos)
        self.a.fazer("Lendo a macro...", lambda t: t.macro(i), pronto)

    estranha = False

    def _escolher(self, nome):
        self.ouvinte.parar()
        if self.a._ocupado or self.guardada != (self.vezes, self.eventos) and not messagebox.askyesno(
                "Macro", f"A Macro {self.i + 1} mudou e não foi guardada no teclado. Descartar as mudanças?", parent=self.a.p):
            return self.a.arrumar()
        self.i = int(nome.split()[1]) - 1
        self._ler()

    def _mudar(self, eventos):
        try:
            A.montar_macro(self.vezes, eventos)
        except ValueError:                      # encheu: para de gravar
            self.a.p.app.status_var.set("A macro chegou ao tamanho máximo do teclado")
            return self.ouvinte.parar()
        self.eventos = eventos
        self.a.arrumar()

    def _gravar(self):
        if self.gravando:
            return self.ouvinte.parar()
        self._antes = None

        def tecla(k, apertou):
            agora, ev = time.perf_counter(), list(self.eventos)
            if ev and self._antes:              # a espera fica no evento anterior
                ev[-1] = (*ev[-1][:2], min(5000, max(1, round((agora - self._antes) * 1000))))
            self._antes = agora
            self._mudar([*ev, (k, int(apertou), 30)])

        def fim():
            self.gravando = False
            for k in self.ouvinte.baixas:       # parou com a tecla apertada: solta no fim
                self.eventos.append((k, 0, 30))
            self.a.arrumar()
        self.ouvinte.ouvir(tecla, fim)
        self.gravando = True
        self.a.arrumar()

    def _menu_mouse(self):
        from .painel_teclas import abrir_menu, novo_menu
        m = novo_menu(self.a.p)
        for k, n in A.BOTOES.items():
            m.add_command(label=n, command=lambda k=k: self._mudar([*self.eventos, (k, 1, 30), (k, 0, 30)]))
        abrir_menu(m, self.b_mouse)

    def _tempo(self, v):
        self.m_tempo.set("Mesmo intervalo")
        self._mudar([(k, a, int(v.split()[0])) for k, a, _ in self.eventos])

    def _repetir(self, v):
        self.vezes = v
        self.a.arrumar()

    def _guardar(self):
        i, b, g = self.i, A.montar_macro(self.vezes, self.eventos), (self.vezes, list(self.eventos))

        def pronto(_):
            self.guardada, self.estranha = g, False
            self.a.p.app.status_var.set(f"Macro {i + 1} guardada no teclado")
        self.a.fazer("Guardando a macro...", lambda t: t.por_macro(i, b), pronto)

    def _usar(self):
        for p in self.a.pode():
            self.a.soltar_par(p)
            self.a.novo["mapa0"][p] = A.macro(self.i, A.MODOS_MACRO.index(self.m_modo.get()))
        self.a.arrumar()

    def estilo(self, p):
        from .panel import CAMPO
        v = self.a.novo["mapa0"][p] if self.a.novo else 0
        return (VINHO, A.nome(v)) if v & 255 == 9 else (CAMPO, "")

    def arrumar(self):
        from .panel import CAMPO, DESTAQUE
        livre = bool(self.a.novo) and not self.a._ocupado
        muda = self.guardada != (self.vezes, self.eventos)
        self.m_qual.set(f"Macro {self.i + 1}")
        self.s_vezes.mostrar(self.vezes)
        texto = "   ".join(f"{'↓' if ap else '↑'} {A.TECLAS.get(k) or A.BOTOES[k]}  {ms} ms" for k, ap, ms in self.eventos)
        self.lista.configure(state="normal")
        self.lista.delete("1.0", "end")
        self.lista.insert("1.0", texto or ("Esta macro foi feita em outro programa. Gravar por cima apaga ela." if self.estranha else
                                           "Vazia. Aperte Gravar teclas e digite a sequência."))
        self.lista.see("end")
        self.lista.configure(state="disabled")
        self.b_gravar.configure(text="Parar" if self.gravando else "Gravar teclas", state="normal" if livre else "disabled",
                                fg_color="#E10A0A" if self.gravando else CAMPO)
        for b in (self.b_ultimo, self.b_limpar, self.m_tempo):
            b.configure(state="normal" if self.eventos and livre and not self.gravando else "disabled")
        for b in (self.b_mouse, self.m_qual):
            b.configure(state="normal" if livre and not self.gravando else "disabled")
        self.b_guardar.configure(state="normal" if muda and livre and not self.gravando else "disabled", fg_color=DESTAQUE if muda else CAMPO)
        self.b_usar.configure(state="normal" if self.a.pode() else "disabled")
        self.dica.configure(text="↓ aperta, ↑ solta, e o tempo é a espera até o próximo. Depois de guardar, escolha a tecla no desenho, "
                                 "ponha a macro nela e aperte Gravar. As macros valem para os 3 perfis.")


class Mais:
    """Opções gerais, calibração e volta ao padrão de fábrica."""
    ESTAVEL = ("Desligada", "25 ms", "50 ms", "75 ms", "100 ms", "125 ms")

    def __init__(self, a, pai):
        from .panel import FRACO, TEXTO
        self.a, p = a, a.p
        esq, dir_ = p.colunas(pai)
        c = p.cartao(esq, "Opções")
        self.menus = {}

        def linha(texto, valores, comando):
            l = ctk.CTkFrame(c, fg_color="transparent")
            l.pack(fill="x", padx=16, pady=(0, 6))
            ctk.CTkLabel(l, text=texto, font=p.f(), text_color=TEXTO).pack(side="left")
            m = self.menus[texto] = p.menu(l, valores, "-", comando, 130)
            m.pack(side="right")
        linha("Taxa de resposta", [f"{h} Hz" for h in T.TAXAS], self._taxa)
        linha("Estabilidade do rapid trigger", list(self.ESTAVEL), lambda v: self._opcao("estavel", self.ESTAVEL.index(v)))
        linha("Conjunto do Fn", ["Fn 1", "Fn 2"], lambda v: self._opcao("fn", int(v[-1]) - 1))
        self.sw_esbarrao = p.chave(c, "Evitar toques sem querer", False, lambda v: self._opcao("esbarrao", v))
        self.sw_esbarrao.pack(anchor="w", padx=16, pady=(2, 8))
        self.sw_setas = p.chave(c, "Trocar WASD com as setas", False, lambda v: self._opcao("setas", v))
        self.sw_setas.pack(anchor="w", padx=16, pady=(0, 12))
        c = p.cartao(dir_, "Manutenção")
        ctk.CTkLabel(c, text="Calibrar mede de novo o começo e o fim de cada tecla. Só é preciso se alguma estiver falhando "
                             "ou depois de trocar os switches.", font=p.f(12), text_color=FRACO, anchor="w", justify="left",
                     wraplength=430).pack(fill="x", padx=16, pady=(0, 6))
        self.b_calibrar = p.botao(c, "Calibrar as teclas", lambda: Calibrar(a), height=32)
        self.b_calibrar.pack(fill="x", padx=16, pady=(0, 10))
        self.b_fabrica = p.botao(c, "Voltar tudo ao padrão de fábrica", self._fabrica, height=32)
        self.b_fabrica.pack(fill="x", padx=16, pady=(0, 12))

    def abrir(self):
        pass

    def _taxa(self, texto):
        hz = int(texto.split()[0])
        self.a.fazer("Mudando a taxa...", lambda t: (t.por_taxa(hz), t.taxa())[1], lambda v: setattr(self.a, "taxa", v))

    def _opcao(self, nome, v):
        a = self.a
        if a.opcoes and nome == "fn" and not a.mudou():         # as teclas do Fn mudam junto: lê de novo
            a.reler("Mudando...", lambda t: t.por_opcao(nome, v))
        elif a.opcoes and nome != "fn":
            a.fazer("Mudando...", lambda t: t.por_opcao(nome, v), lambda o: setattr(a, "opcoes", o))
        a.arrumar()

    def _fabrica(self):
        a = self.a
        if not messagebox.askyesno("Padrão de fábrica", "Isto apaga do teclado os 3 perfis, as macros, os desenhos e as opções.\n\n"
                                   "Antes, uma cópia dos 3 perfis fica guardada na pasta copias-teclado.\n\nQuer continuar?",
                                   icon="warning", default="no", parent=a.p):
            return
        from .painel_teclas import PERFIS, salvar_copia
        pasta = os.path.join(ROOT, "copias-teclado", time.strftime("%Y-%m-%d %H-%M-%S"))
        aqui = a.perfil

        def antes(t):
            try:
                for i in range(PERFIS):
                    t.por_perfil(i)
                    salvar_copia(os.path.join(pasta, f"perfil {i + 1}.json"), t.ler())
            except Exception:
                t.por_perfil(aqui)
                raise
            t.restaurar()
        log.info("volta ao padrão de fábrica")
        a.secoes["Macros"].lida = None
        a.reler("Guardando a cópia e restaurando...", antes)

    def estilo(self, p):
        return self.a.secoes["Ajuste"].estilo(p)

    def arrumar(self):
        a, o = self.a, self.a.opcoes
        livre = bool(a.novo and o) and not a._ocupado
        for w in (*self.menus.values(), self.sw_esbarrao, self.sw_setas):
            w.configure(state="normal" if livre else "disabled")
        self.menus["Conjunto do Fn"].configure(state="normal" if livre and not a.mudou() else "disabled")
        for b in (self.b_calibrar, self.b_fabrica):
            b.configure(state="normal" if livre and not a.mudou() else "disabled")
        if o:
            self.menus["Taxa de resposta"].set(f"{a.taxa} Hz" if a.taxa else "-")
            self.menus["Estabilidade do rapid trigger"].set(self.ESTAVEL[o["estavel"]] if o["estavel"] < 6 else "-")
            self.menus["Conjunto do Fn"].set(f"Fn {o['fn'] + 1}")
            for sw, k in ((self.sw_esbarrao, "esbarrao"), (self.sw_setas, "setas")):
                sw.select() if o[k] else sw.deselect()


class Calibrar(ctk.CTkToplevel):
    """Passo a passo da calibração. Depois de começar, só fecha com todas as teclas medidas."""

    def __init__(self, a):
        from .panel import CARTAO, FRACO, TEXTO
        super().__init__(a.p, fg_color=CARTAO)
        self.a, self.c, self.andando, self.erro = a, T.Calibracao(), False, None
        p = a.p
        self.title("Calibrar as teclas")
        self.resizable(False, False)
        self.transient(p)
        self.texto = ctk.CTkLabel(self, text="Tire a mão do teclado: nenhuma tecla pode estar apertada.\n"
                                             "Depois de começar, você vai apertar todas as 83 teclas, uma por uma, até o fundo. "
                                             "Não dá para parar no meio.", font=p.f(14), text_color=TEXTO, wraplength=560, justify="left")
        self.texto.pack(padx=20, pady=(16, 10), anchor="w")
        self.foto = ctk.CTkLabel(self, text="")
        self.foto.pack(padx=20)
        l = ctk.CTkFrame(self, fg_color="transparent")
        l.pack(fill="x", padx=20, pady=14)
        self.b = p.botao(l, "Começar", self._comecar, principal=True, height=34, text_color_disabled=FRACO)
        self.b.pack(side="right")
        self.b_fechar = p.botao(l, "Cancelar", self._fechar, width=100, height=34)
        self.b_fechar.pack(side="right", padx=8)
        self.protocol("WM_DELETE_WINDOW", self._fechar)
        for ev in ("<KeyPress>", "<KeyRelease>"):
            self.bind(ev, lambda e: "break")
        self.geometry(f"+{p.winfo_rootx() + 60}+{p.winfo_rooty() + 60}")
        self._pintar()
        self.after(100, lambda: self.winfo_exists() and (self.lift(), self.focus_force(), self.grab_set()))

    def _pintar(self):
        from .panel import CAMPO
        self.foto.configure(image=desenhar(36, lambda p: ("#FFFFFF" if p in self.c.prontas else CAMPO, "")))

    def _fechar(self):
        if not self.andando:
            self.destroy()

    def _comecar(self):
        self.andando = True
        self.b.configure(state="disabled", text="Medindo...")
        self.b_fechar.configure(state="disabled")
        self.texto.configure(text="Espere um instante, sem encostar no teclado...")
        self.focus_force()
        self.acabou = False
        threading.Thread(target=self._trabalho, daemon=True).start()
        self._olhar(-1)

    def _trabalho(self):
        try:
            self.c.comecar()
            self.mediu = True
            while self.c.olhar() != set(T.NOMES):
                time.sleep(0.05)
            self.c.acabar()
            self.acabou = True
        except Exception as e:
            log.warning("calibração: %s", e)
            self.erro = e

    mediu = False

    def _olhar(self, antes):
        if not self.winfo_exists():
            return
        n = len(self.c.prontas)
        if self.erro or self.acabou:
            self.andando = False
            self.texto.configure(text=f"A calibração parou: {self.erro}. Tire e ponha o cabo do teclado e calibre de novo." if self.erro else
                                 "Pronto! Todas as teclas foram medidas.")
            self.b_fechar.configure(state="normal", text="Fechar")
            self.b.configure(text="Terminou")
        elif self.mediu and n != antes:
            self.texto.configure(text=f"Aperte cada tecla até o fundo e solte. As brancas já foram. Faltam {len(T.NOMES) - n}.")
        if n != antes:
            self._pintar()
        if self.andando:
            self.after(100, lambda: self._olhar(n))
