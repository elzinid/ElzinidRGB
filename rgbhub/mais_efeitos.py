"""Efeitos por categoria: duas cores, giro, natureza, neon, calmos e arcade. Mesma assinatura de effects.py.

Regras daqui: x dá a volta no anel (0 e 1 são o mesmo ponto) e nada depende de sorteio
guardado: o "acaso" sai do tempo e da posição, então todos os aparelhos mostram o mesmo.
As cores já estão na intensidade do LED (verde e azul rendem muito: use valores baixos).
"""
import functools

import numpy as np

from .base_efeitos import hsv

PI2 = 2 * np.pi
RODA = np.arange(24) / 24.0


def _c(*v):
    return np.array(v, float)


def _volta(d):
    """Distância no anel, de 0 a 0,5."""
    d = np.abs(d) % 1.0
    return np.minimum(d, 1 - d)


def _ponto(x, onde, largura):
    return np.exp(-(_volta(x - onde) / largura) ** 2)[:, None]


def _cauda(x, cabeca, queda):
    return np.exp(-((cabeca - x) % 1.0) * queda)[:, None]


def _mistura(a, b, k):
    k = np.clip(k, 0, 1)
    return a * (1 - k) + b * k


def _acaso(a, b=0.0):
    return np.abs(np.sin(np.asarray(a) * 12.9898 + b * 78.233) * 43758.5453) % 1.0


def _brilhos(t, x, taxa, chance, semente=0.0):
    """Pontos que acendem e apagam com suavidade. taxa = trocas por segundo em cada LED."""
    i = np.round(x * 997) + semente
    f = t * taxa + _acaso(i, 3.0)
    vez = np.floor(f)
    return (np.where(_acaso(i, vez % 1000) < chance, np.sin(np.pi * (f - vez)) ** 2, 0.0))[:, None]


def _oposta(cor):
    """A cor do outro lado do círculo; para branco e cinza, azul."""
    r, g, b = cor
    mx, mn = cor.max(), cor.min()
    if mx - mn < 0.25 * mx or mx == 0:
        return _c(0.05, 0.20, 1.0) * max(mx, 0.2)
    h = ((g - b) / (mx - mn) if mx == r else 2 + (b - r) / (mx - mn) if mx == g else 4 + (r - g) / (mx - mn)) / 6
    return hsv(np.array([h + 0.5]), 1.0, mx)[0]


def _segunda(cor, mem):
    """A segunda cor escolhida; sem escolha, ou igual à primeira, usa a oposta."""
    c = mem.get("cor2")
    return _oposta(cor) if c is None or np.abs(c - cor).max() < 0.2 else c


# ---------- duas cores ----------
def _trecho(x, meio, meia_largura):
    """Pedaço aceso por inteiro, com a borda suave."""
    return np.clip((meia_largura - _volta(x - meio)) / 0.05 + 0.5, 0, 1)[:, None]


def encontro(t, x, cor, mem):
    """Um feixe de cada cor em sentidos contrários; onde se cruzam, clareia."""
    a, b = _ponto(x, t * 0.42, 0.13), _ponto(x, -t * 0.42, 0.13)
    return cor * a + _segunda(cor, mem) * b + a * b * 0.45


def perseguicao(t, x, cor, mem):
    """Um pedaço de cada cor, um atrás do outro, com escuro no meio."""
    return cor * _trecho(x, t * 0.5, 0.15) + _segunda(cor, mem) * _trecho(x, t * 0.5 + 0.5, 0.15)


def preencher(t, x, cor, mem):
    """Uma cor avança pelo anel e toma o lugar da outra; a frente vai mais clara."""
    f = t * 0.45
    a, b = (cor, _segunda(cor, mem)) if int(np.floor(f)) % 2 == 0 else (_segunda(cor, mem), cor)
    f = (f % 1.0) * 1.15
    u = x % 1.0
    return _mistura(b, a, np.clip((f - u) / 0.06, 0, 1)[:, None]) + (np.exp(-((u - f) / 0.06) ** 2) * 0.25 * min(1, (1.15 - f) * 8))[:, None]


def choque(t, x, cor, mem):
    """As cores saem de lados opostos, crescem, batem no meio, piscam claro e trocam de lado."""
    vez = np.floor(t / 2.4)
    f = t / 2.4 - vez
    a, b = (cor, _segunda(cor, mem)) if vez % 2 == 0 else (_segunda(cor, mem), cor)
    larg = 0.03 + 0.235 * min(1.0, f / 0.6) ** 1.6
    clarao = np.exp(-(f - 0.6) * 14) if f >= 0.6 else 0.0
    fronteira = (_ponto(x, 0.25, 0.09) + _ponto(x, 0.75, 0.09)) * clarao
    apaga = np.clip((1 - f) / 0.15, 0, 1)
    return (a * _trecho(x, 0.0, larg) + b * _trecho(x, 0.5, larg)) * apaga + fronteira * 0.6


def metades(t, x, cor, mem):
    """Metade de cada cor; a divisa balança de um lado para o outro."""
    k = np.sin(PI2 * (x - 0.16 * np.sin(t * 0.9))) * 4
    return _mistura(cor, _segunda(cor, mem), (0.5 + k)[:, None])


