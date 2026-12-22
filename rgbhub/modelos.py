"""Modelos de ventoinha: onde fica cada LED.

Cada conector pode ter {"modelo": chave, "ventoinhas": n, "passar": bool}. O LED i da fita
é o LED i % leds da ventoinha i // leds, na ordem em que os cabos foram ligados.
Com "paralelo", todas recebem o mesmo sinal: só há LEDs de uma, mas a corrente é a de todas.
"""
import numpy as np

# JM-1: LEDs 0 a 7 no anel de dentro (sentido horário) e 8 a 15 no arco de fora, de cima para baixo.
# (coluna, linha) de cada LED, na ordem do cabo.
_JM1 = ((5, 2), (6, 3), (6, 4), (5, 5), (4, 5), (3, 4), (3, 3), (4, 2),
        (2, 0), (1, 1), (0, 2), (0, 3), (0, 4), (0, 5), (1, 6), (2, 7))

# chave: (nome, posição de cada LED, centro)
MODELOS = {"teucer-jm1": ("Teucer JM-1", _JM1, (4.5, 3.5))}
MAX_VENTOINHAS = 12

# Uma cor por ventoinha, para conferir a quantidade e a ordem dos cabos.
CORES_TESTE = (("vermelha", (1, 0, 0)), ("verde", (0, 1, 0)), ("azul", (0, 0, 1)), ("amarela", (1, .55, 0)),
               ("roxa", (.45, 0, 1)), ("ciano", (0, .8, .8)), ("laranja", (1, .18, 0)), ("rosa", (1, .05, .3)),
               ("branca", (.7, .8, .8)))

# A saída ARGB da placa aguenta 3 A. Conta por alto: 15 mA por cor acesa em cada LED.
AMPERES, POR_COR = 3.0, 0.015


def do_ajuste(ajuste):
    """-> (leds por ventoinha, quantidade, passar de uma para outra?) ou None."""
    m = MODELOS.get(ajuste.get("modelo"))
    if m is None:
        return None
    qtd = 1 if ajuste.get("paralelo") else quantas(ajuste)
    return len(m[1]), qtd, bool(ajuste.get("passar", True))


def quantas(ajuste):
    return max(1, min(MAX_VENTOINHAS, int(ajuste.get("ventoinhas", 1))))


def copias(ajuste):
    """Quantas ventoinhas acendem com cada LED mandado."""
    return quantas(ajuste) if ajuste.get("paralelo") else 1


def total(ajuste):
    d = do_ajuste(ajuste)
    return d[0] * d[1] if d else None


def posicoes(n, ajuste):
    """Posição (0 a 1) de cada um dos n LEDs: o ângulo na ventoinha, ou o lugar na sequência inteira."""
    leds, qtd, passar = do_ajuste(ajuste)
    _, pontos, (cx, cy) = MODELOS[ajuste["modelo"]]
    p = np.array(pontos, float)
    ang = (np.arctan2(p[:, 0] - cx, cy - p[:, 1]) / (2 * np.pi)) % 1.0      # 0 = em cima, sentido horário
    i = np.arange(n)
    x = ang[i % leds]
    return ((i // leds) % qtd + x) / qtd if passar else x


def grupos(conectores):
    """Conectores com modelo escolhido. Cada um é um grupo, que pode ter a própria luz."""
    return sorted(k for k, a in conectores.items() if do_ajuste(a))


def cores_teste(n, ajuste):
    leds, qtd, _ = do_ajuste(ajuste)
    v = np.arange(n) // leds
    q = np.array([c for _, c in CORES_TESTE], float)[v % len(CORES_TESTE)]
    q[v >= qtd] = 0
    return q


def limitar(q, copias=1):
    """Baixa o brilho do conector inteiro quando ele pediria mais corrente do que a placa dá."""
    a = float(np.clip(q, 0, 1).sum()) * POR_COR * copias
    return q * (AMPERES / a) if a > AMPERES else q
