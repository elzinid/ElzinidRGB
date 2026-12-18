"""Efeitos animados pelo PC, sincronizados entre os dispositivos (código próprio).

Cada efeito é uma função (t, x, cor, mem) -> array (n, 3) de 0 a 1:
  t    tempo em segundos (já com a velocidade aplicada)
  x    posição de cada LED, de 0 a 1
  cor  cor escolhida no painel (3 valores de 0 a 1)
  mem  dicionário da zona: "grupo" do aparelho e o estado do efeito
"""
import numpy as np

_rng = np.random.default_rng()
VENTOINHAS, BARRA, TECLADO = 0, 1, 2              # grupos de aparelhos
GELO = np.array([0.70, 0.86, 1.0])
BRANCO = np.array([0.82, 0.90, 1.0])
VERMELHO = np.array([1.0, 0.04, 0.02])


def hsv(h, s=1.0, v=1.0):
    h = np.asarray(h, float)[..., None]
    k = (np.array([5.0, 3.0, 1.0]) + h * 6) % 6
    v = np.broadcast_to(np.asarray(v, float), h.shape[:-1])[..., None]
    s = np.broadcast_to(np.asarray(s, float), h.shape[:-1])[..., None]
    return v - v * s * np.clip(np.minimum(k, 4 - k), 0, 1)


def onda(t, x, cor, mem):
    return hsv(x - t * 0.25)


def ciclo(t, x, cor, mem):
    return hsv(np.full(x.shape, t * 0.08))


def fogo(t, x, cor, mem):
    n = (np.sin(x * 23 + t * 7.1) + np.sin(x * 41 - t * 9.7) + np.sin(x * 11 + t * 4.3)) / 6 + 0.5
    n = np.clip(n * (0.85 + 0.15 * np.sin(t * 13.0)), 0, 1)
    return np.stack([0.35 + 0.65 * n, 0.45 * n ** 2, 0.04 * n ** 4], axis=1)


def meteoro(t, x, cor, mem):
    atras = (t * 0.6 - x) % 1.0                     # distância até a cabeça
    cauda = np.exp(-atras * 7)[:, None]
    cabeca = np.exp(-atras * 45)[:, None]
    return np.clip(cor * cauda + cabeca * 0.6, 0, 1)


def vai_e_vem(t, x, cor, mem):
    pos = 0.5 - 0.5 * np.cos(t * 2.2)
    return cor * np.exp(-((x - pos) * 8) ** 2)[:, None]


def aurora(t, x, cor, mem):
    a = np.sin(x * 5 + t * 0.7) + np.sin(x * 9 - t * 0.5)
    b = 0.5 + 0.5 * np.sin(x * 7 + t * 0.9 + np.sin(t * 0.3) * 2)
    return hsv(0.45 + 0.14 * a, 0.9, 0.25 + 0.75 * b)


def lava(t, x, cor, mem):
    a = np.sin(x * 6 + t * 0.8) + np.sin(x * 10 - t * 1.1) + np.sin(t * 0.6)
    return hsv(0.93 + 0.09 * a, 1.0, 0.6 + 0.4 * np.sin(x * 4 - t * 0.9) ** 2)


def _faiscas(t, x, mem, por_segundo, queda):
    """Brilhos aleatórios que apagam aos poucos."""
    b = mem.get("b")
    if b is None or b.shape != x.shape:
        b = np.zeros(x.shape)
    dt = min(max(t - mem.get("t", t), 0), 0.5)
    b = b * np.exp(-dt * queda)
    b[_rng.random(x.shape) < por_segundo * dt] = 1.0
    mem["b"], mem["t"] = b, t
    return b[:, None]


def estrelas(t, x, cor, mem):
    return np.clip(cor * 0.08 + _faiscas(t, x, mem, 0.35, 1.8) * (cor * 0.5 + 0.5), 0, 1)


def chuva(t, x, cor, mem):
    return cor * _faiscas(t, x, mem, 0.6, 3.5)


def batimento(t, x, cor, mem):
    f = t % 1.2
    v = np.exp(-((f - 0.12) * 14) ** 2) + 0.65 * np.exp(-((f - 0.40) * 11) ** 2)
    return np.broadcast_to(cor * min(1.0, 0.06 + v), (x.size, 3))


def gelo(t, x, cor, mem):
    """Tudo em branco gelo parado; só na barra correm riscos de luz."""
    if mem.get("grupo") != BARRA:
        return np.broadcast_to(GELO, (x.size, 3))
    atras = (t * 0.55 - x * 1.5) % 1.0
    return GELO * (0.30 + 0.70 * np.exp(-atras * 5))[:, None]


def risco(t, x, cor, mem):
    """Cor fixa e um risco branco que dá a volta nas ventoinhas e depois cruza a barra (3 s)."""
    base = VERMELHO if cor.min() > 0.4 else cor         # branco sobre branco não aparece
    inicio = {VENTOINHAS: 0.0, BARRA: 1.4}.get(mem.get("grupo"))
    if inicio is None:
        return np.broadcast_to(base, (x.size, 3))
    meio = ((t - inicio) % 3.0) / 1.6 * 1.5 - 0.25      # entra e sai por completo
    k = _suave((0.24 - np.abs(x - meio)) / 0.12)[:, None]
    return base * (1 - k) + BRANCO * k