def pendulo(t, x, cor, mem):
    """Os dois feixes vão e voltam, batendo juntos em cima e embaixo."""
    p = 0.25 + 0.25 * np.cos(t * 1.6)
    return cor * _ponto(x, p, 0.12) + _segunda(cor, mem) * _ponto(x, 1 - p, 0.12)


def listras(t, x, cor, mem):
    return _mistura(cor, _segunda(cor, mem), (0.5 + 2.2 * np.sin(PI2 * (2 * x - t * 0.45)))[:, None])


def alternar(t, x, cor, mem):
    """O anel inteiro respira numa cor, depois na outra."""
    f = t * 0.4
    c = cor if int(np.floor(f)) % 2 == 0 else _segunda(cor, mem)
    return np.broadcast_to(c * (0.03 + 0.97 * np.sin(np.pi * (f % 1.0)) ** 1.5), (x.size, 3))


def faiscas_duas(t, x, cor, mem):
    """Fundo calmo na primeira cor, com faíscas da segunda."""
    f = _brilhos(t, x, 1.1, 0.38, 57)
    return _mistura(cor * (0.30 + 0.08 * np.sin(t * 1.1)), _segunda(cor, mem), f)


# ---------- giro ----------
def helice(t, x, cor, mem):
    return cor * (0.02 + 0.98 * (0.5 + 0.5 * np.cos(PI2 * (2 * x - t * 1.3))) ** 3)[:, None]


def cometas(t, x, cor, mem):
    return cor * _cauda(x, t * 0.7, 9) + _segunda(cor, mem) * _cauda(x, t * 0.7 + 0.5, 9)


def colisao(t, x, cor, mem):
    f = t % 1.8
    if f < 1.1:
        p = 0.5 * (f / 1.1) ** 1.5
        return cor * np.maximum(_ponto(x, p, 0.09), _ponto(x, 1 - p, 0.09))
    k = (f - 1.1) / 0.7                             # o choque no meio se espalha e some
    v = np.exp(-((_volta(x - 0.5) - k * 0.5) / 0.14) ** 2)[:, None] * (1 - k) ** 1.2
    return np.clip(cor * v + np.exp(-k * 9) * 0.5 * _ponto(x, 0.5, 0.2), 0, 1)


def radar(t, x, cor, mem):
    p = t * 0.45
    alvo = _acaso(np.floor(p), 5.0)
    eco = np.exp(-((p - alvo) % 1.0) * 5) * _ponto(x, alvo, 0.06)
    return np.clip(cor * (0.03 + 0.75 * _cauda(x, p, 4)) + eco * 0.7, 0, 1)


def carregando(t, x, cor, mem):
    f = (t * 0.45) % 2.0
    frente = f * 1.12 if f < 1 else (f - 1) * 1.12
    cheio = np.clip((frente - x) / 0.10, 0, 1)
    return cor * (0.02 + 0.98 * (cheio if f < 1 else 1 - cheio))[:, None]


def turbina(t, x, cor, mem):
    """Acelera e desacelera, como uma turbina ligando."""
    p = 1.3 * t - 1.9 * np.sin(t * 0.6)
    forca = 0.5 - 0.46 * np.cos(t * 0.6)
    return np.clip(cor * (0.06 + _cauda(x, p, 6 - 4 * forca) * (0.55 + 0.45 * forca)) + _ponto(x, p, 0.06) * 0.25 * forca, 0, 1)


def cometa_colorido(t, x, cor, mem):
    atras = (t * 0.6 - x) % 1.0
    return hsv(t * 0.13 - atras * 0.35, 1.0, np.exp(-atras * 4))


def ponteiro(t, x, cor, mem):
    """Anda aos saltos, de oito em oito, deixando rastro."""
    passo = np.floor(t * 4)
    v = np.zeros((x.size, 1))
    for k in range(5):
        v = np.maximum(v, _ponto(x, (passo - k) / 8, 0.055) * np.exp(-(k + t * 4 - passo) * 0.8))
    return cor * v


def onda_suave(t, x, cor, mem):
    return cor * (0.06 + 0.94 * (0.5 + 0.5 * np.cos(PI2 * (x - t * 0.35))) ** 1.6)[:, None]


def duas_cores(t, x, cor, mem):
    return _mistura(cor, _segunda(cor, mem), (0.5 + 1.3 * np.sin(PI2 * (x - t * 0.3)))[:, None])


def reator(t, x, cor, mem):
    """Núcleo aceso com pulsos que correm pelos dois lados."""
    f = (t * 0.8) % 1.0
    pulso = np.exp(-((_volta(x) - f * 0.65) / 0.08) ** 2)[:, None]
    return np.clip(cor * (0.16 + 0.08 * np.sin(t * 5) + 0.85 * pulso) + pulso * 0.15, 0, 1)


# ---------- natureza ----------
def oceano(t, x, cor, mem):
    a = 0.5 + 0.25 * np.sin(PI2 * (x - t * 0.16)) + 0.25 * np.sin(PI2 * (2 * x + t * 0.11) + 1.3)
    espuma = np.clip((a - 0.82) * 5, 0, 1)[:, None]
    return np.clip(_mistura(_c(0, 0.02, 0.28), _c(0, 0.42, 0.75), a[:, None]) + espuma * _c(0.35, 0.40, 0.25), 0, 1)


