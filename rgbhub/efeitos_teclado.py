"""Efeitos que rodam dentro do próprio teclado (chip RY5088), tecla por tecla.

O PC só manda a escolha uma vez; depois o teclado anima sozinho. Lista de modos, sentidos
e diferenças entre modelos: https://github.com/kayzidev/open-akko (GPL-3.0).
"""
import numpy as np

from .base_efeitos import hsv
from .teclados import LINHA_AKKO, MODELOS

MODO_DESENHO = 13        # uma cor por tecla, pintada em Teclas > Cores
ONDA_4 = ("Direita", "Esquerda", "Baixo", "Cima")
# chave: (nome, modo do chip, sentidos)
EFEITOS = {
    "fixo": ("Cor fixa", 1, ()),
    "respirar": ("Respirando", 2, ()),
    "tec-ciclo": ("Ciclo de cores", 3, ()),
    "tec-pontos": ("Pontos de luz", 6, ()),
    "tec-grade": ("Quadriculado", 16, ()),
    "tec-neve": ("Neve", 17, ()),
    "tec-nevelenta": ("Neve lenta", 19, ()),
    "tec-onda": ("Onda", 4, ONDA_4),
    "tec-serpente": ("Serpente", 7, ("Zigue-zague", "Espiral")),
    "tec-meteoro": ("Meteoros", 18, ()),
    "tec-camadas": ("Camadas", 9, ()),
    "tec-senoide": ("Onda sinuosa", 10, ()),
    "tec-mola": ("Mola", 11, ("Para fora", "Para dentro")),
    "tec-neon": ("Neon", 12, ("Direita", "Esquerda")),
    "tec-giro": ("Giro", 15, ("Anti-horário", "Horário")),
    "tec-letreiro": ("Letreiro", 23, ()),
    "tec-semfim": ("Sem fim", 24, ("Direita", "Esquerda")),
    "tec-ondulacao": ("Ondulação", 5, ()),
    "tec-sombra": ("Rastro", 8, ()),
    "tec-radiante": ("Radiante", 14, ()),
    "tec-desenho": ("Minhas cores", MODO_DESENHO, ("1", "2", "3", "4", "5")),
}
CATEGORIAS = {
    "Calmos": ["fixo", "respirar", "tec-ciclo", "tec-pontos", "tec-grade", "tec-neve", "tec-nevelenta", "tec-desenho"],
    "Movimento": ["tec-onda", "tec-serpente", "tec-meteoro", "tec-camadas", "tec-senoide", "tec-mola", "tec-neon",
                  "tec-giro", "tec-letreiro", "tec-semfim"],
    "Ao digitar": ["tec-ondulacao", "tec-sombra", "tec-radiante"],
}
SO_AKKO = ("tec-letreiro", "tec-semfim")
COM_DESENHO = "Teclado Akko TAC75 HE"
_NOMES_AKKO = {MODELOS[i] for i in LINHA_AKKO}
_ONDA_COMPLETA = {MODELOS[i] for i in (2832, 2836)}


def _akko(nome):
    return nome.removeprefix("Teclado ") in _NOMES_AKKO


def conhece(nome):
    """É um teclado com estes efeitos? (os outros são controlados pelo OpenRGB)"""
    return nome.startswith("Teclado ") and nome.removeprefix("Teclado ") in MODELOS.values()


def disponiveis(nome, categoria):
    return [k for k in CATEGORIAS[categoria] if (_akko(nome) or k not in SO_AKKO) and (nome == COM_DESENHO or k != "tec-desenho")]


def sentidos(nome, k):
    """{texto: número} dos sentidos que este modelo aceita."""
    todos = {t: i for i, t in enumerate(EFEITOS[k][2] if k in EFEITOS else ())}
    if _akko(nome):
        if k == "tec-neon":
            return {}
        if k == "tec-onda" and nome.removeprefix("Teclado ") not in _ONDA_COMPLETA:
            return {t: i for t, i in todos.items() if i >= 2}
    return todos


def usa_cor(nome, k):
    return k not in ("tec-ciclo", "tec-desenho") and not (k == "tec-neon" and _akko(nome))


def modo(nome, e):
    """Escolha do painel -> (modo, velocidade 0 rápido..4 lento, sentido, arco-íris?)."""
    k = e["efeito"]
    s = list(sentidos(nome, k).values())
    sentido = e.get("sentidos", {}).get(k)
    vel = 4 if k == "fixo" else 5 - max(1, min(5, int(e.get("vel_teclado", 3))))
    return (EFEITOS[k][1], vel, sentido if sentido in s else (s or [0])[0],
            bool(e.get("colorido")) or not usa_cor(nome, k))


