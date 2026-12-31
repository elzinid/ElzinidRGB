"""Efeitos do DualSense. A barra de luz inteira tem uma cor por vez, então cada efeito é uma cor no tempo."""
import colorsys
import math
import struct

import numpy as np
import psutil

from .effects import EFEITOS_PC, VENTOINHAS

GAMA = 2.2                              # a mesma curva das outras luzes: sem ela, laranja sai amarelado
_PROPRIOS = {"fixo": "Cor fixa", "arco-iris": "Arco-íris", "respirar": "Respirar", "duas": "Duas cores", "piscar": "Piscar",
             "tela": "Tela", "som": "Som", "ventoinhas": "Ventoinhas", "gatilhos": "Gatilhos", "botoes": "Botões",
             "analogicos": "Analógicos", "inclinar": "Inclinar", "temperatura": "Temperatura", "uso": "Uso do PC",
             "bateria": "Bateria"}
CATEGORIAS = {
    "Clássicos": ["fixo", "arco-iris", "respirar", "duas", "piscar", "pc-batimento", "pc-estrelas", "pc-turbina",
                  "pc-carregando", "pc-reator", "pc-colisao", "pc-meteoro"],
    "Reage": ["tela", "som", "ventoinhas", "gatilhos", "botoes", "analogicos", "inclinar", "temperatura", "uso", "bateria"],
    "Natureza": ["pc-fogo", "pc-lava", "pc-aurora", "pc-oceano", "pc-tempestade", "pc-vagalumes", "pc-pordosol", "pc-galaxia",
                 "pc-vulcao", "pc-neve", "pc-brasas", "pc-boreal"],
    "Neon": ["pc-cyberpunk", "pc-algodao", "pc-matrix", "pc-policia", "pc-toxico", "pc-plasma", "pc-confete", "pc-holograma",
             "pc-natal", "pc-brasil", "pc-marneon", "pc-gamer"],
    "Calmos": ["pc-tinta", "pc-sonho", "pc-retropastel", "pc-martranquilo", "pc-aguacalma", "pc-pessego", "pc-plancton",
               "pc-aguaviva", "pc-nascer", "pc-metamorfo"],
    "Arcade": ["pc-aneisfogo", "pc-glitch", "pc-farol", "pc-azulejos", "pc-cristais", "pc-asteroides", "pc-enxame",
               "pc-bolinha", "pc-drones", "pc-hidrogenio"],
}
EFEITOS = {k: _PROPRIOS.get(k) or EFEITOS_PC[k][0] for l in CATEGORIAS.values() for k in l}
DUAS = ("duas", "som", "gatilhos")
LENTOS = ("fixo", "temperatura", "uso", "bateria")      # não precisam de muitos quadros por segundo
_COM_COR = ("fixo", "respirar", "duas", "piscar", "som", "gatilhos", "botoes", "analogicos")
_BOTOES = ((0x10, (1, .08, .35)), (0x20, (0, .15, 1)), (0x40, (1, 0, 0)), (0x80, (0, 1, .15)))    # quadrado, xis, bola, triângulo
_FITA, _VOLTA = np.arange(24) / 24, 10.0                # LEDs imaginários e segundos para passear por todos


def usa_cor(k):
    return k in _COM_COR if k in _PROPRIOS else EFEITOS_PC[k][2]


def usa_tempo(k):
    return k.startswith("pc-") or k in ("arco-iris", "respirar", "duas", "piscar")


def rgb(h):
    return np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]) ** GAMA


def _matiz(h, v=1.0):
    return np.array(colorsys.hsv_to_rgb(h % 1, 1, v))


def ponto(func, t, cor, mem):
    """Uma cor de um efeito feito para fitas: um ponto que passeia por ela, misturando os vizinhos."""
    q = np.clip(func(t, _FITA, cor, mem), 0, 1)
    i = t / _VOLTA % 1 * 24
    peso = np.clip(1.5 - np.abs((np.arange(24) - i + 12) % 24 - 12), 0, 1)
    return (q * (peso / peso.sum())[:, None]).sum(axis=0)


