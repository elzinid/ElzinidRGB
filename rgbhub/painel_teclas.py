"""Periféricos > Teclado, abaixo das luzes: perfis e tudo que o teclado magnético guarda nele mesmo."""
import copy
import json
import logging
import os
import threading
from tkinter import Menu, filedialog

import customtkinter as ctk

from . import acoes_teclado as A, teclas as T
from .config import ROOT
from .desenho_teclado import desenhar, qual
from .painel_teclas_mais import Cores, Funcoes, Macros, Mais

log = logging.getLogger("rgbhub.teclas")
NOME = "Teclado Akko TAC75 HE"
PERFIS = 3
PASSO = {T.ACIONA: 0.05, T.RT_APERTA: 0.005, T.RT_SOLTA: 0.005, T.ZONA: 0.05, T.TOPO: 0.05, T.PONTO1: 0.05}
FAIXA = {T.ACIONA: (0.1, 3.3), T.RT_APERTA: (0.005, 1.0), T.RT_SOLTA: (0.005, 1.0), T.ZONA: (0.0, 1.5), T.TOPO: (0.0, 1.0),
         T.PONTO1: (0.1, 3.0)}
RT_NOVO = 0.1           # mm, quando a tecla nunca teve rapid trigger
PRONTOS = {"Conforto": (2.0, None), "Sensível": (0.5, None), "Jogo": (0.5, 0.5)}        # os do site: acionamento, rapid trigger
DE_FABRICA = {T.ACIONA: 2.0, T.SOLTA: 2.0, T.RT_APERTA: 0.3, T.RT_SOLTA: 0.3, T.PONTO1: 0.3, T.ZONA: 0.3}


def mm(v):
    s = f"{v:.3f}"
    return (s[:-1] if s.endswith("0") else s).replace(".", ",")


