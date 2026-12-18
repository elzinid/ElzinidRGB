"""Controle da telinha redonda 2.1" 480x480 (Turing / TURZX, revisão C).

Tudo roda numa thread só, que é dona da porta serial.
- Imagem parada: envia uma vez e fica dormindo (custo ~0).
- GIF ou vídeo: gravado no cartão da tela, que toca sozinha (video.py).
- Reserva, se isso falhar (sem ffmpeg, por exemplo): os quadros do GIF são convertidos uma vez só; depois cada quadro é só uma
  escrita na USB. A taxa é limitada por fps_max e o tempo do GIF é respeitado
  pulando quadros, então a velocidade da animação fica certa.
"""
import bisect
import logging
import os
import queue
import sys
import threading
import time

import numpy as np
import serial
from PIL import Image, ImageOps, ImageSequence

from . import video
from .config import ROOT

_LIB = os.path.join(ROOT, "vendor", "turing-smart-screen-python")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

from library.lcd.lcd_comm import Orientation  # noqa: E402
from library.lcd.lcd_comm_rev_c import Command, LcdCommRevC, Padding, SubRevision  # noqa: E402

log = logging.getLogger("rgbhub.tela")

SIZE = 480
FRAME_MEMORY_LIMIT = 120 * 1024 * 1024   # memória máxima para os quadros de um GIF
DIFF_TOLERANCE = 6                       # ignora ruído de compressão do GIF


def _pad250(data: bytes) -> bytes:
    rest = len(data) % 250
    return data if rest == 0 else data + b"\x00" * (250 - rest)


