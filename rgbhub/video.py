"""GIF/vídeo tocado pela própria telinha, a partir do cartão de memória dela.

A USB só passa uns 3 MB/s, pouco para animar quadro a quadro. Aqui a animação é
convertida uma vez para MP4, gravada no cartão e tocada pela tela: fica fluida e
não gasta nada do PC. Comandos documentados pela comunidade em
https://github.com/mathoudebine/turing-smart-screen-python/issues/90

Só cria e apaga arquivos com o nosso prefixo; os outros do cartão são do usuário.
"""
import glob
import hashlib
import logging
import os
import shutil
import subprocess
import tempfile
import time

from .config import ROOT

log = logging.getLogger("rgbhub.video")

PASTA = "/mnt/SDCARD/video/"
PREFIXO = "centralrgb_"
MAX_GUARDADOS = 8
SIZE = 480
FPS = 25
MIN_SEGUNDOS = 20           # repete GIFs curtos, para a emenda do vídeo aparecer pouco
MAX_SEGUNDOS = 300
VERSAO = "1"                # mude se a conversão mudar
EXT_VIDEO = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v")


def achar_ffmpeg():
    junto = os.path.join(ROOT, "ffmpeg", "ffmpeg.exe")      # veio com o instalador
    if os.path.isfile(junto):
        return junto
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    base = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet")
    for p in (os.path.join(base, "Links", "ffmpeg.exe"),
              os.path.join(base, "Packages", "Gyan.FFmpeg*", "*", "bin", "ffmpeg.exe")):
        achados = glob.glob(p)
        if achados:
            return achados[0]
    return None


def nome_no_cartao(arquivo, girar):
    h = hashlib.sha1(f"{VERSAO}|{int(girar) % 360}|".encode())
    with open(arquivo, "rb") as f:
        while bloco := f.read(1 << 20):
            h.update(bloco)
    return f"{PREFIXO}{h.hexdigest()[:12]}.mp4"


def _duracao_gif(arquivo):
    from PIL import Image, ImageSequence
    with Image.open(arquivo) as im:
        return sum(max(f.info.get("duration", 100) or 100, 20) for f in ImageSequence.Iterator(im)) / 1000.0