class AbaTeclas:
    """`p` é o Painel e `luz` a AbaTeclado. As mudanças nas teclas ficam só na tela até apertar Gravar."""

    def __init__(self, p, pai, luz, antiga=None):
        from .panel import CAMPO, FRACO
        self.p, self.luz = p, luz
        self.lido = self.novo = self.curso = self.opcoes = None
        self.u, self.perfil, self.sel, self._ocupado, self._desenhado, self._visivel = 0.005, 0, set(), False, None, False
        self._passo, self._indo = 0, None
        if antiga and antiga.mudou():           # a lista de aparelhos mudou no meio de uma edição
            self.lido, self.novo, self.u, self.perfil, self.opcoes = antiga.lido, antiga.novo, antiga.u, antiga.perfil, antiga.opcoes
        self.nomes = p.cfg.setdefault("perfis_teclado", [f"Perfil {i + 1}" for i in range(PERFIS)])
        self.pai = pai = ctk.CTkFrame(pai, fg_color="transparent")
        pai.pack(fill="x")
        c = p.cartao(pai, "Teclas")
        self.estado = ctk.CTkLabel(c, text="Lendo o teclado...", font=p.f(12), text_color=FRACO, height=20)
        self.estado.place(relx=1.0, x=-16, y=12, anchor="ne")
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(0, 10))
        self.b_opcoes = p.botao(l, "Opções do perfil  ▾", self._menu_perfil, width=150, height=30)
        self.b_opcoes.pack(side="right", padx=(8, 0))
        self.seg_perfil = luz._segmentos(l, self.nomes, self._perfil, altura=30)
        self.seg_perfil.pack(side="left", fill="x", expand=True)
        area = ctk.CTkFrame(c, fg_color="transparent")
        area.pack(pady=(0, 10))
        self.foto = ctk.CTkLabel(area, text="", cursor="hand2")
        self.foto.bind("<Button-1>", self._clique)
        self.lado = ctk.CTkFrame(area, fg_color="transparent")
        self.fim = ctk.CTkFrame(area, fg_color="transparent")
        self.atalhos = [p.botao(self.lado, texto, lambda q=quais: self._selecionar(q), width=84, height=28)
                        for texto, quais in (("WASD", T.WASD), ("Todas", T.NOMES), ("Nenhuma", ()))]
        self.sw_curso = p.chave(self.lado, "Ao vivo", False, self._ao_vivo)
        self.b_gravar = p.botao(self.fim, "Gravar", self._gravar, principal=True, width=84, height=32, text_color_disabled=FRACO)
        self.b_desfazer = p.botao(self.fim, "Desfazer", self._desfazer, width=84, height=28)
        self._arranjar()

        self.secoes = {"Ajuste": Ajuste, "Função": Funcoes, "Cores": Cores, "Macros": Macros, "Mais": Mais}
        self.seg = luz._segmentos(pai, list(self.secoes), self._secao, altura=32)
        self.seg.pack(fill="x", padx=10, pady=(0, 10))
        self.quadros = {}
        for n, classe in self.secoes.items():
            f = self.quadros[n] = ctk.CTkFrame(pai, fg_color="transparent")
            self.secoes[n] = classe(self, f)
        self.b_gravar.configure(fg_color=CAMPO)
        self._secao("Ajuste")
        self._vigiar()

    # ---------- estado ----------
    def mudou(self):
        return bool(self.lido) and not T.iguais(self.novo, self.lido)

    def pode(self):
        """As teclas escolhidas, se der para mexer nelas agora."""
        return sorted(self.sel) if self.novo and not self._ocupado else []

    def tipo(self, p):
        return self.novo[T.MODO][p] & 0x7F

    def por_tipo(self, p, tipo):
        self.novo[T.MODO][p] = self.novo[T.MODO][p] & T.RT | tipo

    def soltar_par(self, p):
        if self.tipo(p) == T.SNAP:
            for q in (self.novo[T.PAR][p], p):
                if q in T.NOMES:
                    self.por_tipo(q, T.NORMAL)
                    self.novo[T.PAR][q] = T.SEM_PAR

    def regua(self, pai, c, texto, mudar):
        """Uma linha com - e +; `mudar(valor em mm)`. Devolve a função que mostra o estado."""
        from .panel import CAMPO, DESTAQUE, FRACO, TEXTO
        l = ctk.CTkFrame(pai, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(0, 6))
        ctk.CTkLabel(l, text=texto, width=100, anchor="w", font=self.p.f(), text_color=TEXTO).pack(side="left")
        num = ctk.CTkLabel(l, text="-", width=66, anchor="e", font=self.p.f(), text_color=FRACO)
        num.pack(side="right")
        a, b = FAIXA[c]

        def por(v):
            mostrar.feito = None                # a pessoa mexeu na régua: mostra de novo o valor certo
            if self.pode():
                mudar(max(a, min(b, v)))
                self.arrumar()
        s = ctk.CTkSlider(l, width=80, from_=a, to=b, number_of_steps=round((b - a) / PASSO[c]), progress_color=DESTAQUE, button_color=TEXTO,
                          fg_color=CAMPO, button_hover_color="#FFFFFF", height=16, command=por)
        menos = self.p.botao(l, "-", lambda: por(s.get() - PASSO[c]), width=26, height=24)
        mais = self.p.botao(l, "+", lambda: por(s.get() + PASSO[c]), width=26, height=24)
        menos.pack(side="left")
        s.pack(side="left", fill="x", expand=True, padx=6)
        mais.pack(side="left")

        def mostrar(teclas):
            v = {self.novo[c][p] for p in teclas}
            if mostrar.feito == v:              # redesenhar tudo a cada clique pesava
                return
            if mostrar.feito is None or bool(mostrar.feito) != bool(v):
                for w in (s, menos, mais):
                    w.configure(state="normal" if v else "disabled")
                s.configure(progress_color=DESTAQUE if v else CAMPO)
            mostrar.feito = set(v)
            if v:
                s.set(min(v) * self.u)
            num.configure(text="vários" if len(v) > 1 else mm(v.pop() * self.u) + " mm" if v else "-")
        mostrar.feito = None
        return mostrar

    # ---------- conversa com o teclado ----------
    def fazer(self, texto, trabalho, pronto, rapido=False):
        """`trabalho(t)` fora da janela; `pronto(resultado)` de volta nela. `rapido`: nem apaga os botões."""
        if self._ocupado:
            return
        self._ocupado = True
        self.estado.configure(text=texto)
        if not rapido:
            self.arrumar()

        def worker():
            r = erro = None
            try:
                with T.Teclas() as t:
                    r = trabalho(t)
            except Exception as e:
                erro = e
                log.warning("%s %s", texto, e)
            self.p.app.ui_q.put(lambda: volta(r, erro))

        def volta(r, erro):
            self._ocupado, self._indo = False, None
            if not self.pai.winfo_exists():
                return
            self.estado.configure(text=f"Não deu certo: {erro}" if erro else "Conectado")
            if not erro:
                pronto(r)
            self.arrumar()
        threading.Thread(target=worker, daemon=True).start()

    def _vigiar(self):
        """A aba aparece e some junto com as páginas de fora, que não avisam as de dentro."""
        if not self.pai.winfo_exists():
            return self._parar_curso()
        v = bool(self.pai.winfo_viewable())
        if v != self._visivel:
            self._visivel = v
            if not v:
                self._sumiu()
            elif not self.mudou():              # sem mudanças pendentes: olha como o teclado está agora
                self.reler()
        self._passo = (self._passo + 1) % 7
        if v and self._passo == 0 and self.lido and not self._ocupado and not self.mudou():
            threading.Thread(target=self._perfil_mudou, daemon=True).start()
        self.pai.after(300, self._vigiar)

    def _perfil_mudou(self):
        """Fn+G, H e J trocam de perfil no próprio teclado."""
        try:
            with T.Teclas() as t:
                n = t.perfil_atual()
        except Exception:                       # tiraram o cabo
            return
        if n != self.perfil:
            self.p.app.ui_q.put(lambda: self.pai.winfo_exists() and n != self.perfil and not self.mudou() and self.reler())

    def reler(self, texto="Lendo o teclado...", antes=None, rapido=False):
        def trabalho(t):
            if antes:
                antes(t)
            return t.u, t.taxa(), t.opcoes(), t.ler(self.lido), t.perfil
        self.fazer(texto, trabalho, self._leu, rapido)

    def _leu(self, r):
        self.u, self.taxa, self.opcoes, self.lido, self.perfil = r
        self.novo = copy.deepcopy(self.lido)

    def _gravar(self):
        novo, lido, perfil = copy.deepcopy(self.novo), self.lido, self.perfil

        def pronto(_):
            self.lido = novo
            self.p.app.status_var.set("Teclas gravadas na memória do teclado")
            log.info("teclas gravadas no perfil %s", perfil + 1)
        self.fazer("Gravando...", lambda t: t.gravar(novo, lido, perfil), pronto)

    def _desfazer(self):
        self.novo = copy.deepcopy(self.lido)
        self.arrumar()

    # ---------- perfis ----------
    def _perfil(self, nome):
        n = self.nomes.index(nome)
        if n == self.perfil or self._ocupado or not self.novo or self.mudou():
            self.arrumar()
            if self.mudou():
                self.estado.configure(text="Grave ou desfaça antes de trocar de perfil")
            return
        self._indo = n                          # já aparece escolhido enquanto o teclado troca
        self.reler("Trocando de perfil...", lambda t: t.por_perfil(n), rapido=True)

    def _menu_perfil(self):
        m = novo_menu(self.p)
        m.add_command(label="Mudar o nome", command=self._renomear)
        for i, n in enumerate(self.nomes):
            if i != self.perfil:
                m.add_command(label=f"Copiar tudo de {n} para este", command=lambda i=i: self._copiar_de(i))
        m.add_command(label="Deixar este como veio de fábrica", command=self._zerar)
        m.add_separator()
        m.add_command(label="Guardar em um arquivo", command=self._exportar)
        m.add_command(label="Abrir de um arquivo", command=self._importar)
        abrir_menu(m, self.b_opcoes)

    def _renomear(self):
        d = ctk.CTkInputDialog(text=f"Nome novo para {self.nomes[self.perfil]}:", title="Perfil do teclado")
        nome = (d.get_input() or "").strip()[:16]
        if nome and nome not in self.nomes:
            self.nomes[self.perfil] = nome
            self.p.app.save()
            self.seg_perfil.configure(values=self.nomes)
            self.arrumar()

    def _receber(self, estado):
        """Traz a configuração de fora para a tela. O switch e o Fn são os mesmos nos 3 perfis: ficam como estão."""
        novo = {c: list(v) for c, v in estado.items()}
        novo[T.SWITCH], novo[T.FN] = list(self.novo[T.SWITCH]), list(self.novo[T.FN])
        T.conferir(novo, self.u)
        self.novo = novo
        self.p.app.status_var.set("Confira e aperte Gravar para passar para o teclado")

    def _copiar_de(self, i):
        aqui = self.perfil

        def trabalho(t):
            try:
                t.por_perfil(i)
                return t.ler()
            finally:
                t.por_perfil(aqui)
        self.fazer(f"Copiando de {self.nomes[i]}...", trabalho, self._receber)

    def _zerar(self):
        if not self.novo:
            return
        novo = copy.deepcopy(self.novo)
        for p in T.NOMES:
            for c in (*T.COLUNAS, *T.MAPAS):
                if c != T.SWITCH:
                    novo[c][p] = round(DE_FABRICA.get(c, 0) / self.u)
            novo[T.PAR][p], novo["mapa0"][p] = T.SEM_PAR, T.ORIGINAL[p]
        self._receber(novo)
        self.arrumar()

    def _exportar(self):
        if not self.novo:
            return
        onde = filedialog.asksaveasfilename(parent=self.p, title="Guardar o perfil", defaultextension=".json", initialdir=ROOT,
                                            initialfile=f"{self.nomes[self.perfil]}.json", filetypes=[("Perfil do teclado", "*.json")])
        if onde:
            try:
                salvar_copia(onde, self.novo)
                self.p.app.status_var.set(f"Perfil guardado em {os.path.basename(onde)}")
            except OSError as e:
                self.estado.configure(text=f"Não deu certo: {e}")

    def _importar(self):
        onde = filedialog.askopenfilename(parent=self.p, title="Abrir perfil", initialdir=ROOT, filetypes=[("Perfil do teclado", "*.json")])
        if onde and self.novo:
            try:
                self._receber(abrir_copia(onde))
            except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as e:
                log.warning("arquivo de perfil: %s", e)
                self.estado.configure(text="Esse arquivo não é um perfil deste teclado")
            self.arrumar()

    # ---------- curso ao vivo ----------
    def _ao_vivo(self, v):
        if not v:
            return self._sumiu()

        def worker():
            try:
                c = T.Curso()
            except Exception as e:
                log.warning("curso: %s", e)
                c = None
            self.p.app.ui_q.put(lambda: pronto(c))

        def pronto(c):
            if c and (not self.pai.winfo_exists() or not self.sw_curso.get() or self.curso):
                return self._fechar_curso(c)
            self.curso = c or self.curso
            if self.curso:
                self._quadro()
            else:
                self.sw_curso.deselect()
        threading.Thread(target=worker, daemon=True).start()

    @staticmethod
    def _fechar_curso(c):
        def worker():
            try:
                c.fechar()
            except Exception as e:
                log.warning("curso: %s", e)
        threading.Thread(target=worker, daemon=True).start()

    def _parar_curso(self):
        c, self.curso = self.curso, None
        if c:
            self._fechar_curso(c)

    def _sumiu(self):
        self._parar_curso()
        self.sw_curso.deselect()
        self.desenhar()

    def _quadro(self):
        if self.curso and self.pai.winfo_exists():
            self.desenhar()
            self.pai.after(50, self._quadro)

    # ---------- escolhas ----------
    def _selecionar(self, quais):
        self.sel = set(quais)
        self.arrumar()

    def _clique(self, e):
        p = qual(self.foto, e, self.tecla)
        if p is not None:
            self.sel ^= {p}
            self.arrumar()

    def _secao(self, nome):
        self.seg.set(nome)
        for f in self.quadros.values():
            f.pack_forget()
        self.quadros[nome].pack(fill="x")
        self.atual = self.secoes[nome]
        self.atual.abrir()
        self.arrumar()

    # ---------- desenho ----------
    def _arranjar(self):
        """Botões ao lado do teclado na janela larga; embaixo dele na estreita."""
        largo = self.p.largo
        self.tecla = 36 if largo else 28
        for w in (self.foto, self.lado, self.fim, *self.atalhos, self.sw_curso, self.b_gravar, self.b_desfazer):
            w.pack_forget()
        self.foto.pack(side="left" if largo else "top")
        for w in (self.lado, self.fim):
            w.pack(side="left" if largo else "top", padx=(16 if largo else 0, 0), pady=(0 if largo else 6, 0), anchor="n" if largo else "center")
        for w in (*self.atalhos, self.sw_curso, self.b_gravar, self.b_desfazer):
            w.pack(side="top" if largo else "left", padx=3, pady=4 if largo else 0, fill="x")

    def tamanho(self):
        self._arranjar()
        self._desenhado = None
        self.desenhar()

    def desenhar(self):
        vivo = dict(self.curso.agora) if self.curso else {}
        estilos = {p: self.atual.estilo(p) for p in T.NOMES}
        retrato = self.tecla, frozenset(self.sel), tuple(sorted(vivo.items())), tuple(estilos.values())
        if retrato != self._desenhado:
            self._desenhado = retrato
            self.foto.configure(image=desenhar(self.tecla, estilos.get, vivo, self.sel))

    def arrumar(self):
        from .panel import CAMPO, DESTAQUE
        muda, livre = self.mudou(), not self._ocupado
        for b in (self.b_gravar, self.b_desfazer):
            b.configure(state="normal" if muda and livre else "disabled")
        self.b_gravar.configure(fg_color=DESTAQUE if muda else CAMPO)
        self.b_opcoes.configure(state="normal" if self.novo and livre else "disabled")
        n = self.perfil if self._indo is None else self._indo
        self.seg_perfil.set(self.nomes[n] if n < PERFIS else "")
        if muda and livre:
            self.estado.configure(text="Falta gravar")
        elif livre and self.estado.cget("text").startswith(("Falta gravar", "Grave ou")):
            self.estado.configure(text="Conectado")
        self.atual.arrumar()
        self.desenhar()