def _respirar(t, x, cor, mem):
    return np.broadcast_to(cor * (0.03 + 0.97 * (0.5 - 0.5 * np.cos(t * 1.6)) ** 2), (x.size, 3))


def _piscar(t, x, cor, mem):
    return np.broadcast_to(cor * float(t % 1.0 < 0.5), (x.size, 3))


# Versões feitas pelo PC dos efeitos dos aparelhos, para quando há conectores com
# ordens de cor diferentes. Não aparecem no painel.
COPIAS = {
    "respirar": ("Respirando", _respirar, True, (2, 2, False)),
    "piscar": ("Piscando", _piscar, True, (2, 0, False)),
    "arco-iris": ("Arco-íris", onda, False, (4, 2, True)),
}

# chave: (nome, função, usa a cor escolhida?, modo interno do teclado ou None = cor ao vivo)
# modo interno: (modo, velocidade 0 rápido..4 lento, arco-íris?)
EFEITOS_PC = {
    "pc-gelo": ("Branco gelo", gelo, False, None),
    "pc-risco": ("Risco de luz", risco, True, None),
    "pc-onda": ("Onda arco-íris", onda, False, (4, 2, True)),
    "pc-ciclo": ("Ciclo de cores", ciclo, False, None),
    "pc-fogo": ("Fogo", fogo, False, None),
    "pc-lava": ("Lava", lava, False, None),
    "pc-aurora": ("Aurora", aurora, False, (17, 2, True)),
    "pc-meteoro": ("Meteoro", meteoro, True, (12, 1, False)),
    "pc-vaievem": ("Vai e vem", vai_e_vem, True, (10, 2, False)),
    "pc-estrelas": ("Estrelas", estrelas, True, (16, 2, False)),
    "pc-chuva": ("Chuva", chuva, True, (6, 2, False)),
    "pc-batimento": ("Batimento", batimento, True, None),
}


def posicoes(n, anel, volta=24):
    """Barra: 0..1 de ponta a ponta. Ventoinhas (anel): 0..1 a cada volta de
    `volta` LEDs. Elas estão em paralelo, então todas mostram a mesma coisa."""
    if n == 1:
        return np.array([0.5])
    return (np.arange(n) % volta) / float(volta) if anel else np.arange(n) / (n - 1.0)


# ---------- efeitos de inicialização ----------
# (t, u, grupo, final) -> (n, 3). u = posição na ventoinha ou na barra (0 a 1);
# final = cores do efeito que vem depois, para a passagem ser suave. Valores acima
# de 1 são o clarão: passam do brilho escolhido, até o limite do LED.
_FAISCAS = (  # (quando, onde, grupo): pulam de um aparelho para outro
    (0.45, 0.10, VENTOINHAS), (0.62, 0.20, BARRA), (0.80, 0.60, VENTOINHAS), (0.98, 0.50, TECLADO),
    (1.14, 0.80, BARRA), (1.30, 0.35, VENTOINHAS), (1.46, 0.50, BARRA), (1.60, 0.50, TECLADO),
    (1.74, 0.85, VENTOINHAS))


def _passagem(t, inicio, dur, atual, final):
    k = min(max((t - inicio) / dur, 0.0), 1.0)
    return atual * (1 - k) + final * k


def intro_relampago(t, u, grupo, final):
    v = np.zeros(u.shape)
    if t < 2.0:
        for quando, onde, g in _FAISCAS:
            if g == grupo and 0 <= t - quando < 0.13:
                dist = np.abs(u - onde)
                if grupo == VENTOINHAS:
                    dist = np.minimum(dist, 1 - dist)       # o anel não tem ponta
                v = np.where(dist < 0.13, 0.9, v)
    elif t < 3.1:                                   # clarão que assenta
        v = v + 0.8 + 2.7 * np.exp(-(t - 2.0) * 7)
    elif t >= 3.3:                                  # a luz redesenha o contorno
        frente = (t - 3.3) / 1.4 * 1.1
        v = np.where(u <= frente, 0.85 + 1.2 * np.exp(-np.maximum(frente - u, 0) * 18), 0.0)
    return _passagem(t, 4.9, 0.9, v[:, None] * BRANCO, final)


def _suave(k):
    k = np.clip(k, 0, 1)
    return k * k * (3 - 2 * k)


def intro_partes(t, u, grupo, final):
    """Cada aparelho acende inteiro e devagar; a barra se enche por último."""
    if grupo == TECLADO:
        v = np.full(u.shape, _suave((t - 0.5) / 1.2))
    elif grupo == VENTOINHAS:
        v = np.full(u.shape, _suave((t - 1.9) / 1.4))
    else:
        v = _suave((t - 3.6 - u * 2.6) / 0.5)
    return _passagem(t, 7.0, 1.2, v[:, None] * GELO, final)


INTROS = {
    "nenhuma": ("Nenhum", None, 0.0),
    "relampago": ("Relâmpago", intro_relampago, 5.8),
    "partes": ("Acender aos poucos", intro_partes, 8.2),
}


def medida(n, volta):
    """Para acertar o tamanho da ventoinha: verde até o penúltimo LED, vermelho no último."""
    i = np.arange(n)
    q = np.zeros((n, 3))
    q[i < volta] = (0, 1, 0)
    q[i == volta - 1] = (1, 0, 0)
    return q
