"""Fitas de LED Bluetooth do app MR Star (anunciam "GATT--DEMO"). O USB delas só dá energia.

Comandos: BC <código> <tamanho> <dados> 55 na característica FFF3. Formato em
https://github.com/mishamyrt/mr-star-ble e https://github.com/wronghands/violet-wire

Só fala com a fita que a pessoa adicionou no painel: o nome é genérico e pode haver outra
igual no vizinho. Com cor fixa, a conexão fecha logo depois de mandar: não gasta nada e o
app do celular continua podendo usar a fita. Com efeito ou com o painel aberto, ela fica
aberta, para responder na hora.

Os efeitos prontos da fita (comando 06) não são usados: os números mudam de um modelo para
outro e cada um só existe em sete cores. O app calcula a cor e o brilho e manda ao vivo.
"""
import asyncio
import colorsys
import logging
import threading
import time

import numpy as np

from .effects import COPIAS, EFEITOS_PC, ciclo

log = logging.getLogger("rgbhub.fitas")

NOME_BLE = "GATT--DEMO"
NOME = "Fita Bluetooth (MR Star)"
ESCRITA = "0000fff3-0000-1000-8000-00805f9b34fb"
ESPERA = 15             # segundos conectado depois do último comando, para trocar de cor sem demora
PAUSA = 0.15            # depois de ligar, antes da cor
ADIANTO = 60            # ms: quanto a fita demora a mudar além do tempo do Bluetooth
TENTATIVAS = 3

LIGAR, COR, BRILHO = 0x01, 0x04, 0x05
def _pacote(codigo, *dados):
    return bytes([0xBC, codigo, len(dados), *dados, 0x55])


def _cor_e_brilho(rgb, brilho, antes=None):
    """rgb de 0 a 1, na intensidade do LED; brilho de 0 a 100. -> (pacote de cor, pacote de brilho)"""
    h, s, v = colorsys.rgb_to_hsv(*(min(1.0, max(0.0, float(c))) for c in rgb))
    nivel = max(10, min(1000, round(v * brilho * 10)))
    if antes and v < 0.02:          # quase apagada: a cor não se vê e o cálculo dela oscila
        cor = antes
    else:
        cor = _pacote(COR, *(round(h * 360) % 360).to_bytes(2, "big"), *round(s * 1000).to_bytes(2, "big"), 0, 0)
    return cor, _pacote(BRILHO, *nivel.to_bytes(2, "big"), 0, 0, 0, 0)