class Ajuste:
    """Acionamento, rapid trigger, zonas mortas, snap tap e tipo de switch."""

    def __init__(self, a, pai):
        from .panel import FRACO, TEXTO
        self.a = a
        p = a.p
        esq, dir_ = p.colunas(pai)
        c = p.cartao(esq, "Curso da tecla")
        self.reguas = {T.ACIONA: a.regua(c, T.ACIONA, "Acionamento", self._aciona)}
        self.sw_rt = p.chave(c, "Rapid trigger", False, self._rt)
        self.sw_rt.pack(anchor="w", padx=16, pady=(2, 6))
        for k, texto in ((T.RT_APERTA, "Ao apertar"), (T.RT_SOLTA, "Ao soltar"), (T.ZONA, "Zona morta"), (T.TOPO, "Morta no topo")):
            self.reguas[k] = a.regua(c, k, texto, lambda v, k=k: self._por(k, v))

        c = p.cartao(dir_, "Jeitos prontos e snap tap")
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(0, 8))
        self.prontos = [p.botao(l, n, lambda n=n: self._pronto(n), width=90, height=30) for n in PRONTOS]
        for b in self.prontos:
            b.pack(side="left", fill="x", expand=True, padx=(0, 6))
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=16, pady=(0, 8))
        self.b_snap = p.botao(l, "Ligar snap tap", self._snap, width=150, height=30)
        self.b_snap.pack(side="left")
        ctk.CTkLabel(l, text="Switch", font=p.f(), text_color=TEXTO).pack(side="left", padx=(16, 8))
        self.m_switch = p.menu(l, list(T.SWITCHES.values()), "-", self._switch, 150)
        self.m_switch.pack(side="left")
        self.dica = ctk.CTkLabel(c, text="", font=p.f(12), text_color=FRACO, anchor="w", justify="left", wraplength=430)
        self.dica.pack(fill="x", padx=16, pady=(0, 10))

    def abrir(self):
        pass

    def _por(self, c, v):
        for p in self.a.pode():
            self.a.novo[c][p] = round(v / self.a.u)

    def _aciona(self, v):
        self._por(T.ACIONA, v)
        self._por(T.SOLTA, v)

    def _rt(self, v):
        n = self.a.novo
        for p in self.a.pode():
            n[T.MODO][p] = n[T.MODO][p] & 0x7F | (T.RT if v else 0)
            for c in (T.RT_APERTA, T.RT_SOLTA):
                if v and not n[c][p]:
                    n[c][p] = round(RT_NOVO / self.a.u)
        self.a.arrumar()

    def _pronto(self, nome):
        aciona, rt = PRONTOS[nome]
        self._aciona(aciona)
        for c in (T.RT_APERTA, T.RT_SOLTA) if rt else ():
            self._por(c, rt)
        self._rt(bool(rt))

    def _switch(self, nome):
        self._por(T.SWITCH, next(k for k, v in T.SWITCHES.items() if v == nome) * self.a.u)
        self.a.arrumar()

    def _snap(self):
        a, sel = self.a, self.a.pode()
        if any(a.tipo(p) == T.SNAP for p in sel):
            for p in sel:
                a.soltar_par(p)
        elif len(sel) == 2:
            for p, q in (sel, sel[::-1]):
                a.por_tipo(p, T.SNAP)
                a.novo[T.PAR][p] = q
        a.arrumar()

    def estilo(self, p):
        from .desenho_teclado import CINZA, VINHO
        from .panel import CAMPO
        n = self.a.novo
        if not n:
            return CAMPO, ""
        return (CINZA if self.a.tipo(p) == T.SNAP else VINHO if n[T.MODO][p] & T.RT else CAMPO), mm(n[T.ACIONA][p] * self.a.u)

    def arrumar(self):
        a, sel = self.a, self.a.pode()
        n = a.novo
        rt = bool(sel) and all(n[T.MODO][p] & T.RT for p in sel)
        for c, mostrar in self.reguas.items():
            mostrar(sel if rt or c not in (T.RT_APERTA, T.RT_SOLTA) else [])
        for w in (self.sw_rt, self.m_switch, *self.prontos):
            w.configure(state="normal" if sel else "disabled")
        self.sw_rt.select() if rt else self.sw_rt.deselect()
        s = {T.SWITCHES.get(n[T.SWITCH][p], T.SWITCHES[0]) for p in sel}
        self.m_switch.set("vários" if len(s) > 1 else s.pop() if s else "-")
        snap = any(a.tipo(p) == T.SNAP for p in sel)
        self.b_snap.configure(text="Desligar snap tap" if snap else "Ligar snap tap", state="normal" if snap or (
            len(sel) == 2 and all(a.tipo(p) == T.NORMAL for p in sel)) else "disabled")
        self.dica.configure(text=
                            "Clique nas teclas que quer ajustar. Vermelhas: rapid trigger. Cinza: snap tap." if not a.sel else
                            "Snap tap: a última das duas apertada vale. O CS2 expulsa quem usa em servidor oficial." if snap or len(sel) == 2 else
                            "Zona morta é onde o rapid trigger não age: no fim e no topo do curso. Snap tap: escolha 2 teclas. "
                            "O tipo de switch vale para os 3 perfis.")