def tempestade(t, x, cor, mem):
    nuvem = 0.35 + 0.25 * np.sin(PI2 * (x + t * 0.07)) + 0.2 * np.sin(PI2 * (2 * x - t * 0.05))
    q = _c(0.02, 0.05, 0.30) * np.clip(nuvem, 0.08, 1)[:, None]
    vez = np.floor(t / 1.7)
    if _acaso(vez, 9.0) < 0.62:
        d = t - vez * 1.7 - 0.8 * _acaso(vez, 2.0)
        if d >= 0:                                  # um clarão e um eco mais fraco
            luz = np.exp(-d * 9) + (0.45 * np.exp(-(d - 0.35) * 8) if d > 0.35 else 0)
            q = q + luz * _c(0.75, 0.82, 1.0) * (0.25 + 0.75 * _ponto(x, _acaso(vez, 4.0), 0.28))
    return np.clip(q, 0, 1)


def vagalumes(t, x, cor, mem):
    return np.clip(_c(0, 0.035, 0.008) + _brilhos(t, x, 0.45, 0.42) * _c(0.75, 0.80, 0.04), 0, 1)


def por_do_sol(t, x, cor, mem):
    k = (0.35 + 0.6 * np.sin(PI2 * (x - t * 0.06)))[:, None]
    meio = (0.5 + 0.5 * np.sin(PI2 * (x + t * 0.045) + 2.0))[:, None]
    return _mistura(_mistura(_c(1.0, 0.22, 0.0), _c(0.95, 0.05, 0.16), k), _c(0.28, 0.02, 0.55), meio * 1.5 - 0.65)


def galaxia(t, x, cor, mem):
    k = (0.5 + 0.5 * np.sin(PI2 * (x - t * 0.09) + np.sin(t * 0.3)))[:, None]
    return np.clip(_mistura(_c(0.02, 0.02, 0.32), _c(0.34, 0.0, 0.50), k) + _brilhos(t, x, 0.8, 0.22, 11) * 0.85, 0, 1)


def vulcao(t, x, cor, mem):
    f = t % 4.5
    chama = 0.5 + 0.25 * np.sin(PI2 * x * 2 + t * 3.1) + 0.25 * np.sin(PI2 * x * 3 - t * 4.3)
    q = _c(0.30, 0.012, 0) * (0.4 + 0.6 * chama)[:, None]
    if f > 2.6:                                     # sobe dos dois lados e esfria
        k = f - 2.6
        v = np.clip((k * 1.5 - _volta(x)) * 8, 0, 1) * np.exp(-max(k - 0.4, 0) * 2.2)
        q = q + v[:, None] * (_c(0.75, 0.22, 0.01) * (0.6 + 0.4 * chama)[:, None])
    return np.clip(q, 0, 1)


def neve(t, x, cor, mem):
    return np.clip(_c(0.03, 0.07, 0.20) + _brilhos(t, x, 0.7, 0.45, 23) * _c(0.80, 0.90, 1.0), 0, 1)


def brasas(t, x, cor, mem):
    i = np.round(x * 997)
    v = 0.5 + 0.5 * np.sin(t * (0.7 + 0.9 * _acaso(i, 1.0)) + PI2 * _acaso(i, 2.0))
    v = v[:, None]
    return np.clip(v ** 1.3 * 0.95 + 0.05, 0, 1) * _mistura(_c(0.7, 0.01, 0), _c(1.0, 0.17, 0.0), v)


# ---------- neon ----------
def cyberpunk(t, x, cor, mem):
    k = (0.5 + 1.6 * np.sin(PI2 * (x - t * 0.22)))[:, None]
    q = _mistura(_c(1.0, 0.0, 0.42), _c(0.0, 0.55, 1.0), k)
    return q * (0.75 + 0.25 * np.sin(PI2 * (3 * x + t * 0.8)))[:, None]


def algodao(t, x, cor, mem):
    return _mistura(_c(1.0, 0.16, 0.42), _c(0.14, 0.48, 1.0), (0.5 + 0.6 * np.sin(PI2 * (x + t * 0.12)))[:, None])


def matrix(t, x, cor, mem):
    q = np.zeros((x.size, 3))
    for vel, onde in ((0.55, 0.0), (0.83, 0.37), (0.38, 0.71)):
        p = t * vel + onde
        q = np.maximum(q, _c(0.0, 0.75, 0.05) * _cauda(x, p, 11) + _c(0.35, 0.25, 0.30) * _ponto(x, p, 0.05))
    return np.clip(q + _c(0, 0.02, 0), 0, 1)


def policia(t, x, cor, mem):
    """Metade vermelha e metade azul, que trocam de lado; no máximo 2 clarões por segundo."""
    lado = np.sin(PI2 * x + (np.pi if (t * 0.9) % 1.0 < 0.5 else 0.0) + 0.01)[:, None]
    pulso = 0.30 + 0.70 * abs(np.sin(np.pi * t * 1.8)) ** 0.8
    return np.where(lado > 0, _c(1.0, 0.0, 0.0), _c(0.0, 0.03, 1.0)) * pulso


