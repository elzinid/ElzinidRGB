"""Webcam pelo USB: os controles comuns do Windows (servem em quase toda webcam) e os extras da Anker C200.

Não liga a imagem nem impede outro programa de usar a câmera. Os extras são os mesmos comandos que o AnkerWork
manda: controle 0x10 = ângulo de visão, 0x11 = espelhar, 0x12 = antitremulação da luz (0 ou 60 Hz),
0x13 = HDR.
"""
import ctypes as C
import logging
import subprocess
import threading
import time
import uuid
from ctypes import wintypes as W

log = logging.getLogger("rgbhub.webcam")
P = C.c_void_p
AUTO, MANUAL = 1, 2
# nome -> (interface, número); 0 = imagem, 1 = lente
CONTROLES = {"brilho": (0, 0), "contraste": (0, 1), "saturacao": (0, 3), "nitidez": (0, 4), "branco": (0, 7),
             "pan": (1, 0), "tilt": (1, 1), "zoom": (1, 3), "exposicao": (1, 4), "foco": (1, 6)}
_IMAGEM, _LENTE = "C6E13360-30AC-11d0-A18C-00A0C9118956", "C6E13370-30AC-11d0-A18C-00A0C9118956"
ANKER = "vid_291a&pid_3369"
_EXTRA = "41769ea2-04de-e347-8b2b-f4341aff003b"
ANGULOS = (65, 78, 95)


def _g(s):
    return (C.c_byte * 16).from_buffer_copy(uuid.UUID(s).bytes_le)


def _chama(p, i, tipos, *a):
    f = C.cast(C.cast(p, C.POINTER(P))[0], C.POINTER(P))[i]
    return C.WINFUNCTYPE(C.c_long, P, *tipos)(f)(p, *a)


class _Variante(C.Structure):
    _fields_ = [("tipo", C.c_ushort), ("r", C.c_ushort * 3), ("texto", P), ("x", P)]


