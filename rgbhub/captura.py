"""Miniatura do monitor principal, para a luz que acompanha a tela.

Usa a Desktop Duplication do Windows (a mesma do OBS), sem biblioteca extra. A placa de vídeo
reduz o quadro (mipmaps) e só a miniatura, de uns 80 x 45 pontos, vem para a memória.
"""
import ctypes as C
import threading
import time
import uuid
from ctypes import wintypes as W

import numpy as np

LARGURA_ALVO = 80
ESGOTOU, PERDEU = 0x887A0027, 0x887A0026
BGRA, RGBA, DEZ_BITS, MEIO = 87, 28, 24, 10         # formatos em que o Windows entrega a tela
BYTES = {BGRA: 4, RGBA: 4, DEZ_BITS: 4, MEIO: 8}


class ErroCaptura(RuntimeError):
    pass


def _guid(s):
    return (C.c_byte * 16).from_buffer_copy(uuid.UUID(s).bytes_le)


FABRICA = _guid("770aae78-f26f-4dba-a829-253c83d1b387")
SAIDA1 = _guid("00cddea8-939b-4b83-a340-a685226666cc")
TEXTURA = _guid("6f15aaf2-d208-4e89-9ab4-489535d34f9c")


class DescSaida(C.Structure):
    _fields_ = [("nome", W.WCHAR * 32), ("area", W.RECT), ("ligada", W.BOOL), ("giro", C.c_uint), ("monitor", C.c_void_p)]


class DescTextura(C.Structure):
    _fields_ = [(n, C.c_uint) for n in ("larg", "alt", "niveis", "camadas", "formato", "amostras", "qualidade",
                                        "uso", "ligacao", "cpu", "extras")]


class InfoQuadro(C.Structure):
    _fields_ = [("apresentado", C.c_longlong), ("mouse", C.c_longlong), ("acumulados", C.c_uint), ("juntou", W.BOOL),
                ("protegido", W.BOOL), ("mx", C.c_long), ("my", C.c_long), ("visivel", W.BOOL),
                ("metadados", C.c_uint), ("forma", C.c_uint)]


class Mapa(C.Structure):
    _fields_ = [("dados", C.c_void_p), ("passo", C.c_uint), ("fatia", C.c_uint)]


def _chamar(obj, i, *args, tipos=(), ret=C.c_long):
    """Função i da tabela de um objeto COM."""
    tabela = C.cast(obj, C.POINTER(C.POINTER(C.c_void_p))).contents
    return C.WINFUNCTYPE(ret, C.c_void_p, *tipos)(tabela[i])(obj, *args)


def _certo(hr, onde):
    if hr < 0:
        raise ErroCaptura(f"{onde}: 0x{hr & 0xFFFFFFFF:08X}")


P, U = C.c_void_p, C.c_uint