def converter(arquivo, girar, destino):
    ffmpeg = achar_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg não encontrado")
    giro = {90: "transpose=1,", 180: "hflip,vflip,", 270: "transpose=2,"}.get(int(girar) % 360, "")
    vf = (f"fps={FPS},scale={SIZE}:{SIZE}:force_original_aspect_ratio=increase:flags=lanczos,"
          f"crop={SIZE}:{SIZE},{giro}format=yuv420p")
    entrada = []
    if arquivo.lower().endswith(".gif"):
        dur = _duracao_gif(arquivo)
        voltas = max(1, -(-MIN_SEGUNDOS // max(dur, 0.05)))
        entrada = ["-ignore_loop", "1", "-stream_loop", str(int(voltas) - 1)]
    cmd = [ffmpeg, "-y", "-v", "error", "-nostdin", *entrada, "-i", arquivo, "-an", "-sn", "-t", str(MAX_SEGUNDOS),
           "-vf", vf, "-c:v", "libx264", "-profile:v", "baseline", "-level", "3.1", "-preset", "veryfast",
           "-crf", "20", "-maxrate", "4M", "-bufsize", "4M", "-g", str(FPS), "-threads", "4",
           "-movflags", "+faststart", destino]
    r = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=300,
                       creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    if r.returncode != 0 or not os.path.getsize(destino):
        raise RuntimeError("conversão falhou: " + r.stderr.decode(errors="ignore")[-300:])


class Cartao:
    """Comandos de arquivo e vídeo na porta serial já aberta da tela."""

    _tocou_em = 0.0

    def __init__(self, ser):
        self.s = ser

    def _cmd(self, b, espera=2.0, n=1024):
        b = bytearray(b)
        b += b"\0" * (-len(b) % 250)
        antes, self.s.timeout = self.s.timeout, espera
        try:
            self.s.reset_input_buffer()
            self.s.write(bytes(b))
            return self.s.read(n).rstrip(b"\0").decode("ascii", "ignore")
        finally:
            self.s.timeout = antes

    def ola(self):
        return self._cmd(bytes.fromhex("01ef6900000001000000c5d3"), espera=0.6, n=23)

    def _insistir(self, comando, ok, vezes=4):
        """A tela às vezes ignora um comando: confere a resposta e repete."""
        r = ""
        for i in range(vezes):
            if i:
                time.sleep(0.2 * i)
                self.ola()
            r = comando()
            if ok(r):
                return r
            log.info("resposta inesperada (%d): %r", i + 1, r[:60])
        return r

    def _path(self, op, caminho, extra=b"", **kw):
        p = caminho.encode("ascii")
        return self._cmd(bytes([op, 0xEF, 0x69, 0, 0, 0, len(p), 0, 0, 0]) + p + extra, **kw)

    def parar(self):
        # Nos primeiros instantes do vídeo a tela ignora a parada.
        time.sleep(max(0.0, Cartao._tocou_em + 2.0 - time.monotonic()))
        # O 0x79 vai uma vez só: repetir faz a tela recomeçar a parada.
        self._cmd(bytes([0x79, 0xEF, 0x69, 0, 0, 0, 1]), espera=0.4)
        r = ""
        for _ in range(12):
            r = self._cmd(bytes([0x96, 0xEF, 0x69, 0, 0, 0, 1]), espera=0.4)
            if "media_stop" in r:
                return r
        log.warning("a tela não confirmou a parada: %r", r[:60])
        return r

    def listar(self):
        r = self._insistir(lambda: self._path(0x65, PASTA, n=10240, espera=0.5), lambda r: r.startswith("result"))
        return [f for f in r.partition("file:")[2].split("/") if f]

    def tamanho(self, nome):
        r = self._insistir(lambda: self._path(0x6E, PASTA + nome, espera=1.0), str.isdigit)
        return int(r) if r.isdigit() else 0

    def apagar_nosso(self, nome):
        assert nome.startswith(PREFIXO)
        self._path(0x66, PASTA + nome, espera=1.0)

    def enviar(self, local, nome, progresso=lambda pct: None):
        with open(local, "rb") as f:
            dados = f.read()
        r = self._path(0x6F, PASTA + nome, len(dados).to_bytes(4, "little"))
        if "success" not in r and "sucess" not in r:
            raise RuntimeError(f"a tela não criou o arquivo ({r!r})")
        pacote = bytearray()
        for i in range(0, len(dados), 249):
            pacote += dados[i:i + 249] + b"\0"
        pacote += b"\0" * (-len(pacote) % 250)
        passo = 250 * 400
        for i in range(0, len(pacote), passo):
            self.s.write(bytes(pacote[i:i + passo]))
            progresso(min(100, int((i + passo) * 100 / len(pacote))))
        antes, self.s.timeout = self.s.timeout, 10
        try:
            r = self.s.read(1024).rstrip(b"\0").decode("ascii", "ignore")
        finally:
            self.s.timeout = antes
        log.info("envio de %s: %d bytes, resposta %r", nome, len(dados), r)
        if self.tamanho(nome) != len(dados):
            raise RuntimeError("o arquivo chegou incompleto na tela")

    def tocar(self, nome):
        self.ola()
        r = self._insistir(lambda: self._path(0x78, PASTA + nome, espera=1.5), lambda r: "succes" in r or "sucess" in r)
        log.info("tocar %s: %r", nome, r)
        Cartao._tocou_em = time.monotonic()
        if "success" not in r and "sucess" not in r:
            raise RuntimeError(f"a tela não tocou o vídeo ({r!r})")


def preparar(ser, arquivo, girar, status=lambda m: None):
    """Garante o vídeo no cartão e devolve o nome dele. A conversão só ocorre uma vez."""
    cartao = Cartao(ser)
    nome = nome_no_cartao(arquivo, girar)
    cartao.parar()
    existentes = cartao.listar()
    if nome in existentes and cartao.tamanho(nome) > 0:
        log.info("%s já está no cartão", nome)
        return cartao, nome
    tmp = os.path.join(tempfile.gettempdir(), nome)
    try:
        status("Convertendo a animação...")
        t = time.monotonic()
        converter(arquivo, girar, tmp)
        log.info("convertido em %.1fs: %d bytes", time.monotonic() - t, os.path.getsize(tmp))
        nossos = [n for n in existentes if n.startswith(PREFIXO)]
        for velho in nossos[:max(0, len(nossos) - MAX_GUARDADOS + 1)]:
            cartao.apagar_nosso(velho)
        ultimo = [-20]

        def prog(p):
            if p - ultimo[0] >= 20:
                ultimo[0] = p
                status(f"Gravando na telinha... {p}%")
        cartao.enviar(tmp, nome, prog)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return cartao, nome