def entradas(r):
    """O que interessa de um relatório do controle, do cabo ou do Bluetooth; None se for outro tipo."""
    d = r[1:] if len(r) >= 64 and r[0] == 0x01 else r[2:] if len(r) >= 78 and r[0] == 0x31 else None
    if d is None:
        return None
    return {"analogicos": [(v - 128) / 127 for v in d[:4]], "gatilho": max(d[4], d[5]) / 255, "botoes": d[7],
            "lado": max(-1.0, min(1.0, struct.unpack_from("<h", d, 21)[0] / 8192))}


class Efeitos:
    """Guarda o que cada efeito precisa entre um quadro e outro. `ventoinhas(mem)` dá a cor atual delas."""

    def __init__(self, ventoinhas=None):
        self._cor_ventoinhas = ventoinhas
        self._ef, self._fonte = None, None
        self.info = ""                                  # o que mostrar no painel: temperatura, uso...
        self._limpar()

    def _limpar(self):
        self._mem, self._fase, self._s, self._espera, self._valor = {"grupo": VENTOINHAS}, 0.0, None, 0.0, None

    def fechar(self):
        f, self._fonte, self._ef = self._fonte, None, None
        self.info = ""
        if f is not None:
            f.fechar()

    def _de(self, classe):
        if self._fonte is None:
            self._fonte = classe()
        return self._fonte

    def _suave(self, alvo, dt, tempo):
        alvo = np.asarray(alvo, float)
        self._s = alvo if self._s is None else self._s + (alvo - self._s) * (1 - math.exp(-dt / tempo))
        return self._s

    def _de_vez_em_quando(self, dt, ler):
        self._espera -= dt
        if self._valor is None or self._espera <= 0:
            self._valor, self._espera = ler(), 1.0
        return self._valor

    def cor(self, e, dt, ent=None, bat=None):
        """(r, g, b) de 0 a 255, `dt` segundos depois da última. ent = entradas(); bat = bateria em %."""
        if not e["ligado"]:
            self.fechar()
            return 0, 0, 0
        k = e["efeito"]
        if k != self._ef:
            self.fechar()
            self._limpar()
            self._ef = k
        self._fase += dt * e["velocidade"] / 100
        q = getattr(self, "_" + k.replace("-", "_"), self._do_pc)(e, self._fase, dt, ent, bat)
        return tuple(int(x) for x in (np.clip(q, 0, 1) * 255 * e["brilho"] / 100).round())

    # ---------- com o tempo ----------
    def _do_pc(self, e, t, dt, ent, bat):
        self._mem["cor2"] = rgb(e["cor2"])
        return ponto(EFEITOS_PC[e["efeito"]][1], t, rgb(e["cor"]), self._mem)

    def _fixo(self, e, t, *_):
        return rgb(e["cor"])

    def _arco_iris(self, e, t, *_):
        return _matiz(t / 8)

    def _respirar(self, e, t, *_):
        return rgb(e["cor"]) * (0.04 + 0.96 * (0.5 - 0.5 * math.cos(t * math.pi / 2)) ** 1.5)

    def _duas(self, e, t, *_):
        a, b = rgb(e["cor"]), rgb(e["cor2"])
        return a + (b - a) * (0.5 - 0.5 * math.cos(t * math.pi / 2))

    def _piscar(self, e, t, *_):
        return rgb(e["cor"]) * (t % 1 < 0.5)

    # ---------- reagem ----------
    def _tela(self, e, t, dt, *_):
        from .ambiente import SATURA
        from .captura import Compartilhada
        q = self._de(Compartilhada).ler(15)
        if q is None:
            return self._suave((0, 0, 0), dt, 0.15)
        luz = (q.reshape(-1, 3).astype(np.float32) / 255) ** GAMA
        peso = luz.max(axis=1) - luz.min(axis=1) * 0.8 + 0.02       # o colorido manda mais que o cinza
        c = (luz * peso[:, None]).sum(axis=0) / peso.sum()
        c = np.clip(c.mean() + (c - c.mean()) * SATURA, 0, 1)
        return self._suave(c, dt, 0.12)

    def _som(self, e, t, dt, *_):
        from .sensores import Som
        n, a, b = self._de(Som).ler(dt), rgb(e["cor"]), rgb(e["cor2"])
        return (a + (b - a) * n) * (0.06 + 0.94 * n)

    def _ventoinhas(self, e, *_):
        q = self._cor_ventoinhas(self._mem) if self._cor_ventoinhas else None
        self.info = "" if q is not None else "ventoinhas desligadas"
        return (0, 0, 0) if q is None else q

    def _gatilhos(self, e, t, dt, ent, _):
        a, b = rgb(e["cor"]), rgb(e["cor2"])
        return a + (b - a) * float(self._suave(ent["gatilho"] if ent else 0, dt, 0.03))

    def _botoes(self, e, t, dt, ent, _):
        fundo = rgb(e["cor"]) * 0.25
        for bit, c in _BOTOES:
            if ent and ent["botoes"] & bit:
                self._s = np.array(c, float)
        return self._suave(fundo, dt, 0.35)

    def _analogicos(self, e, t, dt, ent, _):
        a = ent["analogicos"] if ent else [0] * 4
        x, y = max((a[:2], a[2:]), key=lambda p: math.hypot(*p))
        f = min(1.0, max(0.0, math.hypot(x, y) - 0.12) / 0.7)
        return self._suave(rgb(e["cor"]) * (1 - f) + _matiz(math.atan2(y, x) / math.tau) * f, dt, 0.06)

    def _inclinar(self, e, t, dt, ent, _):
        return _matiz(0.4 + 0.4 * float(self._suave(ent["lado"] if ent else 0, dt, 0.12)))

    def _temperatura(self, e, t, dt, *_):
        from .sensores import Placa
        g = self._de_vez_em_quando(dt, self._de(Placa).ler)
        self.info = f"placa de vídeo em {g} °C"
        return _matiz(0.6 * (1 - max(0, min(1, (g - 40) / 40))))        # azul até 40, verde em 55, vermelho com 80

    def _uso(self, e, t, dt, *_):
        u = self._de_vez_em_quando(dt, psutil.cpu_percent)
        self.info = f"processador em {u:.0f}%"
        return self._suave(_matiz((1 - u / 100) / 3), dt, 0.8)

    def _bateria(self, e, t, dt, ent, bat):
        return _matiz((100 if bat is None else bat) / 300)      # verde cheia, vermelha vazia