class Webcam:
    """Use com `with`, tudo na mesma thread. OSError se não houver webcam ligada por USB."""

    def __enter__(self):
        self._ole, self._soltar = C.OleDLL("ole32"), []
        self._ole.CoInitializeEx(None, 0)
        try:
            self._abrir()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        for p in reversed(self._soltar):
            _chama(p, 2, ())
        self._soltar = []
        self._ole.CoUninitialize()

    def _guarda(self, p):
        self._soltar.append(p)
        return p

    def _pede(self, p, g):
        r = P()
        return self._guarda(r) if _chama(p, 0, (P, P), _g(g), C.byref(r)) == 0 else None

    def _texto(self, saco, nome):
        v = _Variante()
        if _chama(saco, 3, (C.c_wchar_p, P, P), nome, C.byref(v), None):
            return ""
        t = C.wstring_at(v.texto) if v.tipo == 8 and v.texto else ""
        C.windll.oleaut32.VariantClear(C.byref(v))
        return t

    def _abrir(self):
        fab, lista = P(), P()
        self._ole.CoCreateInstance(_g("62BE5D10-60EB-11d0-BD3B-00A0C911CE86"), None, 1,
                                   _g("29840822-5B84-11D0-BD3B-00A0C911CE86"), C.byref(fab))
        self._guarda(fab)
        if _chama(fab, 3, (P, P, W.DWORD), _g("860BB310-5D01-11d0-BD3B-00A0C911CE86"), C.byref(lista), 0):
            raise OSError("nenhuma webcam ligada")
        self._guarda(lista)
        melhor = None
        while True:
            m, saco = P(), P()
            if _chama(lista, 3, (C.c_ulong, P, P), 1, C.byref(m), None):
                break
            self._guarda(m)
            if _chama(m, 9, (P, P, P, P), None, None, _g("55272A00-42CB-11CE-8135-00AA004BB851"), C.byref(saco)):
                continue
            self._guarda(saco)
            onde = self._texto(saco, "DevicePath").lower()          # as câmeras virtuais não têm
            if "usb#" in onde and (melhor is None or ANKER in onde):
                melhor = m, self._texto(saco, "FriendlyName"), ANKER in onde
        if melhor is None:
            raise OSError("nenhuma webcam ligada")
        m, self.nome, self.anker = melhor
        f = P()
        if _chama(m, 8, (P, P, P, P), None, None, _g("56A86895-0AD4-11CE-B03A-0020AF0BA770"), C.byref(f)):
            raise OSError("a webcam não respondeu")
        self._guarda(f)
        self._i = self._pede(f, _IMAGEM), self._pede(f, _LENTE)
        self._ks = self._pede(f, "28F54685-06FD-11D2-B27A-00A0C9223196") if self.anker else None
        self._no = self._achar_no(f) if self._ks else None

    # ---------- controles comuns ----------
    def ler(self):
        """{nome: {"min", "max", "passo", "padrao", "auto_existe", "valor", "auto"}} do que a webcam tiver."""
        r = {}
        for nome, (i, n) in CONTROLES.items():
            v, a, modo = [C.c_long() for _ in range(5)], C.c_long(), C.c_long()
            p = self._i[i]
            if p and not _chama(p, 3, (C.c_long,) + (P,) * 5, n, *map(C.byref, v)) and \
                    not _chama(p, 5, (C.c_long, P, P), n, C.byref(a), C.byref(modo)):
                r[nome] = {"min": v[0].value, "max": v[1].value, "passo": v[2].value or 1, "padrao": v[3].value,
                           "auto_existe": bool(v[4].value & AUTO), "valor": a.value, "auto": modo.value == AUTO}
        return r

    def por(self, nome, valor, auto=False):
        i, n = CONTROLES[nome]
        if auto and self._i[i]:                 # o Windows exige um valor válido mesmo no automático
            a, m = C.c_long(), C.c_long()
            _chama(self._i[i], 5, (C.c_long, P, P), n, C.byref(a), C.byref(m))
            valor = a.value
        h = _chama(self._i[i], 4, (C.c_long,) * 3, n, int(valor), AUTO if auto else MANUAL) if self._i[i] else -1
        if h:
            raise OSError(f"a webcam recusou {nome} ({h & 0xFFFFFFFF:08X})")

    # ---------- extras da C200 ----------
    def _achar_no(self, f):
        t, n = self._pede(f, "720D4AC0-7533-11D0-A5D6-28DB04C10000"), W.DWORD()
        if not t or _chama(t, 8, (P,), C.byref(n)):
            return None
        for i in range(n.value):
            g = (C.c_byte * 16)()
            if not _chama(t, 9, (W.DWORD, P), i, g) and bytes(g) == uuid.UUID("941C7AC0-C559-11D0-8A2B-00A0C9255AC1").bytes_le:
                return i
        return None

    def _extra(self, cs, dados=None):
        if self._no is None:
            raise OSError("esta webcam não tem os extras")
        pede = uuid.UUID(_EXTRA).bytes_le + b"".join(x.to_bytes(4, "little") for x in (
            cs, 0x10000000 | (1 if dados is None else 2), self._no, 0))
        b, n = C.create_string_buffer((dados or b"").ljust(TAM, b"\0"), TAM), W.DWORD()
        h = _chama(self._ks, 3, (P, W.DWORD, P, W.DWORD, P), pede, len(pede), b, TAM, C.byref(n))
        if h:
            raise OSError(f"a webcam recusou o extra {cs:02X} ({h & 0xFFFFFFFF:08X})")
        return b.raw

    def extras(self):
        """{"angulo", "antitremor", "espelhar", "hdr"} do que a webcam souber responder."""
        r = {}
        if self._no is not None:
            for nome, cs in _EXTRAS.items():
                try:
                    b = self._extra(cs)
                except OSError:
                    continue
                r[nome] = b[2] if nome == "angulo" else bool(b[0])
        return r

    def por_extra(self, nome, v):
        cs = _EXTRAS[nome]
        if nome != "angulo":
            return self._extra(cs, bytes([(60 if nome == "antitremor" else 1) if v else 0]))
        if v not in ANGULOS:
            raise ValueError(v)
        b = bytearray(self._extra(cs))          # muda só o ângulo; o resto volta como estava
        b[1], b[2] = 1, v
        self._extra(cs, bytes(b))

    def aplicar(self, ajustes):
        """{nome: valor ou "auto"}. Um que falhe não impede os outros; devolve os que falharam."""
        ruins = []
        for nome, v in sorted(ajustes.items(), key=lambda x: _ORDEM.get(x[0], 3)):
            try:
                if nome in _EXTRAS:
                    self.por_extra(nome, v)
                elif nome in CONTROLES:
                    self.por(nome, 0 if v == "auto" else v, v == "auto")
            except (OSError, ValueError, TypeError) as e:
                log.warning("Webcam, %s = %s: %s", nome, v, e)
                ruins.append(nome)
        return ruins


