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

from . import keyboard
from .config import ROOT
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
SEPARADO_PADRAO = {"efeito": "nao-mexer", "cor": "#FFFFFF", "brilho": 100}


# chave do efeito animado -> modo do próprio aparelho, para quem não aceita cor ao vivo
RESERVA = {"pc-onda": "arco-iris", "pc-ciclo": "arco-iris", "pc-aurora": "arco-iris", "pc-lava": "arco-iris"}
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
    return [RGBColor(*c) for q, mem in partes
            for c in _bytes(np.asarray(q)[:, list(mem.get("ordem", NORMAL))] * brilho).tolist()]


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
        acerto = _ajuste(ajustes, dev, z).get("leds")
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
        self.device_zonas = {}          # nome -> [[zona, tamanho ajustável?], ...]
        self._ajustes = {}              # acertos por conector, da última configuração
        self.device_tipos = {}          # nome -> tipo informado pelo OpenRGB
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

    def _anotar(self, nome_kb, client):
        self.device_tipos = {**({nome_kb: "KEYBOARD"} if nome_kb else {}), **{d.name: d.type.name for d in client.devices}}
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
                return diagnostico.montar(client.devices if client else [], erro)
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
    @staticmethod
    def _size_zones(dev, n):
        """Conectores ARGB (JRAINBOW) vêm com 0 LEDs: sem tamanho, nada chega às ventoinhas."""
        for i, z in enumerate(dev.data.zones):
            if z.leds_min == z.leds_max:
                continue  # tamanho fixo
            if z.num_leds and dev.type.name != "MOTHERBOARD":
                continue  # controladora que já sabe o próprio tamanho
            alvo = max(z.leds_min, min(n, z.leds_max))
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
        acertado = any("ordem" in _ajuste(self._ajustes, dev, z) for z in dev.zones)
        if ligado and efeito == "fixo" and acertado and _find_mode(dev, ["direct"]) and self._entrar_direct(dev):
            # o acerto foi feito neste modo, e os outros da placa podem ter outra ordem
            dev.set_colors(_quadro([(np.tile(_cor_led(cor), (x.size, 1)), m)
                                    for x, m in _zonas(dev, 24, self._ajustes)], brilho / 100.0), fast=True)
            return
        ordem = ordens.pop() if len(ordens) == 1 else NORMAL
        rgb = RGBColor(*_bytes(_cor_led(cor)[list(ordem)]).tolist())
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
        self._parar_animacao()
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
                if self._dono and self._anim is None and pedido == self._pedido:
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
        """Acende só um conector: canal 0, 1 ou 2 puro, ou "medir". Bloqueante."""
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
                    puro = np.eye(3)[canal] if canal != "medir" else None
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
        ativos = cfg.get("dispositivos", {})
        alvos, feitos, falha = [], [], ""
        for dev in client.devices:
            if not ativos.get(dev.name, True):
                continue
            if _find_mode(dev, ["direct"]) is None:
                try:        # não aceita cor ao vivo: usa o efeito mais parecido do próprio aparelho
                    self._apply_device(dev, True, RESERVA.get(cfg.get("efeito"), "fixo"), cfg.get("cor", "#FFFFFF"),
                                       int(cfg.get("brilho", 100)), int(cfg.get("leds_por_conector", 100)))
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
            alvos.append((dev, zonas))
            feitos.append(dev.name)
        return alvos, feitos, falha

    def _tocar_intro(self, cfg, chave, pedido):
        """Efeito de inicialização: toca uma vez e termina nas cores do efeito escolhido."""
        nome, intro, duracao = INTROS.get(chave) or ("medindo a ventoinha", None, 5.0)
        cor = _cor_led(cfg["cor"])
        brilho = int(cfg.get("brilho", 100)) / 100.0
        efeito = EFEITOS_PC.get(cfg.get("efeito"))
        client, started = self._connect()
        self._dono = self._dono or started
        teclado = None
        try:
            alvos, feitos, _ = self._preparar_ao_vivo(client, cfg)
            nome_kb = keyboard.nome()
            if nome_kb and cfg.get("dispositivos", {}).get(nome_kb, True):
                try:
                    teclado = keyboard.AoVivo(100)      # brilho aplicado na própria cor
                except Exception:
                    log.exception("Teclado fora da inicialização")
            self._status(f"Inicialização: {nome}")

            def quadro(t, x, g, mem):
                if intro is None:
                    q = medida(x.size, mem["volta"]) if g == VENTOINHAS and x.size > 1 else np.zeros((x.size, 3))
                    return q * max(brilho, 0.3)
                final = efeito[1](t, x, cor, mem) if efeito else np.broadcast_to(cor, (x.size, 3))
                return np.clip(intro(t, x, g, final) * brilho, 0, 1)

            zonas = [(dev, _grupo(dev), zs) for dev, zs in alvos]
            xk, mk = np.array([0.5]), {"grupo": TECLADO}
            inicio = prox = time.monotonic()
            while self._pedido == pedido:
                t = time.monotonic() - inicio
                if t >= duracao:
                    break
                for dev, g, zs in zonas:
                    dev.set_colors(_quadro([(quadro(t, x, g, m), m) for x, m in zs]), fast=True)
                if teclado is not None:
                    teclado.cor(_bytes(quadro(t, xk, TECLADO, mk)[0]).tolist())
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
        nome, func, _, kb_modo = EFEITOS_PC.get(cfg["efeito"]) or COPIAS[cfg["efeito"]]
        cor = _cor_led(cfg["cor"])
        brilho = int(cfg.get("brilho", 100))
        vel = int(cfg.get("velocidade", 100)) / 100.0
        ativos = cfg.get("dispositivos", {})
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
            if tem_kb and ativos.get(tem_kb, True):
                try:
                    if kb_modo:
                        m, v, arco = kb_modo
                        keyboard.apply(True, (m, v, keyboard.ARCO_IRIS if arco else keyboard.COR_FIXA),
                                       _hex_led(cfg["cor"]), brilho)
                    else:
                        teclado = keyboard.AoVivo(brilho)
                    feitos.insert(0, tem_kb)
                except Exception as e:
                    log.exception("Falha no teclado")
                    falha += f" | FALHA no teclado: {e}"
            self._status(f"Efeito {nome}: {', '.join(feitos) or 'nenhum dispositivo'}{falha}")

            xk, mk = np.array([0.5]), {"grupo": TECLADO}
            inicio = prox = time.monotonic()
            while not self._parar.is_set():
                t = (time.monotonic() - inicio) * vel
                for dev, zonas in alvos:
                    dev.set_colors(_quadro([(np.clip(func(t, x, cor, mem), 0, 1), mem) for x, mem in zonas],
                                           brilho / 100.0), fast=True)
                if teclado is not None:
                    c = np.clip(func(t, xk, cor, mk)[0], 0, 1) * 255
                    teclado.cor(c.astype(int).tolist())
                self.quadros += 1
                prox = max(prox + 1.0 / FPS_EFEITOS, time.monotonic())
                self._parar.wait(max(0.0, prox - time.monotonic()))
        finally:
            for fechar in ([teclado.fechar] if teclado else []) + [client.disconnect]:
                try:
                    fechar()
                except Exception:
                    pass

    def _aplicar_separados(self, cfg):
        """Teclado e barra com escolha própria. Só toca neles quando a escolha muda."""
        ligado = bool(cfg.get("ligado", True))
        escolhas = {n: {**SEPARADO_PADRAO, **cfg.get("separados", {}).get(n, {})}
                    for n, segue in cfg.get("dispositivos", {}).items() if not segue}
        escolhas = {n: e for n, e in escolhas.items() if e["efeito"] != "nao-mexer"}
        chave = json.dumps([ligado, escolhas, {k: v.get("ordem") for k, v in self._ajustes.items()}], sort_keys=True)
        if chave == self._separados_feitos:
            return
        falhas = []

        def args(e):
            return ligado and e["efeito"] != "desligado", e["efeito"], e["cor"], int(e["brilho"])
        nome_kb = keyboard.nome()
        kb = escolhas.pop(nome_kb, None)
        if kb:
            try:
                lig, ef, c, b = args(kb)
                keyboard.apply(lig, ef, _hex_led(c), b)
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
            self._parar_animacao()
            self._ajustes = led_cfg.get("conectores", {})
            try:
                self._aplicar_separados(led_cfg)
            except Exception:
                log.exception("Falha nos aparelhos separados")
            if led_cfg.get("ligado", True) and (intro == "medir" or INTROS.get(intro, INTROS["nenhuma"])[1]):
                try:
                    self._tocar_intro(led_cfg, intro, pedido)
                    if pedido != self._pedido:
                        return
                except Exception:
                    log.exception("Falha no efeito de inicialização")
            # o acerto de cores vale para o modo ao vivo; os modos da placa têm uma cor só
            mistura = led_cfg.get("efeito") in COPIAS and any("ordem" in a for a in self._ajustes.values())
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
            brilho = int(led_cfg.get("brilho", 100))
            n_leds = int(led_cfg.get("leds_por_conector", 100))
            self._status("Aplicando LEDs...")
            feitos, falhas = [], []
            nome_kb = keyboard.nome()
            if nome_kb and ativos.get(nome_kb, True):
                try:
                    keyboard.apply(ligado, efeito, _hex_led(cor), brilho)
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
                        self._apply_device(dev, ligado, efeito, cor, brilho, n_leds)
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