def toxico(t, x, cor, mem):
    a = 0.5 + 0.3 * np.sin(PI2 * (x - t * 0.25)) + 0.2 * np.sin(PI2 * (3 * x + t * 0.35))
    bolha = _brilhos(t, x, 1.1, 0.18, 41)
    return np.clip(_c(0.06, 0.95, 0.0) * (a ** 2)[:, None] + bolha * _c(0.65, 0.65, 0.0) + _c(0.02, 0.05, 0), 0, 1)


def plasma(t, x, cor, mem):
    a = np.sin(PI2 * x + t * 1.1) + np.sin(PI2 * 2 * x - t * 0.8) + np.sin(t * 0.5)
    return hsv(0.72 + a * 0.16 + t * 0.03, 1.0, 0.7 + 0.3 * np.sin(PI2 * x - t * 1.6))


def confete(t, x, cor, mem):
    i = np.round(x * 997)
    vez = np.floor(t * 1.2 + _acaso(i + 57, 3.0))
    return hsv(_acaso(i, vez % 1000 + 0.5), 1.0, 1.0) * np.clip(_brilhos(t, x, 1.2, 0.75, 57), 0.0, 1)


def holograma(t, x, cor, mem):
    h = 0.62 + 0.20 * np.sin(PI2 * x + t * 0.8) + 0.12 * np.sin(PI2 * 2 * x - t * 1.3)
    reflexo = _ponto(x, t * 0.35, 0.12)
    return np.clip(hsv(h, 0.72, 0.75) + reflexo * 0.55, 0, 1)


def natal(t, x, cor, mem):
    p = (x - t * 0.12) % 1.0
    q = np.where((np.floor(p * 4 + 1e-6) % 2 == 0)[:, None], _c(1.0, 0.0, 0.0), _c(0.0, 0.55, 0.02))
    return np.clip(q * 0.85 + _brilhos(t, x, 0.9, 0.22, 73) * _c(0.8, 0.6, 0.35), 0, 1)


def brasil(t, x, cor, mem):
    cores = np.array([[0.0, 0.55, 0.03], [1.0, 0.42, 0.0], [0.0, 0.04, 0.85]])
    p = ((x - t * 0.18) % 1.0) * 3
    i = np.floor(p).astype(int) % 3
    k = np.clip((p % 1.0 - 0.75) / 0.25, 0, 1)[:, None]
    return _mistura(cores[i], cores[(i + 1) % 3], k)


# ---------- calmos ----------
def tinta(t, x, cor, mem):
    """Gotas de tinta que caem, espirram e se misturam na cor de baixo."""
    q, soma, forte = np.zeros((x.size, 3)), 1e-9, 0.0
    for k in range(4):
        f = t * 0.35 + k / 4
        vez = np.floor(f)
        f -= vez
        onde, h = _acaso(k + 1.0, vez % 1000), _acaso(k + 7.0, vez % 1000)
        v = _ponto(x, onde + f * 0.15, 0.05 + 0.22 * f ** 0.5) * np.sin(np.pi * f) ** 0.7
        q, soma, forte = q + hsv(h, 1.0, 1.0) * v ** 5, soma + v ** 5, np.maximum(forte, v)
    return q / soma * forte                         # vence a gota mais forte: as cores não desbotam


def sonho(t, x, cor, mem):
    a = 0.5 + 0.5 * np.sin(PI2 * x + t * 0.5 + 0.8 * np.sin(t * 0.23))
    b = 0.5 + 0.5 * np.sin(PI2 * 2 * x - t * 0.35)
    q = _mistura(_mistura(_c(1.0, 0.20, 0.01), _c(0.85, 0.07, 0.35), a[:, None]), _c(0.26, 0.02, 0.60), (b * 0.75)[:, None])
    return q * (0.85 + 0.15 * np.sin(t * 0.9 + PI2 * x))[:, None]


def retro_pastel(t, x, cor, mem):
    c = np.floor(x * 12 + 1e-6) / 12                # curvas em degraus, como pixels
    a = 0.5 + 0.5 * np.sin(PI2 * c - t * 0.8)
    b = 0.5 + 0.5 * np.sin(PI2 * 2 * c + t * 0.5)
    return _mistura(_mistura(_c(1.0, 0.24, 0.45), _c(0.20, 0.55, 1.0), a[:, None]), _c(0.30, 0.90, 0.55), (b ** 3 * 0.7)[:, None])


def mar_tranquilo(t, x, cor, mem):
    a = 0.5 + 0.5 * np.sin(PI2 * (x - t * 0.07))
    return _mistura(_c(0.0, 0.10, 0.42), _c(0.03, 0.62, 0.48), a[:, None]) * (0.8 + 0.2 * np.sin(t * 0.7))


def agua_calma(t, x, cor, mem):
    """Uma gota de vez em quando faz ondas na água parada."""
    vez = np.floor(t / 3.2)
    f = t / 3.2 - vez
    d = _volta(x - _acaso(vez, 6.0))
    anel = np.exp(-((d - f * 0.75) / 0.07) ** 2) + 0.5 * np.exp(-((d - f * 0.75 + 0.16) / 0.06) ** 2)
    return np.clip(_c(0.0, 0.12, 0.30) + (anel * (1 - f))[:, None] * _c(0.22, 0.62, 0.65), 0, 1)