class Olho:
    """Mede a nitidez do meio da imagem, onde a pessoa fica. Nada é gravado nem mostrado."""
    L, A = 640, 480

    def __init__(self, exe, nomes):
        for nome in nomes:
            self._b, self._n, self._tem = None, 0, threading.Condition()
            self._ff = subprocess.Popen(
                [exe, "-v", "error", "-f", "dshow", "-rtbufsize", "64M", "-video_size", "1280x720", "-i", f"video={nome}",
                 "-an", "-vf", f"crop={self.L}:{self.A}", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08000000)
            threading.Thread(target=self._ler, args=(self._ff,), daemon=True).start()
            if self._esperar(15, 8):                    # os primeiros quadros vêm escuros
                return
            self.fechar()
        raise OSError("outro programa está usando a câmera")

    def _ler(self, ff):
        t = self.L * self.A
        while len(b := ff.stdout.read(t)) == t:
            with self._tem:
                self._b, self._n = b, self._n + 1
                self._tem.notify_all()
        ff.stdout.close()
        ff.wait()
        with self._tem:
            self._n = -1
            self._tem.notify_all()

    def _esperar(self, quantos, limite=3):
        with self._tem:
            fim = self._n + quantos
            self._tem.wait_for(lambda: self._n < 0 or self._n >= fim, limite)
            return self._n >= fim

    def nitidez(self):
        import numpy as np
        r = []
        for _ in range(4):
            if not self._esperar(1):
                raise OSError("a câmera parou de mandar imagem")
            a = np.frombuffer(self._b, np.uint8).reshape(self.A, self.L).astype(np.float32)
            a = (a[::2, ::2] + a[1::2, ::2] + a[::2, 1::2] + a[1::2, 1::2]) / 4     # tira o chuvisco
            r.append(float(((a[:, 2:] - a[:, :-2]) ** 2).mean() + ((a[2:] - a[:-2]) ** 2).mean()) / max(1.0, float(a.mean())) ** 2)
        return sorted(r)[1]

    def fechar(self):
        if self._ff.poll() is None:
            self._ff.kill()


def melhor_foco(mede, ini, fim):
    """`mede(posição)` -> nitidez. Varre tudo, depois só perto do melhor. None se nada se destacar ou se a
    conferência no fim não bater: a pessoa se mexeu ou a lente ainda estava andando."""
    largo = {v: mede(v) for v in range(ini, fim + 1, 25)}
    m = max(largo, key=largo.get)
    if largo[m] < 1.15 * sorted(largo.values())[len(largo) // 4]:
        return None
    fino = {v: mede(v) for v in range(max(ini, m - 20), min(fim, m + 20) + 1, 5)}
    f = max(fino, key=fino.get)
    mede(ini)                                           # chega sempre pelo mesmo lado, como na busca
    return f if mede(f) >= .8 * max(largo[m], fino[f]) else None


def focar(exe):
    """Acha o foco em quem está na frente da câmera e trava. Devolve a posição; OSError se não der."""
    with Webcam() as w:
        antes = w.ler().get("foco")
        if not antes:
            raise OSError("esta webcam não tem ajuste de foco")
        focando.set()
        olho = posto = None
        try:
            olho = Olho(exe, [w.nome, "Camera (NVIDIA Broadcast)"])

            def mede(v):
                espera = 2 if mede.onde is None else .9 if abs(v - mede.onde) > 60 else .3
                w.por("foco", v)
                mede.onde = v
                time.sleep(espera)                      # a lente anda (saindo do automático, demora) e a imagem atrasa
                return olho.nitidez()
            mede.onde = None
            posto = melhor_foco(mede, antes["min"], antes["max"]) or melhor_foco(mede, antes["min"], antes["max"])
            if posto is None:
                raise OSError("não achei um ponto nítido; fique parado no meio da imagem, com mais luz")
        finally:
            if olho:
                olho.fechar()
            if posto is None:
                w.por("foco", antes["valor"], antes["auto"])
            focando.clear()
        return posto


class _Aviso:
    """O Windows chama de volta quando algum programa liga ou desliga uma câmera (IMFSensorActivityMonitor)."""

    def __init__(self, mudou):
        self._mudou, r = mudou, C.WINFUNCTYPE
        self._f = [r(C.c_long, P, P, P)(self._pede), r(C.c_ulong, P)(lambda _: 1), r(C.c_ulong, P)(lambda _: 1),
                   r(C.c_long, P, P)(self._chegou)]
        self._tab = (P * 4)(*(C.cast(f, P) for f in self._f))
        self._obj = C.pointer(P(C.addressof(self._tab)))
        self._monitor = P()
        C.OleDLL("mfplat").MFStartup(0x20070, 1)
        C.OleDLL("mfsensorgroup").MFCreateSensorActivityMonitor(self._obj, C.byref(self._monitor))
        if _chama(self._monitor, 3, ()):
            raise OSError("o aviso de uso da câmera não ligou")

    def _pede(self, eu, iid, sai):
        certo = C.string_at(iid, 16) in _MEUS
        C.cast(sai, C.POINTER(P))[0] = eu if certo else None
        return 0 if certo else -2147467262              # E_NOINTERFACE

    def _chegou(self, _, relatorio):
        try:
            self._mudou(self._ligada(relatorio))
        except Exception:
            log.exception("Aviso de uso da câmera")
        return 0

    @staticmethod
    def _ligada(rel):
        """A câmera de verdade (USB) está mandando imagem para alguém?"""
        n, ligada = C.c_ulong(), False
        _chama(rel, 3, (P,), C.byref(n))
        for i in range(n.value):
            cam, tam, np = P(), C.c_ulong(), C.c_ulong()
            if _chama(rel, 4, (C.c_ulong, P), i, C.byref(cam)):
                continue
            nome = C.create_unicode_buffer(600)
            if not _chama(cam, 4, (P, C.c_ulong, P), nome, 600, C.byref(tam)) and "usb#" in nome.value.lower():
                _chama(cam, 5, (P,), C.byref(np))
                for k in range(np.value):
                    quem, sim = P(), W.BOOL()
                    if not _chama(cam, 6, (C.c_ulong, P), k, C.byref(quem)):
                        _chama(quem, 4, (P,), C.byref(sim))
                        ligada |= bool(sim.value)
                        _chama(quem, 2, ())
            _chama(cam, 2, ())
        return ligada


def _lembrar(ajustes):
    if focando.is_set():
        ajustes.pop("foco", None)                       # a busca do foco está mexendo na lente agora
    if ajustes:
        try:
            with Webcam() as w:
                w.aplicar(ajustes)
        except OSError as e:
            log.info("Webcam: %s", e)


def vigiar(ajustes):
    """Numa thread, para sempre: repõe os ajustes ao abrir o app e quando alguém liga a câmera, porque
    parte deles só vale com a imagem ligada. Entre uma vez e outra dorme até o Windows avisar."""
    _lembrar(dict(ajustes))
    ligou, antes = threading.Event(), [False]

    def mudou(agora):
        if agora and not antes[0]:
            ligou.set()
        antes[0] = agora
    try:
        C.OleDLL("ole32").CoInitializeEx(None, 0)
        aviso = _Aviso(mudou)                           # precisa continuar vivo enquanto a thread existir
    except (OSError, AttributeError) as e:
        log.info("Sem aviso de uso da câmera: %s", e)
        return
    while aviso:
        ligou.wait()
        ligou.clear()
        time.sleep(1.5)                                 # a imagem demora um pouco para começar
        _lembrar(dict(ajustes))


focando = threading.Event()
_MEUS = [uuid.UUID(x).bytes_le for x in ("00000000-0000-0000-C000-000000000046", "DE5072EE-DBE3-46DC-8A87-B6F631194751")]
_ORDEM = {"angulo": 0, "zoom": 1}                               # o ângulo mexe no zoom, e o zoom limita o resto
SO_LIGADA = "pan", "tilt", "espelhar", "hdr", "antitremor"      # a câmera ignora com a imagem desligada
_EXTRAS = {"angulo": 0x10, "espelhar": 0x11, "antitremor": 0x12, "hdr": 0x13}
TAM = 100       # todo comando extra tem este tamanho