class Escolha:
    def __init__(self, ligado, efeito, cor, brilho, velocidade=100, relogio=None, cor2=None):
        """cor: "#RRGGBB" já na intensidade do LED.
        relogio(): instante em que o efeito das ventoinhas começou, ou None se ainda não começou."""
        self.relogio = relogio
        self.igual = (ligado, efeito, cor, cor2, velocidade, relogio is None)     # tudo menos o brilho
        self.rgb, segunda = (np.array([int(c.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]) for c in (cor, cor2 or cor))
        self.ligado, self.brilho, self.vel = ligado, brilho, velocidade / 100.0
        e = EFEITOS_PC.get(efeito) or COPIAS.get(efeito)
        # sozinha, a onda vira o ciclo de cores, mais calmo; com as ventoinhas, segue a mesma onda
        self.func = (None if not (ligado and e) else
                     ciclo if relogio is None and efeito in ("arco-iris", "pc-onda") else e[1])
        self._x, self._mem = np.array([0.5]), {"grupo": "fita", "cor2": segunda}

    def inicio(self):
        if not self.ligado:
            return [_pacote(LIGAR, 0)]
        return [_pacote(LIGAR, 1), *_cor_e_brilho(self.rgb, self.brilho)]

    def quadro(self, t, antes):
        return _cor_e_brilho(self.func(t * self.vel, self._x, self.rgb, self._mem)[0], self.brilho, antes)


def procurar(segundos=10):
    """-> [(endereço, sinal)] das fitas por perto, a mais forte primeiro. Bloqueante."""
    from bleak import BleakScanner

    async def buscar():
        achados = await BleakScanner.discover(timeout=segundos, return_adv=True)
        return [(d.address, a.rssi) for d, a in achados.values() if NOME_BLE in (d.name, a.local_name)]
    return sorted(asyncio.run(buscar()), key=lambda x: -x[1])


class _Fita:
    """Uma thread que só existe enquanto há algo para mandar. Vale sempre o último pedido."""

    def __init__(self, endereco, falhou, geral):
        self._endereco, self._falhou, self._geral = endereco, falhou, geral
        self._segurar = False
        self._novo = threading.Condition()
        self._pedido = self._ativa = None       # o que falta mandar; o efeito que está rodando
        self._thread = None
        self._sair = False
        self._feito, self._demora = {}, 0.05

    def _acordar(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._rodar, name="fita", daemon=True)
            self._thread.start()
        self._novo.notify_all()

    def mandar(self, escolha):
        with self._novo:
            a = self._ativa
            if self._pedido is None and a is not None and a.igual == escolha.igual:
                a.brilho, a.relogio = escolha.brilho, escolha.relogio       # só o brilho: o efeito nem para
                return
            self._pedido = escolha
            self._acordar()

    def segurar(self, sim):
        """Painel aberto: conecta já e fica conectado, para a troca ser na hora."""
        with self._novo:
            self._segurar = sim
            self._acordar() if sim else self._novo.notify_all()

    def pedir_fim(self):
        with self._novo:
            self._sair = True
            self._novo.notify_all()
            return self._thread

    def _rodar(self):
        falhas = 0
        while True:
            with self._novo:
                if self._sair and (falhas or self._pedido is None) or self._pedido is None and not self._segurar:
                    self._thread = None
                    return
                atual = self._pedido
            try:
                asyncio.run(self._atender())
                falhas = 0
            except Exception as e:
                falhas += 1
                log.warning("Fita: %s: %s", type(e).__name__, e)
                if falhas == TENTATIVAS and atual is not None:
                    self._falhou("A fita Bluetooth não respondeu. Veja se ela está ligada e se o MR Star está fechado no celular")
                with self._novo:
                    if self._pedido is None:
                        self._pedido = atual
                    if falhas >= TENTATIVAS and (self._pedido is None or self._pedido.func is None):
                        self._pedido = None     # cor fixa: espera o próximo clique. Efeito: segue tentando
                        self._segurar = False
                        falhas = 0
                        continue
                    self._novo.wait_for(lambda: self._sair or self._pedido is not atual, 2 if falhas < TENTATIVAS else 30)

    def _esperar(self, limite):
        with self._novo:
            while not self._novo.wait_for(lambda: self._pedido is not None or self._sair, limite) and self._segurar:
                pass
            novo, self._pedido = self._pedido, None
            return novo

    async def _atender(self):
        from bleak import BleakClient, BleakScanner
        aparelho = await BleakScanner.find_device_by_address(self._endereco, timeout=10)
        if aparelho is None:
            raise RuntimeError("não encontrada")
        e = None
        self._feito = {}                # código -> último pacote que a fita confirmou nesta conexão
        try:
            async with BleakClient(aparelho, timeout=15) as c:
                await self._acelerar(c)
                while (novo := await asyncio.to_thread(self._esperar, ESPERA)) is not None:
                    e = novo
                    for p in e.inicio():
                        if await self._escrever(c, p) and p[1] == LIGAR:
                            await asyncio.sleep(PAUSA)
                    log.info("Fita: %s", " ".join(p.hex() for p in e.inicio()))
                    if e.func:
                        with self._novo:
                            self._ativa = e
                        try:
                            await self._animar(c, e)
                        finally:
                            with self._novo:
                                self._ativa = None
                    e = None            # entregue
        except Exception:
            with self._novo:
                if e is not None and self._pedido is None:
                    self._pedido = e
                if self._pedido is None:
                    return              # já tinha mandado tudo; só a despedida falhou
            raise

    @staticmethod
    async def _acelerar(c):
        """Pede ao Windows 11 a conexão mais rápida; sem isso funciona igual, só com mais atraso."""
        try:
            from winrt.windows.devices.bluetooth import BluetoothLEPreferredConnectionParameters as P
            c._pedido_rapido = c._backend._requester.request_preferred_connection_parameters(P.throughput_optimized)
        except Exception as e:
            log.info("Fita sem modo rápido: %s", e)

    async def _escrever(self, c, p):
        """Só manda o que mudou. -> mandou?"""
        if self._feito.get(p[1]) == p:
            return False
        t = time.monotonic()
        await c.write_gatt_char(ESCRITA, p, response=True)      # a resposta dá o ritmo, sem criar fila
        self._demora += (min(time.monotonic() - t, 0.4) - self._demora) * 0.2
        self._feito[p[1]] = p
        return True

    async def _animar(self, c, e):
        sozinha, self._demora = time.monotonic(), 0.05
        while self._pedido is None and not self._sair:
            inicio = e.relogio() if e.relogio else sozinha
            if inicio is None:              # as ventoinhas ainda estão se preparando
                await asyncio.sleep(0.02)
                continue
            for i in (1, 0):                # calcula cada comando para o momento em que ele vai chegar
                t = time.monotonic() - inicio + self._demora + (self._geral.adianto / 1000 if e.relogio else 0)
                await self._escrever(c, e.quadro(max(0.0, t), self._feito.get(COR))[i])
            await asyncio.sleep(0.015)
        if self._sair and self._pedido is None:     # sem o app não há efeito: deixa na cor escolhida
            for p in e.inicio():
                await self._escrever(c, p)


class Fitas:
    def __init__(self, falhou=lambda texto: None):
        self._falhou, self._todas, self.adianto = falhou, {}, ADIANTO

    def mandar(self, endereco, *escolha):
        if endereco not in self._todas:
            self._todas[endereco] = _Fita(endereco, self._falhou, self)
        self._todas[endereco].mandar(Escolha(*escolha))

    def segurar(self, enderecos, sim):
        for e in enderecos:
            if e not in self._todas:
                self._todas[e] = _Fita(e, self._falhou, self)
            self._todas[e].segurar(sim)

    def soltar(self, usadas):
        """Para as fitas que a pessoa removeu do painel."""
        for e in [e for e in self._todas if e not in usadas]:
            self._todas.pop(e).pedir_fim()

    def parar(self, limite=6):
        """Ao sair: termina de mandar o que falta e solta as fitas."""
        for t in [f.pedir_fim() for f in self._todas.values()]:
            if t:
                t.join(limite)