class ScreenController:
    def __init__(self, on_status=None):
        self._q = queue.Queue()
        self._lcd = None
        self._on_status = on_status or (lambda msg: None)
        self._frames = []        # payloads prontos ou imagens PIL
        self._shown = None       # último quadro mostrado (para mandar só a diferença)
        self._timeline = []      # fim acumulado de cada quadro (s)
        self._total = 0.0
        self._start = 0.0
        self._last_idx = -1
        self._playing = False
        self._on = True
        self._settings = {}
        self.frames_sent = 0
        self._video = False      # a tela está tocando um vídeo do cartão
        self._avisou = False
        self._thread = threading.Thread(target=self._run, name="tela", daemon=True)
        self._thread.start()

    # ---------- API pública (thread-safe) ----------
    def apply(self, tela_cfg: dict):
        self._q.put(("apply", dict(tela_cfg)))

    def set_brightness(self, level: int):
        """Só o brilho, sem reenviar a imagem."""
        self._q.put(("brilho", int(level)))

    def set_on(self, on: bool):
        self._q.put(("on", on))

    def stop(self):
        self._q.put(("stop", None))
        self._thread.join(timeout=5)

    # ---------- thread ----------
    def _status(self, msg):
        log.info(msg)
        try:
            self._on_status(msg)
        except Exception:
            pass

    def _connect(self):
        if self._lcd is not None:
            return True
        port = LcdCommRevC.auto_detect_com_port()
        if not port:
            if not self._avisou:            # tenta de novo a cada 10 s, mas avisa uma vez só
                self._avisou = True
                self._status("Telinha não encontrada (está conectada? o TURZX está fechado?)")
            return False
        try:        # a biblioteca encerra o programa inteiro se a porta estiver ocupada
            serial.Serial(port, 115200, timeout=1, rtscts=True).close()
        except serial.SerialException:
            if not self._avisou:
                self._avisou = True
                self._status("A telinha está em uso por outro programa (feche o TURZX)")
            return False
        self._avisou = False
        lcd = LcdCommRevC(com_port=port, display_width=SIZE, display_height=SIZE)
        lcd.lcd_serial.write_timeout = 10
        if not self._responde(lcd):
            # O último envio foi cortado no meio e a tela espera o resto do quadro:
            # completa com zeros e reabre a porta, que volta ao normal.
            log.warning("Tela sem resposta: completando o quadro interrompido")
            lcd.lcd_serial.write(b"\0" * (250 * 4200))
            time.sleep(0.5)
            lcd.closeSerial()
            lcd.openSerial()
            lcd.lcd_serial.write_timeout = 10
            if not self._responde(lcd, 12):
                lcd.closeSerial()
                raise RuntimeError("a tela não responde (tente reconectar o cabo USB)")
        lcd.InitializeComm()
        if lcd.sub_revision != SubRevision.REV_2INCH:
            lcd.closeSerial()
            raise RuntimeError("este modelo de telinha não é compatível (só a redonda de 2,1\")")
        lcd.SetOrientation(orientation=Orientation.LANDSCAPE)  # sem rotação interna
        self._lcd = lcd
        self._video = True       # pode ter ficado tocando da última vez: para antes de usar
        self._status(f"Tela conectada em {port}")
        return True

    @staticmethod
    def _responde(lcd, vezes=3):
        c = video.Cartao(lcd.lcd_serial)
        return any(c.ola().startswith("chs_") for _ in range(vezes))

    def _disconnect(self):
        if self._lcd is not None:
            try:
                self._lcd.closeSerial()
            except Exception:
                pass
        self._lcd = None
        self._shown = None
        self._video = False

    def _prepare(self, img: Image.Image) -> Image.Image:
        img = ImageOps.fit(img.convert("RGB"), (SIZE, SIZE), Image.LANCZOS)
        rot = int(self._settings.get("girar", 0)) % 360
        if rot:
            img = img.rotate(-rot)
        return img

    def _send_full(self, arr: np.ndarray):
        lcd = self._lcd
        payload = _pad250(lcd._generate_full_image(Image.fromarray(arr)))
        with lcd.update_queue_mutex:
            lcd._send_command(Command.PRE_UPDATE_BITMAP)
            lcd._send_command(Command.START_DISPLAY_BITMAP, padding=Padding.START_DISPLAY_BITMAP)
            lcd._send_command(Command.DISPLAY_BITMAP_2INCH,
                              payload=bytearray(int(SIZE * SIZE / 64).to_bytes(2, "big")))
            lcd.WriteData(payload)
            lcd.ReadData(1024)
            lcd._send_command(Command.QUERY_STATUS, readsize=1024)
        self._shown = arr

    def _send_diff(self, arr: np.ndarray):
        """Manda só o retângulo que mudou desde o último quadro mostrado."""
        if self._shown is None:
            return self._send_full(arr)
        changed = np.any(np.abs(arr.astype(np.int16) - self._shown) > DIFF_TOLERANCE, axis=2)
        rows = np.flatnonzero(changed.any(axis=1))
        if rows.size == 0:
            return
        cols = np.flatnonzero(changed.any(axis=0))
        y0, y1, x0, x1 = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
        if (y1 - y0) * (x1 - x0) > SIZE * SIZE * 0.75:
            return self._send_full(arr)
        self._lcd.DisplayPILImage(Image.fromarray(np.ascontiguousarray(arr[y0:y1, x0:x1])),
                                  x=int(x0), y=int(y0))
        self._shown = arr

    def _load_media(self):
        self._frames, self._timeline, self._total = [], [], 0.0
        self._playing = False
        path = self._settings.get("arquivo") or ""
        if not path or not os.path.isfile(path):
            self._send_full(np.zeros((SIZE, SIZE, 3), np.uint8))
            if path:
                self._status(f"Arquivo não encontrado: {path}")
            return

        eh_video = path.lower().endswith(video.EXT_VIDEO)
        src = None if eh_video else Image.open(path)
        n = 0 if eh_video else getattr(src, "n_frames", 1)
        if eh_video or (n > 1 and path.lower().endswith(".gif")):
            try:
                cartao, nome = video.preparar(self._lcd.lcd_serial, path, self._settings.get("girar", 0), self._status)
                self._video = True
                cartao.tocar(nome)
                self._status(f"Tocando na telinha: {os.path.basename(path)}")
                return
            except serial.SerialException:
                raise
            except Exception as e:
                log.exception("Vídeo no cartão falhou")
                self._parar_video()
                if eh_video:
                    self._status(f"Não consegui tocar o vídeo: {e}")
                    return
                self._status(f"Tocando pela USB, mais lento: {e}")
        if n <= 1:
            self._send_full(np.asarray(self._prepare(src)))
            self._status(f"Imagem na tela: {os.path.basename(path)}")
            return

        # GIFs enormes: guarda 1 a cada `step` quadros para limitar a memória
        step = max(1, -(-n * SIZE * SIZE * 3 // FRAME_MEMORY_LIMIT))
        t = 0.0
        for i, frame in enumerate(ImageSequence.Iterator(src)):
            t += max(frame.info.get("duration", 100) or 100, 20) / 1000.0
            if i % step == 0:
                self._frames.append(np.asarray(self._prepare(frame)))
                self._timeline.append(t)
            else:
                self._timeline[-1] = t
        self._total = t
        self._start = time.monotonic()
        self._last_idx = -1
        self._playing = True
        self._status(f"GIF na tela: {os.path.basename(path)} ({n} quadros)")

    def _parar_video(self):
        if self._video:
            video.Cartao(self._lcd.lcd_serial).parar()
            self._video = False
            self._shown = None

    def _frame_at(self, now):
        pos = (now - self._start) % self._total
        return min(bisect.bisect_right(self._timeline, pos), len(self._frames) - 1)

    def _do_apply(self, cfg):
        self._settings = cfg
        self._on = bool(cfg.get("ligada", True))
        if not self._connect():
            return
        self._parar_video()
        self._lcd.SetBrightness(level=int(cfg.get("brilho", 60)) if self._on else 0)
        if self._on:
            self._load_media()
        else:
            self._playing = False
            self._send_full(np.zeros((SIZE, SIZE, 3), np.uint8))
            self._status("Tela desligada")

    def _run(self):
        retry_at = 0.0
        while True:
            timeout = None
            if self._playing and self._on:
                fps = max(1, min(int(self._settings.get("fps_max", 12)), 30))
                timeout = 1.0 / fps
            elif self._lcd is None and self._settings:
                timeout = max(0.0, retry_at - time.monotonic()) or 10.0

            try:
                cmd, arg = self._q.get(timeout=timeout)
            except queue.Empty:
                cmd, arg = None, None

            try:
                if cmd == "stop":
                    self._disconnect()
                    return
                if cmd == "apply":
                    self._do_apply(arg)
                elif cmd == "brilho":
                    self._settings["brilho"] = arg
                    if self._lcd is not None and self._on:
                        self._lcd.SetBrightness(level=arg)
                elif cmd == "on":
                    self._settings["ligada"] = arg
                    self._do_apply(self._settings)
                elif cmd is None and self._lcd is None and self._settings:
                    self._do_apply(self._settings)          # tenta reconectar
                elif cmd is None and self._playing and self._on:
                    idx = self._frame_at(time.monotonic())
                    if idx != self._last_idx:
                        self._send_diff(self._frames[idx])
                        self._last_idx = idx
                        self.frames_sent += 1
            except Exception as e:  # USB desconectou, etc.
                log.exception("Erro na tela")
                self._status(f"Erro na tela: {e}. Tentando de novo em 10 s")
                self._disconnect()
                self._playing = False
                retry_at = time.monotonic() + 10