def amostras(e, n=40):
    """n cores (0 a 1, para a tela) por onde o efeito passa, para a figura do botão."""
    k, a, b = e["efeito"], rgb(e["cor"]), rgb(e["cor2"])
    f = np.linspace(0, 1, n)
    if k in ("som", "gatilhos"):
        q = [b + (a - b) * x for x in f]
    elif k == "botoes":
        q = [_BOTOES[int(x * 3.99)][1] for x in f]
    elif k in ("bateria", "uso"):
        q = [_matiz((1 - x if k == "bateria" else x) / 3) for x in f]
    elif k == "temperatura":
        q = [_matiz(0.6 * x) for x in f]
    elif k == "inclinar":
        q = [_matiz(0.8 * x) for x in f]
    elif k in ("analogicos", "tela", "ventoinhas"):
        q = [_matiz(x + {"tela": .55, "ventoinhas": .3}.get(k, 0)) for x in f]
    else:
        ef, volta = Efeitos(), {"arco-iris": 8, "respirar": 4, "duas": 4, "piscar": 2}.get(k, 6)
        q = [np.array(ef.cor({**e, "ligado": True, "brilho": 100, "velocidade": 100}, volta / n)) / 255 for _ in f]
    return np.clip(np.array(q, float), 0, 1) ** (1 / GAMA)
