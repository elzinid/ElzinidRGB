"""Volume do que está tocando e temperatura da placa de vídeo, direto do Windows, sem biblioteca extra."""
import ctypes as C
import time

from .captura import _chamar, _guid

P, U = C.c_void_p, C.c_uint
ENUMERADOR = _guid("bcde0395-e52f-467c-8e3d-c4579291692e")
IENUMERADOR = _guid("a95664d2-9614-4f35-a746-de8db63617e6")
MEDIDOR = _guid("c02216f6-8c67-4b5b-9d00-d008e73e0064")
TROCOU = 3.0            # segundos: confere se a pessoa mudou a saída de som


class Som:
    """Pico do volume na saída padrão. Não grava nem escuta nada: é o mesmo medidor da barrinha do Windows."""

    def __init__(self):
        C.windll.ole32.CoInitializeEx(None, 0)
        self._med, self._quando, self._teto, self.nivel = None, 0.0, 0.05, 0.0

    def _abrir(self):
        self.fechar()
        objs, saida = [], P()
        try:
            e, d = P(), P()
            if C.windll.ole32.CoCreateInstance(C.byref(ENUMERADOR), None, 23, C.byref(IENUMERADOR), C.byref(e)) < 0:
                raise OSError("o som do Windows não respondeu")
            objs.append(e)
            if _chamar(e, 4, 0, 0, C.byref(d), tipos=(U, U, P)) < 0:
                raise OSError("nenhuma saída de som no PC")
            objs.append(d)
            if _chamar(d, 3, C.byref(MEDIDOR), 23, None, C.byref(saida), tipos=(P, U, P, P)) < 0:
                raise OSError("esta saída de som não informa o volume")
        finally:
            for o in reversed(objs):
                _chamar(o, 2, ret=C.c_ulong)
        self._med, self._quando = saida, time.monotonic()

    def ler(self, dt):
        """0 a 1. Sobe na hora e desce devagar; aprende sozinho o que é alto, com qualquer volume."""
        if self._med is None or time.monotonic() - self._quando > TROCOU:
            self._abrir()
        v = C.c_float()
        if _chamar(self._med, 3, C.byref(v), tipos=(P,)) < 0:
            self.fechar()
            return self.nivel
        self._teto = max(v.value, 0.02, self._teto * 0.97 ** dt)
        alvo = (v.value / self._teto) ** 2 if v.value > 0.001 else 0.0      # ao quadrado, a batida se destaca
        self.nivel = max(alvo, self.nivel * 0.02 ** dt)
        return self.nivel

    def fechar(self):
        if self._med is not None:
            _chamar(self._med, 2, ret=C.c_ulong)
            self._med = None


class Placa:
    """Temperatura da placa NVIDIA. A do processador exigiria um driver com acesso total ao PC."""

    def __init__(self):
        self._h = P()
        try:
            self._n = C.WinDLL("nvml.dll")
        except OSError:
            raise OSError("a temperatura só funciona com placa NVIDIA") from None
        if self._n.nvmlInit_v2() or self._n.nvmlDeviceGetHandleByIndex_v2(0, C.byref(self._h)):
            raise OSError("a placa de vídeo não informou a temperatura")

    def ler(self):
        t = U()
        if self._n.nvmlDeviceGetTemperature(self._h, 0, C.byref(t)):
            raise OSError("a placa de vídeo não informou a temperatura")
        return t.value

    def fechar(self):
        self._n.nvmlShutdown()
