"""Controle dos LEDs via OpenRGB (placa-mãe MSI, barra Robobloq, etc.).

Usa os modos de hardware (Static, Breathing, Rainbow...) que ficam gravados no
próprio dispositivo. Por isso, depois de aplicar, o OpenRGB pode ser fechado
e nada fica rodando. Os efeitos "pc-*" (effects.py) são a exceção: uma thread
manda os quadros e o OpenRGB fica aberto enquanto o efeito estiver ligado.
"""
import json
import logging
import os
import subprocess
import threading
import time
import warnings

import numpy as np
import psutil
from openrgb import OpenRGBClient
from openrgb.utils import ModeColors, ModeFlags, RGBColor

from . import keyboard, modelos
from .ambiente import Ambiente
from .config import ROOT
from .fitas import Fitas
from .mais_efeitos import COR_PARECIDA
from .effects import BARRA, COPIAS, EFEITOS_PC, INTROS, TECLADO, VENTOINHAS, medida, posicoes

log = logging.getLogger("rgbhub.leds")

def achar_openrgb():
    """O que veio com o instalador; senão, o instalado no Windows."""
    for pasta in (ROOT, os.environ.get("ProgramFiles", r"C:\Program Files")):
        exe = os.path.join(pasta, "OpenRGB", "OpenRGB.exe")
        if os.path.isfile(exe):
            return exe
    return None


PORT = 6742
FPS_EFEITOS = 24
OCIOSO = 180          # segundos sem mexer até fechar o OpenRGB (abrir de novo leva uns 5 s)

EFEITOS = {
    "fixo": ["static", "direct", "solid", "custom"],
    "respirar": ["breathing", "breath", "pulse", "pulsing"],
    "piscar": ["flashing", "flash", "blink", "strobe"],
    "arco-iris": ["rainbow wave", "rainbow", "color ring", "spectrum cycle", "color wave",
                  "spectrum", "color cycle", "cycle", "wave"],
}
NOMES_EFEITOS = {"fixo": "Cor fixa", "respirar": "Respirando", "piscar": "Piscando",
                 "arco-iris": "Arco-íris",
                 **{k: f"★ {v[0]}" for k, v in EFEITOS_PC.items()}}
# para quem não segue as ventoinhas: só efeitos que rodam no próprio aparelho
NOMES_SEPARADOS = {"nao-mexer": "Não mexer", "desligado": "Desligado", "fixo": "Cor fixa",
                   "respirar": "Respirando", "arco-iris": "Arco-íris"}
TELA = "tela"
NOMES_FITA = {**NOMES_SEPARADOS, TELA: "Acompanhar a tela"}     # só para a fita de trás do monitor


def _por_segunda_cor(cfg, alvos, mem_teclado):
    """E o resto que só alguns efeitos usam: cor de fundo e largura da barra."""
    cor2, fundo = _cor_led(cfg.get("cor2", "#FF2020")), cfg.get("fundo", "#000000")
    for mem in [mem_teclado, *(m for _, zonas in alvos for _, m in zonas)]:
        mem["cor2"], mem["largura"] = cor2, int(cfg.get("largura", 30)) / 100.0
        mem["fundo"] = _cor_led((mem.get("luz") or {}).get("fundo", fundo))
        if mem.get("luz"):
            mem["cor2"] = _cor_led(mem["luz"].get("cor2", "#FF2020"))


def _fixa(t, x, cor, mem):
    return np.broadcast_to(cor, (x.size, 3))


FIXA = ("Cor fixa", _fixa, True, None)


def _luzes(func, t, x, cor, mem):
    """O efeito geral, ou o próprio do grupo."""
    luz = mem.get("luz")
    if luz:
        func = (EFEITOS_PC.get(luz["efeito"]) or COPIAS.get(luz["efeito"]) or FIXA)[1]
        cor = _cor_led(luz["cor"])
    return np.clip(func(t, x, cor, mem), 0, 1)


def _atravessar(alvos):
    """Cada grupo fica com um pedaço do caminho: a luz sai de um e entra no outro."""
    soltos = [(zs, i) for _, zs in alvos for i, (_, m) in enumerate(zs) if m.get("copias") and not m.get("luz")]
    for k, (zs, i) in enumerate(soltos):
        zs[i] = ((k + zs[i][0]) / len(soltos), zs[i][1])


SEPARADO_PADRAO = {"efeito": "nao-mexer", "cor": "#FFFFFF", "brilho": 100}


def _proprios(cfg):
    """Quem não segue as ventoinhas e escolheu um efeito feito pelo PC (as fitas cuidam do seu)."""
    if not cfg.get("ligado", True):
        return {}
    return {n: {**SEPARADO_PADRAO, **cfg.get("separados", {}).get(n, {})}
            for n, segue in cfg.get("dispositivos", {}).items()
            if not segue and n not in cfg.get("fitas", {})
            and cfg.get("separados", {}).get(n, {}).get("efeito") in EFEITOS_PC}


