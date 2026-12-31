"""Luz que acompanha a tela (Ambilight): cada LED atrás do monitor mostra a cor do trecho à frente dele."""
import functools
import logging
import threading
import time

import numpy as np
from openrgb.utils import RGBColor

log = logging.getLogger("rgbhub.ambiente")

FPS = 30
FUNDO_FAIXA = 0.16        # quanto da tela, da borda para dentro, conta para cada LED
ALCANCE = 0.045           # largura do trecho de cada LED ao longo da borda
RAPIDO, CALMO = 0.035, 0.16     # segundos para acompanhar: mudança grande e mudança pequena
SATURA = 1.35
TESTE = 8                 # segundos do teste dos lados


def caminho(n, lados=3, inverter=False, prop=16 / 9):
    """Ponto da borda (x, y de 0 a 1) de cada LED. Visto de frente: sobe pela esquerda,
    cruza o topo e desce pela direita; com 4 lados, volta por baixo."""
    trechos = [(1.0, (0, 1), (0, 0)), (prop, (0, 0), (1, 0)), (1.0, (1, 0), (1, 1)), (prop, (1, 1), (0, 1))][:lados]
    s = (np.arange(n) + 0.5) / n * sum(t[0] for t in trechos)
    p, ini = np.zeros((n, 2)), 0.0
    for tam, a, b in trechos:
        k = (s >= ini) & (s <= ini + tam)
        f = ((s[k] - ini) / tam)[:, None]
        p[k] = np.array(a) * (1 - f) + np.array(b) * f
        ini += tam
    return p[::-1] if inverter else p


@functools.lru_cache(16)
def pesos(n, lados, inverter, alt, larg, corte):
    """(n LEDs, pontos da miniatura): quanto cada ponto pesa em cada LED. corte = linhas de tarja preta."""
    y, x = np.mgrid[0:alt, 0:larg]
    util = alt - 2 * corte
    fx, fy = (x + 0.5) / larg, (y + 0.5 - corte) / util
    prop, m = larg / util, []
    for px, py in caminho(n, lados, inverter, prop):
        if px in (0.0, 1.0):                            # lado: entra na horizontal, corre na vertical
            dentro, ao_longo = np.abs(fx - px), np.abs(fy - py)
        else:
            dentro, ao_longo = np.abs(fy - py), np.abs(fx - px) * prop
        w = np.exp(-(ao_longo / (ALCANCE * 1.6)) ** 2) * np.clip(1 - dentro / FUNDO_FAIXA, 0, 1)
        w[(fy < 0) | (fy > 1)] = 0
        m.append((w / w.sum()).ravel())
    return np.array(m, np.float32)


def tarja(q):
    """Linhas pretas iguais em cima e embaixo (filme), até um quarto da tela."""
    escura = q.max(axis=(1, 2)) < 12
    lim = q.shape[0] // 4
    c = 0
    while c < lim and escura[c] and escura[-1 - c]:
        c += 1
    return 0 if c >= lim else c             # tela toda escura não é tarja


def cores(q, n, lados=3, inverter=False, corte=0):
    """Miniatura RGB de 0 a 255 -> (n, 3) na intensidade do LED, de 0 a 1."""
    luz = (q.reshape(-1, 3).astype(np.float32) / 255.0) ** 2.2      # a média é feita em luz: um clarão não some
    c = pesos(n, lados, bool(inverter), q.shape[0], q.shape[1], corte) @ luz
    cinza = c.mean(axis=1, keepdims=True)
    c = np.clip(cinza + (c - cinza) * SATURA, 0, 1)
    c[c.max(axis=1) < 0.002] = 0
    return c


def cores_teste(n, lados=3, inverter=False):
    """Esquerda vermelha, topo verde, direita azul, embaixo branco."""
    p = caminho(n, lados, inverter)
    q = np.ones((n, 3)) * 0.5
    q[p[:, 1] == 0] = (0, 1, 0)
    q[p[:, 0] == 0] = (1, 0, 0)
    q[p[:, 0] == 1] = (0, 0, 1)
    return q


