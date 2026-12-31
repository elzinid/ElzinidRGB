"""LEDs dos teclados com chip RY5088 (Akko, MonsGeek, Ajazz...), direto por HID, sem OpenRGB.

Testado no Akko TAC75 HE (3151:502D). Os outros modelos vêm de teclados.py e só são
aceitos se o próprio teclado informar um id conhecido.

Usa três comandos do firmware RongYuan RY5088: ler (0x87) e gravar (0x07) os
parâmetros de LED, e cor ao vivo (0x0E). O 0x07 grava na memória permanente: só
é enviado quando algo muda, nunca em animação. O 0x0E não grava. (O de cor
por tecla, 0x0C, também grava: fica em teclas.py e só vai quando a pessoa pede.) Formato em
https://github.com/echtzeit-solutions/monsgeek-akko-linux
"""
import math
import threading
import time

import hid

from . import efeitos_teclado
from .teclados import INVERTIDOS, MODELOS, PIDS, VID


GET_LED, SET_LED, COR_AO_VIVO, GET_ID = 0x87, 0x07, 0x0E, 0x8F
MODO_AO_VIVO = 21
COR_FIXA, ARCO_IRIS = 8, 7                       # byte "option", como no Akko; build_set troca nos outros
MODOS = {                                        # efeito -> (modo, velocidade 0=rápido..4=lento, option)
    "fixo": (1, 4, COR_FIXA),
    "respirar": (2, 2, COR_FIXA),
    "piscar": (2, 0, COR_FIXA),                  # não há "piscar": respiração rápida
    "arco-iris": (4, 2, ARCO_IRIS),
}


trava = threading.RLock()        # uma conversa por vez: a resposta do teclado não diz de quem era a pergunta
_ids = {}       # caminho USB -> id do firmware (perguntado uma vez só)


def _candidatos():
    """[(caminho, pid, id do firmware ou None)] de tudo que parece ser dessa família."""
    achados = []
    for d in hid.enumerate(VID):
        if d["usage_page"] != 0xFFFF or d["usage"] != 2:
            continue
        p = d["path"]
        if p not in _ids:
            try:
                h = hid.device()
                h.open_path(p)
                try:
                    r = _perguntar(h, GET_ID)
                finally:
                    h.close()
                _ids[p] = int.from_bytes(r[:4], "little")
            except (OSError, ValueError, RuntimeError):
                pass
        achados.append((p, d["product_id"], _ids.get(p)))
    return achados


def _achar():
    """(caminho, nome, id) do teclado ligado por cabo."""
    for p, pid, i in _candidatos():
        if pid in PIDS and i in MODELOS:
            return p, "Teclado " + MODELOS[i], i
    return None, None, None


def _path():
    return _achar()[0]


def nome():
    """Nome do teclado ligado por cabo, ou None."""
    return _achar()[1]


def modo(nome, escolha):
    """Escolha de Periféricos > Teclado -> efeito para apply(). O que não é daqui passa direto."""
    if escolha["efeito"] not in efeitos_teclado.EFEITOS:
        return escolha["efeito"]
    m, vel, sentido, arco = efeitos_teclado.modo(nome, escolha)
    if m == efeitos_teclado.MODO_DESENHO:       # aqui o número é o do desenho, sem cor
        return m, vel, sentido << 4
    return m, vel, sentido << 4 | (ARCO_IRIS if arco else COR_FIXA)


def build_set(ligado, efeito, cor, brilho, invertido=True):
    """Pacote de 65 bytes: [report 0][cmd][modo vel brilho option r g b][checksum].

    efeito: chave de MODOS ou (modo, velocidade, option).
    invertido: False nos modelos em que cor fixa é 7 e arco-íris é 8."""
    modo, vel, opt = efeito if isinstance(efeito, tuple) else MODOS.get(efeito, MODOS["fixo"])
    nivel = max(1, min(4, math.ceil(brilho * 4 / 100)))
    if not ligado:
        modo, vel, opt, nivel = 1, 4, COR_FIXA, 0
    if not invertido:
        opt = opt & 0xF0 | {COR_FIXA: ARCO_IRIS, ARCO_IRIS: COR_FIXA}.get(opt & 0x0F, 0)
    cor = cor.lstrip("#")
    if ligado:          # o teclado só tem 4 níveis: o resto do ajuste vai na própria cor
        k = min(1.0, brilho / (nivel * 25))
        cor = "".join("%02X" % round(int(cor[i:i + 2], 16) * k) for i in (0, 2, 4))
    b = bytearray(65)
    b[1:9] = bytes([SET_LED, modo, vel, nivel, opt]) + bytes.fromhex(cor)
    b[9] = 255 - (sum(b[1:9]) & 0xFF)
    return bytes(b)


def _perguntar(h, comando):
    b = bytearray(65)
    b[1] = comando
    b[8] = 255 - comando
    with trava:
        h.send_feature_report(bytes(b))
        for _ in range(4):
            time.sleep(0.06)
            r = bytes(h.get_feature_report(0, 65))
            if len(r) >= 9 and r[1] == comando:
                return r[2:9]
    raise RuntimeError("o teclado não respondeu")


def _read(h):
    return _perguntar(h, GET_LED)


def apply(ligado, efeito, cor, brilho):
    path, _, i = _achar()
    if path is None:
        raise RuntimeError("teclado não conectado pelo cabo USB")
    h = hid.device()
    h.open_path(path)
    try:
        pacote = build_set(ligado, efeito, cor, brilho, i in INVERTIDOS)
        if _read(h) == pacote[2:9]:
            return  # já está assim: não regrava a memória do teclado
        with trava:
            if h.send_feature_report(pacote) < 0:
                raise RuntimeError("o teclado recusou o comando")
            time.sleep(0.12)
        if _read(h) != pacote[2:9]:
            raise RuntimeError("o teclado não confirmou a mudança")
    finally:
        h.close()


class AoVivo:
    """Cor única do teclado inteiro, mudada em tempo real sem gravar na memória."""

    def __init__(self, brilho):
        apply(True, (MODO_AO_VIVO, 0, COR_FIXA), "#FFFFFF", brilho)
        self._h = hid.device()
        self._h.open_path(_path())
        self._ultima = None

    def cor(self, rgb):
        rgb = bytes(rgb)
        if rgb == self._ultima:
            return
        b = bytearray(65)
        b[1], b[2:5] = COR_AO_VIVO, rgb
        b[8] = 255 - (sum(b[1:8]) & 0xFF)
        with trava:
            if self._h.send_feature_report(bytes(b)) < 0:
                raise RuntimeError("teclado desconectado")
        self._ultima = rgb

    def fechar(self):
        self._h.close()