class Captura:
    def __init__(self):
        self._objs, self._ultimo = [], None
        try:
            self._abrir()
        except Exception:
            self.fechar()
            raise

    def _guardar(self, p):
        self._objs.append(p)
        return p

    def _soltar(self, p):
        if p:
            _chamar(p, 2, ret=C.c_ulong)

    def _saida_principal(self):
        fab = P()
        _certo(C.windll.dxgi.CreateDXGIFactory1(C.byref(FABRICA), C.byref(fab)), "DXGI")
        self._guardar(fab)
        a = 0
        while True:
            ad = P()
            if _chamar(fab, 12, a, C.byref(ad), tipos=(U, P)) < 0:
                raise ErroCaptura("monitor principal não encontrado")
            self._guardar(ad)
            s = 0
            while True:
                sai = P()
                if _chamar(ad, 7, s, C.byref(sai), tipos=(U, P)) < 0:
                    break
                self._guardar(sai)
                d = DescSaida()
                _chamar(sai, 7, C.byref(d), tipos=(P,))
                if d.ligada and d.area.left == 0 and d.area.top == 0:       # o principal fica na origem
                    return ad, sai, d
                s += 1
            a += 1

    def _textura(self, **kw):
        d = DescTextura(camadas=1, formato=self.formato, amostras=1, **kw)
        t = P()
        _certo(_chamar(self.disp, 5, C.byref(d), None, C.byref(t), tipos=(P, P, P)), "textura")
        return self._guardar(t)

    def _abrir(self):
        ad, sai, d = self._saida_principal()
        self.giro = d.giro
        self.disp, self.ctx = P(), P()
        # 0 = tipo desconhecido (a placa já foi escolhida); 0x20 = aceitar BGRA; 7 = versão do SDK
        _certo(C.windll.d3d11.D3D11CreateDevice(ad, 0, None, 0x20, None, 0, 7, C.byref(self.disp), None,
                                                C.byref(self.ctx)), "Direct3D")
        self._guardar(self.disp)
        self._guardar(self.ctx)
        s1 = P()
        _certo(_chamar(sai, 0, C.byref(SAIDA1), C.byref(s1), tipos=(P, P)), "saída de vídeo")
        self._guardar(s1)
        self.dup = P()
        _certo(_chamar(s1, 22, self.disp, C.byref(self.dup), tipos=(P, P)), "captura da tela")
        self._guardar(self.dup)
        self.grande, self._fixos = None, len(self._objs)

    def _preparar(self, tex):
        """Texturas do tamanho do quadro: uma com as reduções e outra, pequena, legível pela CPU."""
        d = DescTextura()
        _chamar(tex, 10, C.byref(d), tipos=(P,), ret=None)
        if self.grande is not None and (d.larg, d.alt, d.formato) == self.medida:
            return
        if d.formato not in BYTES:
            raise ErroCaptura(f"formato de tela {d.formato} não suportado")
        while len(self._objs) > self._fixos:            # o formato pode mudar no meio do caminho
            self._soltar(self._objs.pop())
        self.grande = None
        self.medida, self.formato = (d.larg, d.alt, d.formato), d.formato
        self.nivel = 0
        while (max(d.larg, d.alt) >> (self.nivel + 1)) >= LARGURA_ALVO:
            self.nivel += 1
        self.lw, self.lh = max(1, d.larg >> self.nivel), max(1, d.alt >> self.nivel)
        self.grande = self._textura(larg=d.larg, alt=d.alt, niveis=self.nivel + 1, ligacao=0x28, extras=1)
        self.pequena = self._textura(larg=self.lw, alt=self.lh, niveis=1, uso=3, cpu=0x20000)
        self.visao = P()
        _certo(_chamar(self.disp, 7, self.grande, None, C.byref(self.visao), tipos=(P, P, P)), "redução")
        self._guardar(self.visao)

    def ler(self, espera=100):
        """Miniatura (altura, largura, 3) em RGB, 0 a 255. Tela parada: repete a última (None se não houve)."""
        info, rec = InfoQuadro(), P()
        hr = _chamar(self.dup, 8, espera, C.byref(info), C.byref(rec), tipos=(U, P, P)) & 0xFFFFFFFF
        if hr == ESGOTOU:
            return self._ultimo
        if hr & 0x80000000:
            raise ErroCaptura("a tela mudou" if hr == PERDEU else f"captura: 0x{hr:08X}")
        tex = P()
        try:
            if not info.apresentado and self._ultimo is not None:
                return self._ultimo                     # só o mouse andou
            _certo(_chamar(rec, 0, C.byref(TEXTURA), C.byref(tex), tipos=(P, P)), "quadro")
            self._preparar(tex)
            c = self.ctx
            _chamar(c, 46, self.grande, 0, 0, 0, 0, tex, 0, None, tipos=(P, U, U, U, U, P, U, P), ret=None)
            _chamar(c, 54, self.visao, tipos=(P,), ret=None)
            _chamar(c, 46, self.pequena, 0, 0, 0, 0, self.grande, self.nivel, None,
                    tipos=(P, U, U, U, U, P, U, P), ret=None)
        finally:
            self._soltar(tex)
            self._soltar(rec)
            _chamar(self.dup, 14)
        m = Mapa()
        _certo(_chamar(c, 14, self.pequena, 0, 1, 0, C.byref(m), tipos=(P, U, U, U, P)), "leitura")
        try:
            b = np.frombuffer(C.string_at(m.dados, m.passo * self.lh), np.uint8).reshape(self.lh, m.passo)
        finally:
            _chamar(c, 15, self.pequena, 0, tipos=(P, U), ret=None)
        q = self._em_rgb(b[:, :self.lw * BYTES[self.formato]])
        self._ultimo = np.rot90(q, {2: 3, 3: 2, 4: 1}.get(self.giro, 0))     # monitor em pé: o quadro vem deitado
        return self._ultimo

    def _em_rgb(self, b):
        forma = (self.lh, self.lw, 4)
        if self.formato == BGRA:
            return b.reshape(forma)[:, :, 2::-1]
        if self.formato == RGBA:
            return b.reshape(forma)[:, :, :3]
        if self.formato == DEZ_BITS:
            v = np.ascontiguousarray(b).view(np.uint32)
            return np.stack([(v >> k & 1023) >> 2 for k in (0, 10, 20)], axis=2).astype(np.uint8)
        v = np.ascontiguousarray(b).view(np.float16).reshape(forma)[:, :, :3].astype(np.float32)
        return (np.clip(np.nan_to_num(v), 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)       # luz linear

    def fechar(self):
        while self._objs:
            self._soltar(self._objs.pop())


class Compartilhada:
    """O Windows só deixa o programa capturar a tela uma vez: a barra do monitor e o controle dividem esta."""
    _trava, _cap, _usos, _quando, _q = threading.Lock(), None, 0, 0.0, None

    def __init__(self):
        with Compartilhada._trava:
            Compartilhada._usos += 1
        self._aberta = True

    def ler(self, espera=100):
        K = Compartilhada
        with K._trava:
            if K._cap is not None and time.monotonic() - K._quando < 0.02:
                return K._q                             # o outro acabou de ler
            try:
                if K._cap is None:
                    K._cap = Captura()
                K._q = K._cap.ler(espera)
            except Exception:
                K._largar()
                raise
            K._quando = time.monotonic()
            return K._q

    @classmethod
    def _largar(cls):
        cap, cls._cap, cls._q = cls._cap, None, None
        if cap is not None:
            cap.fechar()

    def fechar(self):
        if self._aberta:
            self._aberta = False
            with Compartilhada._trava:
                Compartilhada._usos -= 1
                if not Compartilhada._usos:
                    Compartilhada._largar()