def pessego(t, x, cor, mem):
    a = 0.5 + 0.5 * np.sin(PI2 * (x - t * 0.09) + 0.6 * np.sin(t * 0.4))
    return _mistura(_c(1.0, 0.17, 0.05), _c(1.0, 0.40, 0.17), a[:, None]) * (0.82 + 0.18 * np.sin(t * 0.8))


def boreal(t, x, cor, mem):
    a = np.sin(PI2 * x + t * 0.5) + 0.6 * np.sin(PI2 * 2 * x - t * 0.33)
    k = np.clip(0.5 + 0.35 * np.sin(PI2 * x - t * 0.27 + 1.0) + 0.15 * a, 0, 1)
    v = np.clip(0.45 + 0.32 * a, 0.08, 1)
    q = _mistura(_c(0.0, 0.70, 0.28), _c(0.30, 0.05, 0.85), k[:, None]) * v[:, None]
    return np.clip(q + _brilhos(t, x, 0.6, 0.10, 91) * 0.6, 0, 1)


def plancton(t, x, cor, mem):
    """Luzes vivas que passeiam devagar, cada uma pulsando no seu tempo."""
    q = np.broadcast_to(_c(0.0, 0.015, 0.10), (x.size, 3))
    for k in range(3):
        p = k / 3 + 0.16 * np.sin(t * (0.31 + 0.07 * k) + k * 2) + t * 0.05
        pulso = 0.45 + 0.55 * np.sin(t * (0.9 + 0.17 * k) + k * 2.1) ** 2
        q = q + _c(0.02, 0.50, 0.95) * pulso * (_ponto(x, p, 0.07) + 0.35 * _cauda(x, p, 8))
    return np.clip(q, 0, 1)


def agua_viva(t, x, cor, mem):
    """Contrai rápido e solta devagar, mudando de azul para verde, roxo e rosa."""
    f = (t * 0.42) % 1.0
    aperto = np.sin(np.pi * f ** 0.6) ** 2
    q = np.broadcast_to(_c(0.02, 0.0, 0.10), (x.size, 3))
    for k in (0, 1):
        h = 0.62 + 0.26 * np.sin(t * 0.21 + k * 1.9)
        q = q + hsv(h, 0.95, 1.0) * _ponto(x, t * 0.06 + k / 2, 0.19 - 0.11 * aperto) * (0.40 + 0.60 * aperto)
    return np.clip(q, 0, 1)


def nascer_arcoiris(t, x, cor, mem):
    """O arco-íris sobe pelos dois lados, enche e recomeça."""
    f = (t * 0.22) % 1.0
    d = _volta(x - 0.5) * 2
    v = np.clip((f * 1.7 - d) * 5, 0, 1) * np.clip((1 - f) * 5, 0, 1)
    return hsv(d * 0.8 - t * 0.05, 1.0, 0.03 + 0.97 * v)


def metamorfo(t, x, cor, mem):
    """Uma forma só, que anda, estica, encolhe e troca de cor."""
    larg = 0.16 + 0.09 * np.sin(t * 0.9) + 0.05 * np.sin(t * 2.3)
    p = t * 0.11 + 0.14 * np.sin(t * 0.7)
    forma = np.exp(-(_volta(x - p) / larg) ** 4)
    return hsv(t * 0.06 + 0.25 * _volta(x - p), 1.0, 0.03 + 0.97 * forma)


def mar_neon(t, x, cor, mem):
    """Peixes rosa e ciano cruzando uma água azul elétrica."""
    q = _mistura(_c(0.0, 0.02, 0.30), _c(0.07, 0.0, 0.42), (0.5 + 0.5 * np.sin(PI2 * (x + t * 0.1)))[:, None])
    q = q + _c(1.0, 0.0, 0.40) * _cauda(x, t * 0.33, 10) + _c(0.0, 0.65, 0.60) * _cauda(-x, t * 0.24 + 0.3, 10)
    return np.clip(q, 0, 1)


# ---------- arcade ----------
def aneis_de_fogo(t, x, cor, mem):
    """Um anel vermelho e um amarelo em sentidos contrários; onde se cruzam, estoura."""
    a = np.exp(-(_volta(x - t * 0.38) / 0.17) ** 2)[:, None]
    b = np.exp(-(_volta(x + t * 0.30) / 0.17) ** 2)[:, None]
    return np.clip(_c(0.16, 0.004, 0) + a * _c(1.0, 0.01, 0.0) + b * _c(0.95, 0.30, 0.0) + (a * b) * _c(0.4, 0.65, 0.30), 0, 1)