def suavizar(antes, agora, dt):
    """Clarões entram quase na hora; variações pequenas, devagar, para a parede não tremer."""
    k = np.clip(np.abs(agora - antes).max(axis=1, keepdims=True) / 0.25, 0, 1)
    tempo = CALMO + (RAPIDO - CALMO) * k
    return antes + (agora - antes) * (1 - np.exp(-dt / tempo))


class Ambiente:
    """Thread que só existe enquanto algum aparelho acompanha a tela."""

    def __init__(self, conectar, preparar, on_status):
        self._conectar, self._preparar, self._status = conectar, preparar, on_status
        self._alvos, self._thread = {}, None            # nome -> {"brilho", "lados", "inverter", "ordem"}
        self._parar, self._teste = threading.Event(), 0.0
        self.quadros = 0

    @property
    def ativo(self):
        return self._thread is not None

    def definir(self, alvos):
        """alvos vazio = parar. Mudar brilho ou sentido vale na hora, sem recomeçar."""
        if set(alvos) != set(self._alvos):
            self.parar()
        self._alvos = alvos
        if alvos and self._thread is None:
            self._parar = threading.Event()
            self._thread = threading.Thread(target=self._rodar, args=(self._parar,), name="ambiente", daemon=True)
            self._thread.start()

    def testar(self):
        self._teste = time.monotonic() + TESTE

    def parar(self):
        t, self._thread, self._alvos = self._thread, None, {}
        if t is not None:
            self._parar.set()
            t.join(timeout=10)

    def _rodar(self, parar):
        avisou = None
        while not parar.is_set():
            try:
                self._uma_vez(parar)
            except Exception as e:
                if str(e) != avisou:                    # bloqueio de tela e troca de resolução passam por aqui
                    log.warning("Luz da tela: %s", e)
                    avisou = str(e)
                parar.wait(1.0)

    def _uma_vez(self, parar):
        from .captura import Compartilhada
        client = self._conectar(parar)
        if client is None:
            return
        cap = None
        try:
            devs = [d for d in client.devices if d.name in self._alvos and self._preparar(d)]
            if not devs:
                raise RuntimeError("a barra do monitor não respondeu")
            cap = Compartilhada()
            self._status("Luz acompanhando a tela")
            estado, enviado = {}, {}
            corte, desde, antes = 0, 0.0, time.monotonic()
            while not parar.is_set():
                ini = time.monotonic()
                q = cap.ler(40)
                agora = time.monotonic()
                if q is not None:
                    c = tarja(q)
                    if c == corte:
                        desde = agora
                    elif agora - desde > 1.0:           # só depois de um segundo: cena escura engana
                        corte, desde = c, agora
                    for d in devs:
                        a, n = self._alvos.get(d.name), len(d.leds)
                        if a is None:
                            continue
                        if agora < self._teste:
                            s = cores_teste(n, a["lados"], a["inverter"])
                            estado.pop(d.name, None)
                        else:
                            alvo = cores(q, n, a["lados"], a["inverter"], corte)
                            velho = estado.get(d.name)
                            s = estado[d.name] = alvo if velho is None else suavizar(velho, alvo, agora - antes)
                        b = (np.clip(s[:, a["ordem"]] * a["brilho"] / 100.0, 0, 1) * 255).round().astype(int)
                        if d.name not in enviado or (b != enviado[d.name]).any():
                            d.set_colors([RGBColor(*c) for c in b.tolist()], fast=True)
                            enviado[d.name] = b
                            self.quadros += 1
                antes = agora
                parar.wait(max(0.0, 1.0 / FPS - (time.monotonic() - ini)))
        finally:
            if cap is not None:
                cap.fechar()
            try:
                client.disconnect()
            except Exception:
                pass