# ---------- miniaturas ----------
COLUNAS, LINHAS = 15, 5
_V, _U = np.mgrid[0:LINHAS, 0:COLUNAS]
_u, _v = _U / (COLUNAS - 1.0), _V / (LINHAS - 1.0)
_acaso = np.random.default_rng(7).random((LINHAS, COLUNAS))
_raio = np.hypot(_U - 7, (_V - 2) * 1.3)
_ang = np.arctan2((_V - 2) * 1.8, _U - 7) / (2 * np.pi)
_CHEIO = np.ones((LINHAS, COLUNAS))


def _meteoros():
    b = np.zeros((LINHAS, COLUNAS))
    for x, y in ((3, 3), (9, 4), (13, 2)):
        for i in range(4):
            if 0 <= y - i and 0 <= x - i:
                b[y - i, x - i] = 0.75 ** (i * 2)
    return b


def _serpente():
    ordem = np.where(_V % 2 == 0, _U, COLUNAS - 1 - _U) + _V * COLUNAS
    d = 40 - ordem
    return np.where((d >= 0) & (d < 16), 1 - d / 16.0, 0)


# chave -> (brilho de cada tecla, matiz de cada tecla no modo colorido)
_DESENHOS = {
    "fixo": (_CHEIO, _u),
    "respirar": (0.15 + 0.85 * np.sin(_u * np.pi) ** 2, _u),
    "tec-ciclo": (_CHEIO, _u * 0.8),
    "tec-pontos": (np.where(_acaso > 0.72, _acaso, 0.05), _acaso * 7),
    "tec-grade": (np.where((_U // 3 + _V // 2) % 2 == 0, 1.0, 0.25), (_U // 3 * 0.17 + _V // 2 * 0.3)),
    "tec-neve": (np.where((_U * 7 + _V * 3) % 11 < 2, 1.0, 0.05), _u),
    "tec-nevelenta": (np.where((_U * 5 + _V * 8) % 13 < 3, 0.35 + 0.6 * _acaso, 0.05), _acaso),
    "tec-onda": (0.12 + 0.88 * (0.5 + 0.5 * np.sin(_v * 5 + _u * 2)), _v * 0.7 + _u * 0.2),
    "tec-serpente": (_serpente(), _u),
    "tec-meteoro": (_meteoros(), _u),
    "tec-camadas": (np.clip(1.1 - np.abs(_U - 7) / 7.0, 0.05, 1) * np.where(_V % 2, 0.55, 1.0), _v * 0.8),
    "tec-senoide": (np.clip(1.15 - np.abs(_v - 0.5 - 0.42 * np.sin(_u * 9)) * 3, 0.05, 1), _u),
    "tec-mola": (0.08 + 0.92 * (0.5 + 0.5 * np.cos(_raio * 1.5)) ** 2, _raio / 8.0),
    "tec-neon": (np.clip(1.15 - np.abs(_u - 0.55) * 1.6, 0.1, 1), _u),
    "tec-giro": (0.08 + 0.92 * (0.5 + 0.5 * np.cos(_ang * 4 * np.pi)) ** 1.5, _ang),
    "tec-letreiro": (np.where((_U + _V) % 5 < 3, 1.0, 0.08), _u),
    "tec-semfim": (((_U + 4) % 8) / 7.0 * 0.95 + 0.05, _u * 1.5),
    "tec-ondulacao": (np.exp(-((_raio - 4) / 1.0) ** 2) + np.exp(-_raio ** 2 * 2), _raio / 8.0),
    "tec-sombra": (np.exp(-_raio ** 2 * 1.5) + np.where((_U == 3) & (_V == 1), 0.6, 0)
                   + np.where((_U == 11) & (_V == 3), 0.35, 0), _u),
    "tec-desenho": (_CHEIO, _acaso * 5),
    "tec-radiante": (np.where(_V == 2, np.clip(1.1 - np.abs(_U - 7) / 8.0, 0, 1), 0.04), _u),
}


def desenho(k, cor, colorido):
    """(LINHAS, COLUNAS, 3) de 0 a 1: um instante do efeito nas teclas. É ilustrativo."""
    b, h = _DESENHOS[k]
    q = hsv(h) if colorido else np.broadcast_to(cor, (LINHAS, COLUNAS, 3))
    return np.clip(q * b[..., None], 0, 1)