def glitch(t, x, cor, mem):
    """Pedaços rosa, verdes e roxos que saltam, com falhas curtas."""
    bloco = np.floor(x * 8 + 1e-6)
    vez = np.floor(t * 2.6 + _acaso(bloco, 8.0))
    cores = np.array([[1.0, 0.0, 0.42], [0.08, 0.95, 0.05], [0.30, 0.0, 0.85], [0.03, 0.0, 0.06]])
    q = cores[(_acaso(bloco + 1, vez % 997) * 4).astype(int) % 4]
    rasgo = _ponto(x, _acaso(np.floor(t * 1.3), 12.0), 0.08) * float((t * 1.3) % 1.0 < 0.25)
    return np.clip(q * (0.65 + 0.35 * np.sin(PI2 * x * 2 + t * 9))[:, None] + rasgo * 0.7, 0, 1)


def farol(t, x, cor, mem):
    """Um feixe forte varre a escuridão e acende a névoa por onde passa."""
    p = t * 0.32
    nevoa = (0.5 + 0.5 * np.sin(PI2 * 2 * x + t * 0.2))[:, None]
    feixe = _ponto(x, p, 0.09)
    q = _mistura(_c(0.05, 0.0, 0.16), _c(0.14, 0.0, 0.14), nevoa) + _cauda(x, p, 4) * _mistura(_c(0.28, 0.0, 0.75), _c(0.85, 0.0, 0.42), nevoa)
    return np.clip(q + feixe * 0.8 + _brilhos(t, x, 0.5, 0.08, 31) * 0.35, 0, 1)


def azulejos(t, x, cor, mem):
    """Mosaico simétrico em que as peças viram uma por vez."""
    cores = np.array([[1.0, 0.16, 0.0], [0.0, 0.42, 0.65], [0.45, 0.0, 0.70], [1.0, 0.42, 0.02]])
    d = np.floor(_volta(x + 1 / 16) * 8 + 1e-6)     # os dois lados são espelho um do outro
    f = t * 0.6 + d * 0.22
    vez = np.floor(f)
    k = f - vez
    q = cores[((vez + d) % 4).astype(int)]
    return q * np.clip(np.minimum(k, 1 - k) * 9, 0.04, 1)[:, None]


def cristais(t, x, cor, mem):
    """Gemas ciano atravessando anéis de energia roxa."""
    anel = (0.5 + 0.5 * np.sin(PI2 * 3 * x - t * 2.0))[:, None]
    q = _c(0.24, 0.0, 0.60) * (0.15 + 0.6 * anel)
    for k in range(3):
        lampejo = 0.55 + 0.45 * np.sin(t * 1.7 + k * 2.4)
        q = q + _c(0.0, 0.85, 0.90) * lampejo * _ponto(x, k / 3 - t * 0.10, 0.055)
    return np.clip(q, 0, 1)


def asteroides(t, x, cor, mem):
    """Um tiro ciano corre até o asteroide, que explode em laranja."""
    vez = np.floor(t / 1.9)
    f = t - vez * 1.9
    alvo = 0.25 + 0.55 * _acaso(vez, 14.0)
    q = np.broadcast_to(_c(0.01, 0.0, 0.07), (x.size, 3))
    voo = alvo / 0.9
    if f < voo:
        q = q + _c(0.30, 0.02, 0.60) * _ponto(x, alvo, 0.07) + _c(0.05, 0.85, 1.0) * _ponto(x, f * 0.9, 0.05)
    else:
        k = (f - voo) / (1.9 - voo)
        onda = np.exp(-((_volta(x - alvo) - k * 0.35) / 0.08) ** 2)[:, None] * (1 - k) ** 1.5
        q = q + _c(1.0, 0.25, 0.0) * onda + _c(1.0, 0.8, 0.45) * _ponto(x, alvo, 0.10) * np.exp(-k * 7)
    return np.clip(q, 0, 1)


def enxame(t, x, cor, mem):
    """Muitos pontos seguindo o mesmo caminho, juntando e espalhando."""
    centro = t * 0.16 + 0.22 * np.sin(t * 0.55)
    abre = 0.055 + 0.05 * np.sin(t * 0.8)
    q = np.broadcast_to(_c(0.0, 0.0, 0.03), (x.size, 3))
    for k in range(6):
        p = centro + (k - 2.5) * abre + 0.03 * np.sin(t * 2.1 + k * 1.7)
        q = q + _mistura(_c(0.0, 0.45, 0.95), _c(1.0, 0.03, 0.05), k / 5) * 0.75 * _ponto(x, p, 0.045)
    return np.clip(q, 0, 1)


def bolinha(t, x, cor, mem):
    """Quica nas pontas; a cada batida, muda de cor."""
    f = t * 0.75
    q = np.zeros((x.size, 3))
    for k in range(5):
        g = f - k * 0.035
        pos = 0.06 + 0.88 * (1 - abs(2 * (g % 1.0) - 1) ** 2)
        q = np.maximum(q, hsv(np.floor(f) * 0.17, 1.0, 1.0) * (np.exp(-((x - pos) / 0.07) ** 2) * 0.62 ** k)[:, None])
    return q