def _brilho(cfg, nome):
    """0 a 100: o do próprio aparelho; sem escolha, o das ventoinhas."""
    if not cfg.get("dispositivos", {}).get(nome, True):
        return int(cfg.get("separados", {}).get(nome, SEPARADO_PADRAO).get("brilho", 100))
    if cfg.get("apagadas"):         # ventoinhas desligadas, mas há aparelho com efeito próprio
        return 0
    return int(cfg.get("brilhos", {}).get(nome, cfg.get("brilho", 100)))


def _fora_brilho(cfg):
    """Resumo da configuração sem os brilhos, para saber se foi só isso que mudou."""
    c = {k: v for k, v in cfg.items() if k not in ("brilho", "brilhos", "fita_adianto", "zonas", "tipos", "inicializacao")}
    c["separados"] = {n: {k: v for k, v in e.items() if k != "brilho"} for n, e in cfg.get("separados", {}).items()}
    return json.dumps(c, sort_keys=True)


# chave do efeito animado -> modo do próprio aparelho, para quem não aceita cor ao vivo
RESERVA = {"pc-onda": "arco-iris", "pc-ciclo": "arco-iris", "pc-aurora": "arco-iris", "pc-lava": "arco-iris",
           "pc-plasma": "arco-iris", "pc-confete": "arco-iris", "pc-holograma": "arco-iris", "pc-cometacor": "arco-iris",
           "pc-tinta": "arco-iris", "pc-nascer": "arco-iris", "pc-metamorfo": "arco-iris", "pc-bolinha": "arco-iris"}
COM_ANEL = ("MOTHERBOARD", "COOLER", "CASE")        # zonas em volta de ventoinhas


GAMA = 2.2
NORMAL = (0, 1, 2)


def _cor_led(h):
    """Cor do painel -> intensidade do LED (0 a 1). O monitor aplica uma curva que o LED
    não tem: sem compensar, laranja sai amarelado e rosa sai esbranquiçado."""
    h = h.lstrip("#")
    return (np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)]) / 255.0) ** GAMA


def _bytes(q):
    return (np.clip(q, 0, 1) * 255).round().astype(int)


def _hex_led(h):
    return "#%02X%02X%02X" % tuple(_bytes(_cor_led(h)))


def _ajuste(ajustes, dev, zona):
    """Acerto que a pessoa fez nesse conector: {"ordem": [..], "leds": n}."""
    return ajustes.get(f"{dev.name}|{zona.name}", {})


def _ordem(ajustes, dev, zona):
    """ordem[i] = qual componente (0 vermelho, 1 verde, 2 azul) mandar no canal i."""
    return tuple(_ajuste(ajustes, dev, zona).get("ordem", NORMAL))


def _quadro(partes, brilho=1.0):
    """[(cores de 0 a 1, memória da zona)] -> lista para o OpenRGB, na ordem de cada conector."""
    saida = []
    for q, mem in partes:
        q = np.asarray(q)[:, list(mem.get("ordem", NORMAL))] * brilho
        saida += [RGBColor(*c) for c in _bytes(modelos.limitar(q, mem["copias"]) if mem.get("copias") else q).tolist()]
    return saida


def _find_mode(dev, candidates):
    by_name = {m.name.lower(): m for m in dev.modes}
    for c in candidates:
        if c in by_name:
            return by_name[c]
    for c in candidates:
        for name, m in by_name.items():
            if c in name:
                return m
    return None


def _grupo(dev):
    return VENTOINHAS if dev.type.name in COM_ANEL else BARRA


def _zonas(dev, volta, ajustes={}):
    """[(posição de cada LED, memória do efeito)] de um aparelho."""
    grupo, saida = _grupo(dev), []
    for z in dev.zones:
        n = len(z.leds)
        if not n:
            continue
        x, mapa = None, getattr(z, "matrix_map", None)
        ajuste = _ajuste(ajustes, dev, z)
        if modelos.do_ajuste(ajuste):                       # modelo conhecido, LED por LED
            saida.append((modelos.posicoes(n, ajuste), {"grupo": grupo, "ordem": _ordem(ajustes, dev, z),
                                                        "volta": modelos.do_ajuste(ajuste)[0], "copias": modelos.copias(ajuste), "luz": ajuste.get("luz")}))
            continue
        acerto = ajuste.get("leds")
        dela = acerto or volta
        if grupo == BARRA and mapa and len(mapa[0]) > 1:    # teclados: da esquerda para a direita
            x, larg = np.full(n, 0.5), len(mapa[0]) - 1
            for linha in mapa:
                for c, led in enumerate(linha):
                    if led is not None and 0 <= led < n:
                        x[led] = c / larg
        elif grupo == VENTOINHAS and dev.type.name != "MOTHERBOARD" and not acerto and 1 < n <= 40:
            dela = n
            x = posicoes(n, True, n)                        # a zona é uma ventoinha só
        saida.append((posicoes(n, grupo == VENTOINHAS, dela) if x is None else x,
                      {"grupo": grupo, "ordem": _ordem(ajustes, dev, z), "volta": dela}))
    return saida


