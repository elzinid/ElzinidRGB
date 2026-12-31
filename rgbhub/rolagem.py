"""Página que rola lisa. A do CTk anda 20 pontos por giro e mexe a tela a cada aviso da rodinha: girando
rápido, o Windows arrasta partes que ainda não foram desenhadas e a imagem borra. Aqui a página tem imagem
própria (janela em camada): rolar só muda essa imagem de lugar, sem redesenhar os botões."""
import ctypes
import tkinter

import customtkinter as ctk

GIRO = 110                  # pontos por giro da rodinha
QUADRO = 8                  # ms de folga entre um passo e outro, para a tela se desenhar
_REFAZER = 0x1 | 0x80       # RDW_INVALIDATE | RDW_ALLCHILDREN
_ESTILO, _CAMADA = -20, 0x80000     # GWL_EXSTYLE, WS_EX_LAYERED


def em_camada(janela):
    """Dá imagem própria à janela. False se o Windows não deixar (aí fica como era)."""
    u, h = ctypes.windll.user32, ctypes.c_void_p(janela.winfo_id())
    antes = u.GetWindowLongW(h, _ESTILO)
    u.SetWindowLongW(h, _ESTILO, antes | _CAMADA)
    if u.SetLayeredWindowAttributes(h, 0, ctypes.c_ubyte(255), 2):
        return True
    u.SetWindowLongW(h, _ESTILO, antes)
    return False


class Rolagem(ctk.CTkScrollableFrame):
    def __init__(self, pai, **kw):
        from .panel import BORDA, FRACO
        self._alvo = self._andando = None
        super().__init__(pai, fg_color="transparent", scrollbar_button_color=BORDA, scrollbar_button_hover_color=FRACO, **kw)
        self._scrollbar.configure(command=self._barra)
        self.camada = em_camada(self)

    def _limite(self):
        return max(0, self.winfo_height() - self._parent_canvas.winfo_height())

    def _ir(self, y):
        """Só anota aonde ir. Quem mexe na tela é `_passo`, uma vez por quadro."""
        self._alvo = max(0, min(self._limite(), y))
        if self._andando is None:
            self._andando = self.after(1, self._passo)

    def _mouse_wheel_all(self, e):
        w = e.widget
        if isinstance(w, str) or isinstance(w, tkinter.Text) and w.yview() != (0.0, 1.0):
            return                              # menu aberto, ou uma lista que rola sozinha
        if self.winfo_exists() and self.check_if_master_is_canvas(w) and self._limite():
            de = self._parent_canvas.canvasy(0) if self._andando is None else self._alvo
            self._ir(de - e.delta / 120 * self._apply_widget_scaling(GIRO))

    def _barra(self, acao, n, *_):
        if acao == "moveto":
            self._ir(float(n) * self.winfo_height())
        else:
            self._ir(self._parent_canvas.canvasy(0) + float(n))

    def _passo(self):
        self._andando = None
        if not self.winfo_exists():
            return
        y = self._parent_canvas.canvasy(0)
        self._alvo = min(self._alvo, self._limite())
        falta = self._alvo - y
        if abs(falta) >= 1:
            anda = falta * 0.3
            anda = round(anda) if abs(anda) >= 1 else (1 if falta > 0 else -1)
            self._parent_canvas.yview("scroll", anda, "units")      # 1 unidade = 1 pixel
            if self._parent_canvas.canvasy(0) != y:
                # só depois que o Tk terminar de desenhar este quadro
                self._andando = self.after_idle(self._agendar)
                return
        if not self.camada:
            ctypes.windll.user32.RedrawWindow(ctypes.c_void_p(self._parent_canvas.winfo_id()), None, None, _REFAZER)

    def _agendar(self):
        self._andando = self.after(QUADRO, self._passo)