def drones(t, x, cor, mem):
    """Quatro luzes em formação, que abrem, fecham e trocam de cor juntas."""
    abre = 0.5 - 0.5 * np.cos(t * 0.7)
    tom = _mistura(_c(0.0, 0.60, 0.90), _c(0.75, 0.75, 0.85), 0.5 + 0.5 * np.sin(t * 0.35))
    q = np.zeros((x.size, 3))
    for k in range(4):
        q = q + tom * _ponto(x, t * 0.13 + (k - 1.5) * (0.07 + 0.18 * abre), 0.045)
    luz = max(0.0, np.sin(t * 3.2)) ** 6            # lanterna vermelha do primeiro
    return np.clip(q + luz * _c(1.0, 0, 0) * _ponto(x, t * 0.13 - 1.5 * (0.07 + 0.18 * abre), 0.06), 0, 1)


def hidrogenio(t, x, cor, mem):
    """Um elétron em volta do núcleo, com as quatro cores de luz que o hidrogênio emite."""
    cores = np.array([[1.0, 0.0, 0.02], [0.0, 0.60, 0.75], [0.04, 0.02, 1.0], [0.28, 0.0, 0.85]])
    f = t * 0.4
    k = np.clip((f % 1.0 - 0.85) / 0.15, 0, 1)
    tom = _mistura(cores[int(f) % 4], cores[(int(f) + 1) % 4], k)
    return np.clip(tom * (0.10 + 0.05 * np.sin(t * 3) + 0.9 * _cauda(x, t * 0.9, 6)) + _ponto(x, t * 0.9, 0.05) * 0.35, 0, 1)


def modo_gamer(t, x, cor, mem):
    """Vermelho, verde e azul em perseguição."""
    cauda = [_cauda(x, t * 0.75 + k / 3, 13) for k in range(3)]
    return np.clip(cauda[0] * _c(1, 0, 0) + cauda[1] * _c(0, 0.75, 0) + cauda[2] * _c(0, 0.02, 1), 0, 1)


def barra(t, x, cor, mem):
    """Uma barra de luz passa de ventoinha em ventoinha; a cada passagem, troca de cor.
    Cada LED acende conforme o quanto a barra o cobre: anda liso mesmo com poucos LEDs."""
    larg = min(max(mem.get("largura", 0.3), 0.1), 0.8)
    pos = np.unique(x)
    passo = min(max((pos[-1] - pos[0]) / max(pos.size - 1, 1), 0.03), 0.2)      # tamanho de um LED
    f = t * 0.5 - x                                 # quanto a ponta já passou de cada LED
    volta = np.floor(f)
    f = f - volta

    def coberto(inicio):
        return np.clip(np.minimum(f + passo / 2, inicio + larg) - np.maximum(f - passo / 2, inicio), 0, None)[:, None] / passo
    agora, chegando = coberto(0.0), coberto(1.0)
    par, segunda = (volta % 2 == 0)[:, None], _segunda(cor, mem)
    return (np.where(par, cor, segunda) * agora + np.where(par, segunda, cor) * chegando
            + mem.get("fundo", np.zeros(3)) * (1 - agora - chegando))


def _para_um(func):
    """Fita e teclado têm um ponto só: mostram a média do anel, senão ficariam piscando."""
    @functools.wraps(func)
    def f(t, x, cor, mem):
        if x.size > 1:
            return np.clip(func(t, x, cor, mem), 0, 1)
        m = func(t, RODA, cor, mem).mean(axis=0)
        return np.clip(m * min(2.2, 1 / max(m.max(), 1e-6)), 0, 1)[None]
    return f


def _um_de_duas(func):
    """Num ponto só, a média das duas cores seria uma terceira: passa de uma para a outra."""
    @functools.wraps(func)
    def f(t, x, cor, mem):
        if x.size > 1 or func is alternar:
            return np.clip(func(t, x, cor, mem), 0, 1)
        return _mistura(cor, _segunda(cor, mem), 0.5 + 0.9 * np.sin(t * 1.5))[None]
    return f