# ---------- peças ----------
def novo_menu(p, dentro=None):
    from .panel import BORDA, CAMPO, TEXTO
    return Menu(dentro or p, tearoff=0, bg=CAMPO, fg=TEXTO, activebackground=BORDA, activeforeground=TEXTO, bd=0, relief="flat",
                font=("Segoe UI", round(10 * max(1, p.escala))))


def abrir_menu(m, botao):
    m.tk_popup(botao.winfo_rootx(), botao.winfo_rooty() + botao.winfo_height())
    m.grab_release()


def salvar_copia(onde, estado):
    os.makedirs(os.path.dirname(os.path.abspath(onde)), exist_ok=True)
    with open(onde, "w", encoding="utf-8") as f:
        json.dump({"teclado": T.MODELO, "estado": {str(c): v for c, v in estado.items()}}, f)


def abrir_copia(onde):
    with open(onde, encoding="utf-8") as f:
        d = json.load(f)
    if d["teclado"] != T.MODELO:
        raise ValueError("perfil de outro teclado")
    e = {int(c) if c.isdigit() else c: v for c, v in d["estado"].items()}
    if set(e) != {*T.COLUNAS, *T.MAPAS, T.FN} or not all(
            isinstance(v, int) and 0 <= v < 256 ** T.tamanho(c) for c in e for v in e[c]):
        raise ValueError("arquivo incompleto")
    if not all(A.aceita(e[c][p]) for c in (*T.MAPAS, T.FN) for p in T.NOMES):
        raise ValueError("função desconhecida")
    return e