class LedController:
    def __init__(self, on_status=None):
        self._on_status = on_status or (lambda msg: None)
        self._lock = threading.Lock()
        self.device_names = []
        self._fitas = {}                # nome -> endereço, da última configuração
        self._bt = Fitas(self._fita_falhou)
        self._amb = Ambiente(self._conectar_ambiente, self._entrar_direct, self._status)
        self._relogio = None            # quando o efeito animado começou
        self._junto = False             # efeito do aparelho refeito pelo PC, para a fita acompanhar
        self.device_zonas = {}          # nome -> [[zona, tamanho ajustável?], ...]
        self._ajustes = {}              # acertos por conector, da última configuração
        self.device_tipos = {}          # nome -> tipo informado pelo OpenRGB
        self._cfg = {}                  # configuração em uso; o efeito lê os brilhos daqui a cada quadro
        self._feita = None              # resumo dela, sem os brilhos
        self._vivo = False              # o efeito aceita brilho novo sem recomeçar?
        self._separados_feitos = None   # última escolha aplicada, para não repetir
        self._dono = False              # fomos nós que abrimos o OpenRGB
        self._parar = threading.Event()
        self._anim = None
        self._timer = None
        self._proc = None               # o OpenRGB que abrimos
        self.quadros = 0
        self._novo = threading.Condition()
        self._pedido = 0                # cada comando novo aposenta os anteriores

    def _status(self, msg):
        log.info(msg)
        try:
            self._on_status(msg)
        except Exception:
            pass

    # ---------- OpenRGB ----------
    @staticmethod
    def _openrgb_running():
        return any((p.info["name"] or "").lower() == "openrgb.exe"
                   for p in psutil.process_iter(["name"]))

    def _connect(self):
        try:
            return OpenRGBClient("127.0.0.1", PORT, "ElzinidRGB"), False
        except (ConnectionRefusedError, TimeoutError, OSError):
            pass
        exe = achar_openrgb()
        if not exe:
            raise RuntimeError("Falta o OpenRGB: baixe em openrgb.org e instale")
        started = not self._openrgb_running()
        if not started:
            raise RuntimeError("O OpenRGB está aberto sem o servidor SDK. Feche-o e tente de novo.")
        # Sem --startminimized ele roda sem interface: com ela, num PC novo, aparecem avisos
        # (PawnIO, tamanho das zonas) e o OpenRGB encerra quando a pessoa os fecha.
        self._proc = subprocess.Popen([exe, "--server", "--server-port", str(PORT), "--noautoconnect"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            time.sleep(0.4)
            try:
                client = OpenRGBClient("127.0.0.1", PORT, "ElzinidRGB")
                # a detecção de dispositivos continua por alguns segundos
                last, iguais = -1, 0
                for _ in range(16):
                    client.update()
                    iguais = iguais + 1 if len(client.devices) == last else 0
                    if iguais >= 3 and last > 0:
                        break
                    last = len(client.devices)
                    time.sleep(0.8)
                return client, True
            except (ConnectionRefusedError, TimeoutError, OSError):
                continue
        raise RuntimeError("OpenRGB não respondeu")

    def _conectar_ambiente(self, parar):
        """Para a luz da tela: espera a vez, porque apply() pode estar abrindo o OpenRGB."""
        while not self._lock.acquire(timeout=0.2):
            if parar.is_set():
                return None
        try:
            if parar.is_set():
                return None
            client, started = self._connect()
            self._dono = self._dono or started
            return client
        finally:
            self._lock.release()

    def testar_tela(self):
        self._amb.testar()

    def _anotar(self, nome_kb, client):
        self.device_tipos = {**({nome_kb: "KEYBOARD"} if nome_kb else {}), **{d.name: d.type.name for d in client.devices},
                             **{n: "LEDSTRIP" for n in self._fitas}}
        self.device_zonas = {d.name: [[z.name, z.leds_min != z.leds_max] for z in d.data.zones] for d in client.devices}
        self.device_names = list(self.device_tipos)         # dois pentes de memória iguais contam como um

    def relatorio(self):
        """Texto com os aparelhos deste PC, para descobrir por que algo não acende."""
        from . import diagnostico
        with self._lock:
            client, erro, started = None, "", False
            try:
                client, started = self._connect()
            except Exception as e:
                erro = str(e)
            try:
                return diagnostico.montar(client.devices if client else [], erro, len(self._fitas))
            finally:
                if client:
                    client.disconnect()
                self._dono = self._dono or started
                if self._anim is None:
                    self._fechar_depois()

    def _close_openrgb(self):
        """Fecha só o OpenRGB que este app abriu, nunca o da pessoa."""
        p, self._proc = self._proc, None
        if p is None or p.poll() is not None:
            return
        try:
            p.terminate()
            p.wait(5)
        except (OSError, subprocess.TimeoutExpired) as e:
            log.warning("Não consegui fechar o OpenRGB: %s", e)

    # ---------- aplicar ----------
    def _size_zones(self, dev, n):
        """Conectores ARGB (JRAINBOW) vêm com 0 LEDs: sem tamanho, nada chega às ventoinhas."""
        for i, z in enumerate(dev.data.zones):
            if z.leds_min == z.leds_max:
                continue  # tamanho fixo
            if z.num_leds and dev.type.name != "MOTHERBOARD":
                continue  # controladora que já sabe o próprio tamanho
            alvo = max(z.leds_min, min(modelos.total(_ajuste(self._ajustes, dev, z)) or n, z.leds_max))
            if z.num_leds != alvo:
                dev.zones[i].resize(alvo)
                log.info("%s / %s: %d LEDs", dev.name, z.name, alvo)

    def _apply_device(self, dev, ligado, efeito, cor, brilho, n_leds):
        self._size_zones(dev, n_leds)
        if not ligado:
            off = _find_mode(dev, ["off"])
            if off is not None:
                dev.set_mode(off)
                return
            # sem modo "off" (placa MSI): apaga LED por LED. Trocar só o modo pode deixar
            # aceso o último quadro do efeito animado
            if _find_mode(dev, ["direct"]) is not None and self._entrar_direct(dev):
                dev.set_colors([RGBColor(0, 0, 0)] * len(dev.leds))
                return
            mode = _find_mode(dev, EFEITOS["fixo"])
            if mode is None:
                return
            cor = "#000000"
        else:
            mode = _find_mode(dev, EFEITOS.get(efeito, EFEITOS["fixo"])) or _find_mode(dev, EFEITOS["fixo"])
            if mode is None:
                log.info("%s: sem modo compatível com %s", dev.name, efeito)
                return

        ordens = {_ordem(self._ajustes, dev, z) for z in dev.zones if len(z.leds)} or {NORMAL}
        acertado = any({"ordem", "modelo"} & set(_ajuste(self._ajustes, dev, z)) for z in dev.zones)
        if ligado and efeito == "fixo" and acertado and _find_mode(dev, ["direct"]) and self._entrar_direct(dev):
            # o acerto foi feito neste modo, e os outros da placa podem ter outra ordem
            dev.set_colors(_quadro([(np.tile(_cor_led(cor), (x.size, 1)), m)
                                    for x, m in _zonas(dev, 24, self._ajustes)], brilho / 100.0), fast=True)
            return
        ordem = ordens.pop() if len(ordens) == 1 else NORMAL
        sem_nivel = mode.brightness is None or mode.brightness_max is None      # aí o brilho vai na cor
        rgb = RGBColor(*_bytes(_cor_led(cor)[list(ordem)] * (brilho / 100.0 if sem_nivel else 1)).tolist())
        if ModeFlags.HAS_MODE_SPECIFIC_COLOR in mode.flags and mode.colors is not None:
            n = max(mode.colors_min or 1, 1)
            mode.colors = [rgb] * n
        if mode.color_mode == ModeColors.RANDOM and ligado and efeito != "arco-iris":
            # prefere cor escolhida quando o modo deixa
            if ModeFlags.HAS_MODE_SPECIFIC_COLOR in mode.flags:
                mode.color_mode = ModeColors.MODE_SPECIFIC
            elif ModeFlags.HAS_PER_LED_COLOR in mode.flags:
                mode.color_mode = ModeColors.PER_LED
        if ligado and efeito == "arco-iris" and ModeFlags.HAS_RANDOM_COLOR in mode.flags:
            mode.color_mode = ModeColors.RANDOM
        if mode.brightness is not None and mode.brightness_max is not None:
            lo, hi = mode.brightness_min or 0, mode.brightness_max
            mode.brightness = max(lo, 1, min(hi, round(hi * brilho / 100)))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            dev.set_mode(mode, force=True)
        if mode.color_mode == ModeColors.PER_LED and (efeito != "arco-iris" or not ligado):
            dev.set_color(rgb)

    # ---------- efeitos animados pelo PC ----------
    def _parar_animacao(self):
        if self._anim is not None:
            self._parar.set()
            self._anim.join(timeout=75)     # no pior caso, espera o OpenRGB abrir
            self._anim = None

    def parar(self):
        """Ao sair do app."""
        self._novo_pedido()
        self._amb.parar()
        self._parar_animacao()
        self._bt.parar()
        if self._timer:
            self._timer.cancel()
        if self._dono:
            time.sleep(0.5)             # deixa o OpenRGB terminar de escrever no hardware
            self._close_openrgb()

    def _fechar_depois(self):
        """Fecha o OpenRGB que abrimos só quando a pessoa para de mexer."""
        if self._timer:
            self._timer.cancel()
        pedido = self._pedido

        def fechar():
            with self._lock:
                if self._dono and self._anim is None and not self._amb.ativo and pedido == self._pedido:
                    self._dono = False
                    self._close_openrgb()
                    log.info("OpenRGB fechado por falta de uso")
        self._timer = threading.Timer(OCIOSO, fechar)
        self._timer.daemon = True
        self._timer.start()

    def aquecer(self, fechar=True):
        """Deixa o OpenRGB aberto antes do primeiro clique. Chame numa thread."""
        with self._lock:
            if self._anim is not None:
                return
            client, started = self._connect()
            client.disconnect()
            self._dono = self._dono or started
            if fechar:
                self._fechar_depois()

    def _novo_pedido(self):
        with self._novo:
            self._pedido += 1
            self._novo.notify_all()
            return self._pedido

    @staticmethod
    def _entrar_direct(dev):
        """Modo em que cada LED recebe a cor na hora. -> deu certo?"""
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            # a placa MSI ignora set_mode("Direct"), mas aceita o modo personalizado
            dev.set_custom_mode()
            dev.update()
            if dev.modes[dev.active_mode].name.lower() != "direct":
                dev.set_mode(_find_mode(dev, ["direct"]), force=True)
                dev.update()
            atual = dev.modes[dev.active_mode]
            if atual.brightness_max is not None and atual.brightness != atual.brightness_max:
                atual.brightness = atual.brightness_max
                dev.set_mode(atual, force=True)
        return "direct" in dev.modes[dev.active_mode].name.lower()

    def testar(self, cfg, aparelho, zona, canal):
        """Acende só um conector: canal 0, 1 ou 2 puro, "medir" ou "sequencia". Bloqueante."""
        pedido = self._novo_pedido()
        with self._lock:
            if pedido != self._pedido:
                return
            self._parar_animacao()
            self._ajustes = cfg.get("conectores", {})
            client, started = self._connect()
            self._dono = self._dono or started
            try:
                for dev in client.devices:
                    if dev.name != aparelho:
                        continue
                    self._size_zones(dev, int(cfg.get("leds_por_conector", 100)))
                    puro = np.eye(3)[canal] if canal not in ("medir", "sequencia") else None
                    if _find_mode(dev, ["direct"]) is None or not self._entrar_direct(dev):
                        if puro is not None:
                            m = _find_mode(dev, EFEITOS["fixo"])
                            c = RGBColor(*_bytes(puro).tolist())
                            if m and m.colors:
                                m.colors = [c] * len(m.colors)
                            if m:
                                dev.set_mode(m, force=True)
                                if m.color_mode == ModeColors.PER_LED:
                                    dev.set_color(c)
                        continue
                    partes = []
                    for z, (x, mem) in zip([z for z in dev.zones if len(z.leds)],
                                           _zonas(dev, int(cfg.get("leds_por_ventoinha", 24)), self._ajustes)):
                        if z.name != zona:
                            partes.append((np.zeros((x.size, 3)), {}))
                        elif canal == "sequencia":
                            partes.append((modelos.cores_teste(x.size, _ajuste(self._ajustes, dev, z)), mem))
                        elif puro is None:
                            partes.append((medida(x.size, mem["volta"]), mem))
                        else:
                            partes.append((np.tile(puro, (x.size, 1)), {}))     # sem a troca: é o que se quer descobrir
                    dev.set_colors(_quadro(partes, 0.6), fast=True)
            finally:
                client.disconnect()
            if cfg.get("fechar_openrgb", True):
                self._fechar_depois()

    def _preparar_ao_vivo(self, client, cfg):
        """Põe os dispositivos ativos no modo Direct. -> (alvos, nomes, texto de falhas)"""
        ativos, proprios = cfg.get("dispositivos", {}), _proprios(cfg)
        alvos, feitos, falha = [], [], ""
        for dev in client.devices:
            if not ativos.get(dev.name, True) and dev.name not in proprios:
                continue
            if _find_mode(dev, ["direct"]) is None:
                self._vivo = False
                try:        # não aceita cor ao vivo: usa o efeito mais parecido do próprio aparelho
                    e = proprios.get(dev.name, cfg)
                    self._apply_device(dev, _brilho(cfg, dev.name) > 0, RESERVA.get(e.get("efeito"), "fixo"),
                                       COR_PARECIDA.get(e.get("efeito"), e.get("cor", "#FFFFFF")),
                                       _brilho(cfg, dev.name), int(cfg.get("leds_por_conector", 100)))
                    feitos.append(dev.name)
                except Exception as e:
                    log.exception("Falha em %s", dev.name)
                    falha += f" | FALHA em {dev.name}: {e}"
                continue
            self._size_zones(dev, int(cfg.get("leds_por_conector", 100)))
            if not self._entrar_direct(dev):
                log.error("%s não entrou no modo Direct", dev.name)
                falha += f" | FALHA em {dev.name}: não aceitou o modo ao vivo"
                continue
            zonas = _zonas(dev, int(cfg.get("leds_por_ventoinha", 24)), self._ajustes)
            if not zonas:
                continue
            if dev.name in proprios:
                for _, mem in zonas:
                    mem["luz"] = proprios[dev.name]
            alvos.append((dev, zonas))
            feitos.append(dev.name)
        if cfg.get("passar_grupos"):
            _atravessar(alvos)
        return alvos, feitos, falha

    def _tocar_intro(self, cfg, chave, pedido):
        """Efeito de inicialização: toca uma vez e termina nas cores do efeito escolhido."""
        nome, intro, duracao = INTROS.get(chave) or ("medindo a ventoinha", None, 5.0)
        cor = _cor_led(cfg["cor"])
        efeito = EFEITOS_PC.get(cfg.get("efeito"))
        client, started = self._connect()
        self._dono = self._dono or started
        teclado = None
        try:
            alvos, feitos, _ = self._preparar_ao_vivo(client, cfg)
            nome_kb = keyboard.nome()
            proprio_kb = _proprios(cfg).get(nome_kb)
            if nome_kb and (proprio_kb or cfg.get("dispositivos", {}).get(nome_kb, True)):
                try:
                    teclado = keyboard.AoVivo(100)      # brilho aplicado na própria cor
                except Exception:
                    log.exception("Teclado fora da inicialização")
            self._status(f"Inicialização: {nome}")

            def quadro(t, x, g, mem, brilho):
                if intro is None:
                    q = medida(x.size, mem["volta"]) if g == VENTOINHAS and x.size > 1 else np.zeros((x.size, 3))
                    return q * max(brilho, 0.3)
                final = _luzes((efeito or FIXA)[1], t, x, cor, mem)
                return np.clip(intro(t, x, g, final) * brilho, 0, 1)

            zonas = [(dev, _grupo(dev), zs) for dev, zs in alvos]
            xk, mk = np.array([0.5]), {"grupo": TECLADO, "luz": proprio_kb}
            _por_segunda_cor(cfg, alvos, mk)
            inicio = prox = time.monotonic()
            while self._pedido == pedido:
                t = time.monotonic() - inicio
                if t >= duracao:
                    break
                for dev, g, zs in zonas:
                    b = _brilho(cfg, dev.name) / 100.0
                    dev.set_colors(_quadro([(quadro(t, x, g, m, b), m) for x, m in zs]), fast=True)
                if teclado is not None:
                    teclado.cor(_bytes(quadro(t, xk, TECLADO, mk, _brilho(cfg, nome_kb) / 100.0)[0]).tolist())
                self.quadros += 1
                prox = max(prox + 1.0 / 30, time.monotonic())
                with self._novo:
                    self._novo.wait_for(lambda: self._pedido != pedido, max(0.0, prox - time.monotonic()))
        finally:
            for fechar in ([teclado.fechar] if teclado else []) + [client.disconnect]:
                try:
                    fechar()
                except Exception:
                    pass

    def _animar(self, cfg, refresh_names):
        while not self._parar.is_set():
            try:
                self._animar_uma_vez(cfg, refresh_names)
            except Exception as e:
                log.exception("Efeito interrompido")
                self._status(f"Efeito parou: {e}. Tentando de novo em 10 s")
                self._parar.wait(10)

    def _animar_uma_vez(self, cfg, refresh_names):
        nome, func, _, kb_modo = EFEITOS_PC.get(cfg["efeito"]) or COPIAS.get(cfg["efeito"]) or FIXA
        cor = _cor_led(cfg["cor"])
        ativos, proprios = cfg.get("dispositivos", {}), _proprios(cfg)
        self._vivo = True

        def vel(n):
            return int(proprios.get(n, cfg).get("velocidade", 100)) / 100.0
        self._status("Abrindo efeito...")
        client, started = self._connect()
        self._dono = self._dono or started
        teclado = None
        try:
            tem_kb = keyboard.nome()
            self._anotar(tem_kb, client)
            if refresh_names:
                refresh_names(self.device_names)
            alvos, feitos, falha = self._preparar_ao_vivo(client, cfg)
            proprio_kb = proprios.get(tem_kb)
            if proprio_kb:
                kb_modo = EFEITOS_PC[proprio_kb["efeito"]][3]
            if tem_kb and (proprio_kb or ativos.get(tem_kb, True)):
                try:
                    if kb_modo and (proprio_kb or not self._junto):
                        self._vivo = False
                        m, v, arco = kb_modo
                        b = _brilho(cfg, tem_kb)
                        keyboard.apply(b > 0, (m, v, keyboard.ARCO_IRIS if arco else keyboard.COR_FIXA),
                                       _hex_led((proprio_kb or cfg)["cor"]), b)
                    else:
                        teclado = keyboard.AoVivo(100)      # brilho aplicado na própria cor
                    feitos.insert(0, tem_kb)
                except Exception as e:
                    log.exception("Falha no teclado")
                    falha += f" | FALHA no teclado: {e}"
            self._status(f"Efeito {nome}: {', '.join(feitos) or 'nenhum dispositivo'}{falha}")

            xk, mk = np.array([0.5]), {"grupo": TECLADO, "luz": proprio_kb}
            _por_segunda_cor(cfg, alvos, mk)
            alvos = [(dev, vel(dev.name), zonas) for dev, zonas in alvos]
            inicio = prox = self._relogio = time.monotonic()
            while not self._parar.is_set():
                t, agora = time.monotonic() - inicio, self._cfg
                for dev, v, zonas in alvos:
                    dev.set_colors(_quadro([(_luzes(func, t * v, x, cor, mem), mem) for x, mem in zonas],
                                           _brilho(agora, dev.name) / 100.0), fast=True)
                if teclado is not None:
                    c = _luzes(func, t * vel(tem_kb), xk, cor, mk)[0] * _brilho(agora, tem_kb) / 100.0
                    teclado.cor(_bytes(c).tolist())
                self.quadros += 1
                prox = max(prox + 1.0 / FPS_EFEITOS, time.monotonic())
                self._parar.wait(max(0.0, prox - time.monotonic()))
        finally:
            for fechar in ([teclado.fechar] if teclado else []) + [client.disconnect]:
                try:
                    fechar()
                except Exception:
                    pass

    def cor_ventoinhas(self, cfg, mem):
        """Uma cor do efeito das ventoinhas, no mesmo relógio delas, para o controle acompanhar. None = desligadas."""
        from .dualsense_efeitos import ponto
        if not (cfg.get("ligado", True) and cfg.get("ventoinhas_ligadas", True)):
            return None
        func = (EFEITOS_PC.get(cfg["efeito"]) or COPIAS.get(cfg["efeito"]) or FIXA)[1]
        if mem.get("func") is not func:             # trocou o efeito: a memória do antigo não serve
            mem.clear()
            mem.update(func=func, grupo=0)
        mem["cor2"], mem["fundo"] = _cor_led(cfg.get("cor2", "#FF2020")), _cor_led(cfg.get("fundo", "#000000"))
        mem["largura"] = int(cfg.get("largura", 30)) / 100.0
        t = (time.monotonic() - (self._relogio or 0.0)) * int(cfg.get("velocidade", 100)) / 100.0
        return ponto(func, t, _cor_led(cfg["cor"]), mem) * int(cfg.get("brilho", 100)) / 100.0

    def painel_aberto(self, fitas, sim):
        self._bt.segurar(fitas.values(), sim)

    def adiantar_fita(self, ms):
        self._bt.adianto = ms

    def _fita_falhou(self, texto):
        self._separados_feitos = None       # o próximo clique manda de novo
        self._status(texto)

    def _aplicar_separados(self, cfg):
        """Teclado e barra com escolha própria. Só toca neles quando a escolha muda."""
        ligado = bool(cfg.get("ligado", True))
        escolhas = {n: {**SEPARADO_PADRAO, **cfg.get("separados", {}).get(n, {})}
                    for n, segue in cfg.get("dispositivos", {}).items() if not segue}
        escolhas = {n: e for n, e in escolhas.items() if e["efeito"] != "nao-mexer"}
        self._amb.definir({n: {"brilho": int(e["brilho"]), "lados": int(e.get("lados", 3)),
                               "inverter": bool(e.get("inverter")),
                               "ordem": next((list(a["ordem"]) for k, a in self._ajustes.items()
                                              if k.startswith(n + "|") and "ordem" in a), list(NORMAL))}
                           for n, e in escolhas.items() if e["efeito"] == TELA and ligado and n not in self._fitas})
        chave = json.dumps([ligado, escolhas, {k: v.get("ordem") for k, v in self._ajustes.items()}], sort_keys=True)
        if chave == self._separados_feitos:
            return
        falhas = []
        proprios = _proprios(cfg)               # esses vão junto com o efeito das ventoinhas
        escolhas = {n: e for n, e in escolhas.items() if not (ligado and e["efeito"] == TELA) and n not in proprios}

        def args(e):
            return ligado and e["efeito"] != "desligado", e["efeito"], e["cor"], int(e["brilho"])
        for n in [n for n in escolhas if n in self._fitas]:
            e = escolhas.pop(n)
            lig, ef, c, b = args(e)
            self._bt.mandar(self._fitas[n], lig, ef, _hex_led(c), b, int(e.get("velocidade", 100)), None,
                            _hex_led(e.get("cor2", "#FF2020")))
        nome_kb = keyboard.nome()
        kb = escolhas.pop(nome_kb, None)
        if kb:
            try:
                lig, ef, c, b = args(kb)
                keyboard.apply(lig, keyboard.modo(nome_kb, kb), _hex_led(c), b)
            except Exception as e:
                log.exception("Falha no teclado")
                falhas.append(f"{nome_kb}: {e}")
        if escolhas:
            client, started = self._connect()
            self._dono = self._dono or started
            try:
                for dev in client.devices:
                    if dev.name in escolhas:
                        self._apply_device(dev, *args(escolhas[dev.name]), int(cfg.get("leds_por_conector", 100)))
            finally:
                client.disconnect()
        if falhas:
            self._status("FALHA em " + "; ".join(falhas))
        else:
            self._separados_feitos = chave
            log.info("Separados aplicados: %s", chave)

    def apply(self, led_cfg: dict, refresh_names=None, intro="nenhuma"):
        """Bloqueante: chame numa thread."""
        pedido = self._novo_pedido()    # um comando novo interrompe a inicialização
        with self._lock:
            if pedido != self._pedido:
                return                  # já chegou outro mais novo, com a configuração atual
            resumo = _fora_brilho(led_cfg)
            proprios = _proprios(led_cfg)
            # só o brilho mudou: o efeito continua de onde está, e a fita não sai do ritmo
            so_brilho = (intro == "nenhuma" and self._vivo and self._anim is not None and self._anim.is_alive()
                         and resumo == self._feita)
            if not so_brilho:
                self._parar_animacao()
                self._relogio = None
            self._feita = resumo
            self._ajustes = led_cfg.get("conectores", {})
            self._fitas = dict(led_cfg.get("fitas", {}))
            self._bt.soltar(self._fitas.values())
            self._bt.adianto = int(led_cfg.get("fita_adianto", 60))
            seguem = [n for n in self._fitas if led_cfg.get("dispositivos", {}).get(n, True)]
            self._junto = bool(seguem or proprios) and led_cfg.get("efeito") in COPIAS
            try:
                self._aplicar_separados(led_cfg)
            except Exception:
                log.exception("Falha nos aparelhos separados")
            # daqui para baixo só entram as ventoinhas e quem as acompanha
            led_cfg = {**led_cfg, "ligado": led_cfg.get("ligado", True) and led_cfg.get("ventoinhas_ligadas", True)}
            if proprios and not led_cfg["ligado"]:
                led_cfg["apagadas"] = True
            for n in seguem:
                self._bt.mandar(self._fitas[n], bool(led_cfg.get("ligado", True)), led_cfg.get("efeito", "fixo"),
                                _hex_led(led_cfg.get("cor", "#FFFFFF")), _brilho(led_cfg, n),
                                int(led_cfg.get("velocidade", 100)), lambda: self._relogio,
                                _hex_led(led_cfg.get("cor2", "#FF2020")))
            if led_cfg.get("apagadas"):
                led_cfg["ligado"] = True        # o efeito roda por causa dos outros; as ventoinhas ficam em 0
            self._cfg = led_cfg
            if so_brilho:
                return
            if led_cfg.get("ligado", True) and (intro == "medir" or INTROS.get(intro, INTROS["nenhuma"])[1]):
                try:
                    self._tocar_intro(led_cfg, intro, pedido)
                    if pedido != self._pedido:
                        return
                except Exception:
                    log.exception("Falha no efeito de inicialização")
            # o acerto de cores vale para o modo ao vivo; os modos da placa têm uma cor só
            mistura = led_cfg.get("efeito") in COPIAS and (
                self._junto or any("ordem" in a or "modelo" in a for a in self._ajustes.values()))
            mistura = mistura or bool(proprios) or any(a.get("luz") and modelos.do_ajuste(a) for a in self._ajustes.values())
            if led_cfg.get("ligado", True) and (led_cfg.get("efeito") in EFEITOS_PC or mistura):
                self._parar.clear()
                self._anim = threading.Thread(target=self._animar, args=(dict(led_cfg), refresh_names),
                                              name="efeitos", daemon=True)
                self._anim.start()
                return
            ligado = bool(led_cfg.get("ligado", True))
            efeito = led_cfg.get("efeito", "fixo")
            cor = led_cfg.get("cor", "#FFFFFF")
            ativos = led_cfg.get("dispositivos", {})
            n_leds = int(led_cfg.get("leds_por_conector", 100))
            self._status("Aplicando LEDs...")
            feitos, falhas = [], []
            nome_kb = keyboard.nome()
            if nome_kb and ativos.get(nome_kb, True):
                try:
                    keyboard.apply(ligado, efeito, _hex_led(cor), _brilho(led_cfg, nome_kb))
                    feitos.append(nome_kb)
                except Exception as e:
                    log.exception("Falha no teclado")
                    falhas.append(f"{nome_kb}: {e}")
            client, started = self._connect()
            try:
                self._anotar(nome_kb, client)
                if refresh_names:
                    refresh_names(self.device_names)
                for dev in client.devices:
                    if not ativos.get(dev.name, True):
                        continue
                    try:
                        self._apply_device(dev, ligado, efeito, cor, _brilho(led_cfg, dev.name), n_leds)
                        feitos.append(dev.name)
                    except Exception as e:
                        log.exception("Falha em %s", dev.name)
                        falhas.append(f"{dev.name}: {e}")
            finally:
                try:
                    client.disconnect()
                except Exception:
                    pass
            self._dono = self._dono or started
            if led_cfg.get("fechar_openrgb", True):
                self._fechar_depois()
            estado = NOMES_EFEITOS.get(efeito, efeito) if ligado else "desligados"
            self._status(f"LEDs {estado}: {', '.join(feitos) or 'nenhum dispositivo'}"
                         + (f" | FALHA em {'; '.join(falhas)}" if falhas else ""))