BARRA_PASSANDO = "pc-barra"                       # o único com largura e cor de fundo
# categoria -> [(chave, nome, função, usa a cor escolhida?)]
_LISTA = {
    "2 cores": [("pc-encontro", "Encontro", encontro, True), ("pc-perseguicao", "Perseguição", perseguicao, True),
                ("pc-preencher", "Preencher", preencher, True), ("pc-choque", "Choque", choque, True),
                ("pc-metades", "Metades", metades, True), ("pc-pendulo", "Pêndulo", pendulo, True),
                ("pc-listras", "Listras", listras, True), ("pc-alternar", "Alternar", alternar, True),
                ("pc-faiscas2", "Faíscas", faiscas_duas, True), ("pc-cometas", "Dois cometas", cometas, True),
                ("pc-duascores", "Degradê", duas_cores, True), (BARRA_PASSANDO, "Barra passando", barra, True)],
    "Giro": [("pc-helice", "Hélice", helice, True),
             ("pc-turbina", "Turbina", turbina, True), ("pc-cometacor", "Cometa color", cometa_colorido, False),
             ("pc-colisao", "Colisão", colisao, True), ("pc-radar", "Radar", radar, True),
             ("pc-carregando", "Carregando", carregando, True), ("pc-ponteiro", "Ponteiro", ponteiro, True),
             ("pc-ondasuave", "Onda suave", onda_suave, True),
             ("pc-reator", "Reator", reator, True)],
    "Natureza": [("pc-oceano", "Oceano", oceano, False), ("pc-tempestade", "Tempestade", tempestade, False),
                 ("pc-vagalumes", "Vaga-lumes", vagalumes, False), ("pc-pordosol", "Pôr do sol", por_do_sol, False),
                 ("pc-galaxia", "Galáxia", galaxia, False), ("pc-vulcao", "Vulcão", vulcao, False),
                 ("pc-neve", "Neve", neve, False), ("pc-brasas", "Brasas", brasas, False)],
    "Neon": [("pc-cyberpunk", "Cyberpunk", cyberpunk, False), ("pc-algodao", "Algodão-doce", algodao, False),
             ("pc-matrix", "Matrix", matrix, False), ("pc-policia", "Polícia", policia, False),
             ("pc-toxico", "Tóxico", toxico, False), ("pc-plasma", "Plasma", plasma, False),
             ("pc-confete", "Confete", confete, False), ("pc-holograma", "Holograma", holograma, False),
             ("pc-natal", "Natal", natal, False), ("pc-brasil", "Brasil", brasil, False)],
    "Calmos": [("pc-tinta", "Tinta", tinta, False), ("pc-sonho", "Sonho lofi", sonho, False),
               ("pc-retropastel", "Retrô pastel", retro_pastel, False), ("pc-martranquilo", "Mar tranquilo", mar_tranquilo, False),
               ("pc-aguacalma", "Água calma", agua_calma, False), ("pc-pessego", "Pêssego", pessego, False),
               ("pc-boreal", "Boreal", boreal, False), ("pc-plancton", "Plâncton", plancton, False),
               ("pc-aguaviva", "Água-viva", agua_viva, False), ("pc-nascer", "Arco nascente", nascer_arcoiris, False),
               ("pc-metamorfo", "Metamorfo", metamorfo, False), ("pc-marneon", "Mar neon", mar_neon, False)],
    "Arcade": [("pc-aneisfogo", "Anéis de fogo", aneis_de_fogo, False), ("pc-glitch", "Glitch", glitch, False),
               ("pc-farol", "Farol", farol, False), ("pc-azulejos", "Azulejos", azulejos, False),
               ("pc-cristais", "Cristais", cristais, False), ("pc-asteroides", "Asteroides", asteroides, False),
               ("pc-enxame", "Enxame", enxame, False), ("pc-bolinha", "Bolinha", bolinha, False),
               ("pc-drones", "Drones", drones, False), ("pc-hidrogenio", "Hidrogênio", hidrogenio, False),
               ("pc-gamer", "Modo gamer", modo_gamer, False)],
}
CATEGORIAS = {c: [e[0] for e in l] for c, l in _LISTA.items()}
DUAS = frozenset(CATEGORIAS["2 cores"])         # usam também a segunda cor (mem["cor2"])
NOVOS = {k: (nome, (_um_de_duas if k in DUAS else _para_um)(f), usa, None) for l in _LISTA.values() for k, nome, f, usa in l}
# instante que melhor mostra o efeito na miniatura do painel
MINIATURA = {BARRA_PASSANDO: 2.3, "pc-colisao": 0.75, "pc-vulcao": 3.1, "pc-reator": 0.45, "pc-carregando": 1.3, "pc-turbina": 3.6,
             "pc-policia": 0.28, "pc-radar": 2.0, "pc-ponteiro": 1.6, "pc-helice": 0.2, "pc-encontro": 0.75, "pc-choque": 1.25, "pc-pendulo": 1.0,
             "pc-nascer": 2.9, "pc-asteroides": 0.35, "pc-azulejos": 0.7, "pc-drones": 3.2, "pc-aneisfogo": 0.9}
# cor parecida, para aparelhos que só aceitam cor fixa
COR_PARECIDA = {"pc-oceano": "#0080FF", "pc-tempestade": "#2040FF", "pc-vagalumes": "#B0D020", "pc-pordosol": "#FF5040",
                "pc-galaxia": "#7020FF", "pc-vulcao": "#FF3000", "pc-neve": "#B3DBFF", "pc-brasas": "#FF4000",
                "pc-cyberpunk": "#FF00B0", "pc-algodao": "#FF70C0", "pc-matrix": "#00E040", "pc-policia": "#FF0000",
                "pc-toxico": "#40FF00", "pc-natal": "#FF0000", "pc-brasil": "#00C030", "pc-fogo": "#FF5000",
                "pc-gelo": "#D9EEFF", "pc-sonho": "#FF5080", "pc-retropastel": "#FF80B0", "pc-martranquilo": "#20A0C0",
                "pc-aguacalma": "#3090D0", "pc-pessego": "#FF8050", "pc-boreal": "#30E0A0", "pc-plancton": "#20B0FF",
                "pc-aguaviva": "#8050FF", "pc-marneon": "#FF00B0", "pc-aneisfogo": "#FF4000", "pc-glitch": "#FF00B0",
                "pc-farol": "#9030FF", "pc-azulejos": "#FF6A00", "pc-cristais": "#20E0FF", "pc-asteroides": "#6020FF",
                "pc-enxame": "#20B0FF", "pc-drones": "#30D0FF", "pc-hidrogenio": "#FF2020", "pc-gamer": "#FF0000"}
