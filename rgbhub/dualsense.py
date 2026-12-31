"""Luzes do DualSense (controle do PS5), direto por HID, pelo cabo ou por Bluetooth.

O controle não guarda a cor: esquece ao desligar. Por isso uma thread fica de olho e manda de novo
quando ele conecta. Só mexe nas luzes; vibração e gatilhos ficam com o jogo.
Formato dos pacotes: drivers/hid/hid-playstation.c, do Linux.
"""
import logging
import struct
import threading
import time
import zlib

import hid

from .dualsense_efeitos import LENTOS, Efeitos, entradas

log = logging.getLogger("rgbhub.dualsense")
NOME = "DualSense"
VID, PIDS = 0x054C, {0x0CE6: "DualSense", 0x0DF2: "DualSense Edge"}
NOME_OPENRGB = "DualSense"                      # o OpenRGB também acha o controle; ali ele fica de fora
JOGADOR = {"Apagadas": 0, "1": 0x04, "2": 0x0A, "3": 0x15, "4": 0x1B, "Todas": 0x1F}
QUADRO, CALMO, REPETIR, PROCURAR = 0.04, 1.0, 3.0, 4.0      # segundos. Repete porque a Steam e os jogos trocam a cor


def _achar():
    """(caminho, é Bluetooth?, modelo) do controle, com o cabo na frente; ou None."""
    d = [x for x in hid.enumerate(VID) if x["product_id"] in PIDS and x["usage_page"] == 1 and x["usage"] == 5]
    d.sort(key=lambda x: x["bus_type"] == 2)
    return (d[0]["path"], d[0]["bus_type"] == 2, PIDS[d[0]["product_id"]]) if d else None


def pacote(cor, jogador=0, bluetooth=False, seq=0, primeiro=False):
    """`primeiro` apaga o azul que o controle acende sozinho ao ligar."""
    c = bytearray(47)
    c[1] = 0x04 | 0x10                          # só a barra de luz e as luzes de jogador
    if primeiro:
        c[38], c[41] = 0x02, 0x02
    c[43] = jogador
    c[44:47] = bytes(cor)
    if not bluetooth:
        return b"\x02" + bytes(c)
    p = (bytes((0x31, (seq & 15) << 4, 0x10)) + bytes(c)).ljust(74, b"\0")
    return p + struct.pack("<I", zlib.crc32(b"\xa2" + p))


def bateria(r):
    """(%, carregando?) de um relatório do controle, ou None."""
    pos = 53 if len(r) >= 64 and r[0] == 0x01 else 54 if len(r) >= 78 and r[0] == 0x31 else None
    if pos is None:
        return None
    estado = r[pos] >> 4
    if estado > 2:                              # erro de temperatura ou de tensão
        return None
    return (100 if estado == 2 else min(100, (r[pos] & 15) * 10 + 5)), estado > 0


class Luz:
    """Mantém a luz do controle como em `cfg` (o mesmo dicionário que o painel muda)."""

    def __init__(self, cfg, ventoinhas=None):
        self.ef = Efeitos(ventoinhas)
        self.aviso, self.entradas = None, None       # por que o efeito não funciona agora; botões e analógicos
        self.cfg, self.modelo, self.bateria, self.sem_fio = cfg, None, None, False
        self._acordar, self._fim, self._h, self._erro, self._descanso = threading.Event(), False, None, None, 0.0
        self._t = threading.Thread(target=self._rodar, daemon=True)

    def iniciar(self):
        self._t.start()

    def mudou(self):
        self._descanso = 0.0
        self._acordar.set()

    def parar(self):
        self._fim = True
        self._acordar.set()
        if self._t.is_alive():
            self._t.join(1)

    def _abrir(self):
        achado = _achar()
        if achado is None:
            return False
        h = hid.device()
        h.open_path(achado[0])
        self._h, self.sem_fio, self._seq = h, achado[1], 0
        self._mandar(pacote((0, 0, 0), 0, self.sem_fio, 0, primeiro=True))
        h.set_nonblocking(1)
        self.modelo, self._erro = achado[2], None
        log.info("%s conectado (%s)", self.modelo, "Bluetooth" if self.sem_fio else "cabo")
        return True

    def _fechar(self):
        h, self._h, self.modelo, self.bateria = self._h, None, None, None
        if h is not None:
            h.close()

    def _mandar(self, p):
        if self._h.write(p) < 0:
            raise OSError("o controle desconectou")
        self._seq += 1

    def _ler(self):
        """O relatório mais novo: a fila guarda até 64, e o controle manda centenas por segundo."""
        r = b""
        for _ in range(70):
            n = bytes(self._h.read(78))
            if not n:
                break
            r = n
        self.bateria = bateria(r) or self.bateria
        self.entradas = entradas(r) or self.entradas

    def _cor(self, e, dt):
        try:
            c = self.ef.cor(e, dt, self.entradas, self.bateria and self.bateria[0])
            self.aviso = None
            return c
        except Exception as x:                  # sem som, sem NVIDIA, tela bloqueada: fica na cor escolhida
            if str(x) != self.aviso:
                self.aviso = str(x)
                log.warning("Efeito %s: %s", e["efeito"], x)
            self.ef.fechar()
            self._descanso = time.monotonic() + 2
            return self._parada(e, dt)

    def _parada(self, e, dt):
        return Efeitos().cor({**e, "efeito": "fixo"}, dt)

    def _rodar(self):
        ultimo, quando, antes = None, 0, time.monotonic()
        while not self._fim:
            espera = PROCURAR
            try:
                if self._h is None and self._abrir():
                    ultimo = None
                if self._h is not None:
                    e, agora = dict(self.cfg), time.monotonic()
                    dt, antes = min(agora - antes, 1.0), agora
                    self._ler()
                    c = self._parada(e, dt) if e["ligado"] and agora < self._descanso else self._cor(e, dt)
                    q = c, JOGADOR.get(e["jogador"], 0) if e["ligado"] else 0
                    if q != ultimo or agora - quando >= REPETIR - 0.1:
                        self._mandar(pacote(*q, self.sem_fio, self._seq))
                        ultimo, quando = q, agora
                    espera = CALMO if not e["ligado"] or e["efeito"] in LENTOS or self.aviso else QUADRO
            except (OSError, ValueError) as x:
                if str(x) != self._erro:        # uma linha por problema, não uma a cada tentativa
                    self._erro = str(x)
                    log.warning("%s", x)
                self._fechar()
                self.ef.fechar()
            self._acordar.wait(espera)
            self._acordar.clear()
        self.ef.fechar()
        self._fechar()
