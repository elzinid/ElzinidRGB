"""Temperaturas e uso do computador, para a aba Início. Tudo sem permissão de administrador.

A do processador só sai com um driver e permissão de administrador, então quem lê é um programinha à parte
(pasta "sensor"), que o app acorda quando precisa. Sem ele, aproveita a do MSI Afterburner se já estiver aberto (formato em "MSI Afterburner\\SDK\\Include\\MAHMSharedMemory.h").
"""
import ctypes as C
import logging
import os
import struct
import subprocess
import time
import winreg
from ctypes import wintypes as W

import psutil

log = logging.getLogger("rgbhub.pc")
_k = C.WinDLL("kernel32", use_last_error=True)
_k.OpenFileMappingW.restype = _k.MapViewOfFile.restype = _k.CreateFileW.restype = C.c_void_p
_k.OpenFileMappingW.argtypes = [W.DWORD, W.BOOL, W.LPCWSTR]
_k.MapViewOfFile.argtypes = [C.c_void_p, W.DWORD, W.DWORD, W.DWORD, C.c_size_t]
_k.UnmapViewOfFile.argtypes = _k.CloseHandle.argtypes = [C.c_void_p]
_k.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, C.c_void_p]
_k.DeviceIoControl.argtypes = [C.c_void_p, W.DWORD, C.c_void_p, W.DWORD, C.c_void_p, W.DWORD, C.c_void_p, C.c_void_p]


# ---------- processador, pelo Afterburner ----------
def _temp_cpu(ler, agora):
    """ler(pos, n) devolve bytes da memória do Afterburner. None se não houver leitura recente."""
    sinal, _, cab, n, tam, quando = struct.unpack("<6I", ler(0, 24))
    if sinal != 0x4D41484D or agora - quando > 15 or not 1324 <= tam <= 8192 or n > 1024:
        return None
    nucleos = []
    for i in range(n):
        e = ler(cab + i * tam, 1304)
        nome, v = e[:260].split(b"\0")[0].decode("latin-1"), struct.unpack_from("<f", e, 1300)[0]
        if nome.startswith("CPU") and nome.endswith("temperature") and 0 < v < 150:
            if nome == "CPU temperature":
                return round(v)
            nucleos.append(v)
    return round(max(nucleos)) if nucleos else None


LEITOR = r"C:\Program Files\ElzinidRGB Sensor\TemperaturaCPU.exe"
_pedido = -60.0


def _graus(b):
    """Resposta do leitor -> graus. Ele manda "54.3", ou uma palavra quando não conseguiu."""
    try:
        v = float(b.decode("ascii"))
    except ValueError:
        return None
    return round(v) if 0 < v < 120 else None


def temp_cpu():
    """Pergunta ao leitor; se ele estiver fechado, pede ao Windows para abrir e a leitura vem na próxima."""
    global _pedido
    try:
        with open(r"\\.\pipe\ElzinidRGB.TemperaturaCPU", "rb", buffering=0) as c:
            b = c.read(32) or b""
        if (v := _graus(b)) is None:
            log.info("Leitor da temperatura: %s", b[:32])
        return v
    except FileNotFoundError:
        agora = time.monotonic()
        if os.path.exists(LEITOR) and agora - _pedido > 20:
            _pedido = agora
            subprocess.Popen(["schtasks", "/run", "/tn", "ElzinidRGB Temperatura"], creationflags=0x08000000,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:                                     # ocupado respondendo outra pergunta
        return None
    return _afterburner()


def _afterburner():
    m = _k.OpenFileMappingW(4, False, "MAHMSharedMemory")
    if not m:
        return None
    p = _k.MapViewOfFile(m, 4, 0, 0, 0)
    try:
        return _temp_cpu(lambda pos, n: C.string_at(p + pos, n), time.time()) if p else None
    finally:
        if p:
            _k.UnmapViewOfFile(p)
        _k.CloseHandle(m)


# ---------- SSD ----------
def _temp_ssd(b):
    """Resposta de StorageDeviceTemperatureProperty -> graus do primeiro sensor, o geral."""
    if len(b) < 32 or not struct.unpack_from("<H", b, 12)[0]:
        return None
    t = struct.unpack_from("<h", b, 26)[0]
    return t if 0 < t < 120 else None


def temp_ssd(unidade):
    h = _k.CreateFileW("\\\\.\\" + unidade, 0, 3, None, 3, 0, None)
    if h in (None, C.c_void_p(-1).value):
        return None
    try:
        pede, sai, n = struct.pack("<IIQ", 52, 0, 0), C.create_string_buffer(512), W.DWORD()
        certo = _k.DeviceIoControl(h, 0x2D1400, pede, len(pede), sai, len(sai), C.byref(n), None)
        return _temp_ssd(sai.raw[:n.value]) if certo else None
    finally:
        _k.CloseHandle(h)


# ---------- placa de vídeo ----------
class _Nvidia:
    def __init__(self):
        self.n, self.h = C.WinDLL("nvml.dll"), C.c_void_p()
        if self.n.nvmlInit_v2() or self.n.nvmlDeviceGetHandleByIndex_v2(0, C.byref(self.h)):
            raise OSError("a placa de vídeo não respondeu")
        b = C.create_string_buffer(96)
        self.nome = "" if self.n.nvmlDeviceGetName(self.h, b, 96) else b.value.decode("latin-1")

    def _num(self, func, *antes):
        v = C.c_uint()
        return None if getattr(self.n, func)(self.h, *antes, C.byref(v)) else v.value

    def ler(self):
        uso, mem = (C.c_uint * 2)(), (C.c_ulonglong * 3)()
        sem_uso, sem_mem = self.n.nvmlDeviceGetUtilizationRates(self.h, uso), self.n.nvmlDeviceGetMemoryInfo(self.h, mem)
        return {"nome": self.nome.replace("NVIDIA ", "").replace("GeForce ", ""), "temp": self._num("nvmlDeviceGetTemperature", 0),
                "uso": None if sem_uso else uso[0], "mem": None if sem_mem else (mem[2] / 2**30, mem[0] / 2**30),
                "vento": self._num("nvmlDeviceGetFanSpeed")}


def _nome_cpu():
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            n = winreg.QueryValueEx(k, "ProcessorNameString")[0]
    except OSError:
        return ""
    n = n.split(" with ")[0].split("-Core")[0]
    fora = {"AMD", "Intel(R)", "Core(TM)", "CPU", "Processor"}
    p = [x for x in n.split("@")[0].split() if x not in fora]
    return " ".join(p[:-1] if "-Core" in n or len(p) > 3 and p[-1].isdigit() else p)      # tira o "8" de "8-Core"


def duracao(s):
    d, h, m = int(s // 86400), int(s % 86400 // 3600), int(s % 3600 // 60)
    return f"{d} dia{'s' * (d > 1)} e {h} h" if d else f"{h} h {m} min" if h else f"{m} min"


class Monitor:
    """ler() leva alguns milésimos de segundo; chame numa thread, uma de cada vez."""

    def __init__(self):
        self.unidade = os.environ.get("SystemDrive", "C:")
        self.cpu, self._gpu, self._rede = _nome_cpu(), None, None
        self._tempos, self._uso = psutil.cpu_times(), 0
        try:
            self._gpu = _Nvidia()
        except (OSError, AttributeError) as e:
            log.info("Sem placa NVIDIA: %s", e)

    def _uso_cpu(self):
        """psutil.cpu_percent guarda a conta por thread, e aqui cada leitura vem de uma nova."""
        antes, agora = self._tempos, psutil.cpu_times()
        total = sum(agora[:3]) - sum(antes[:3])         # usuário, sistema e parado; o resto já está dentro
        if total > 0.5:
            self._tempos, self._uso = agora, round(100 * (1 - (agora.idle - antes.idle) / total))
        return max(0, min(100, self._uso))

    def _velocidade(self):
        r, agora = psutil.net_io_counters(), time.monotonic()
        antes, self._rede = self._rede, (r.bytes_recv, r.bytes_sent, agora) if r else None
        if not antes or not self._rede or agora - antes[2] > 30:
            return None
        return tuple(max(0, a - b) * 8 / 1e6 / max(0.1, agora - antes[2]) for a, b in zip(self._rede[:2], antes))

    def ler(self):
        m, d = psutil.virtual_memory(), psutil.disk_usage(self.unidade + "\\")
        return {"cpu": {"nome": self.cpu, "temp": temp_cpu(), "uso": self._uso_cpu()},
                "gpu": self._gpu.ler() if self._gpu else None,
                "ssd": {"nome": f"Disco {self.unidade}", "temp": temp_ssd(self.unidade), "uso": round(d.percent), "livre": d.free / 1e9},
                "ram": {"uso": round(m.percent), "usada": m.used / 2**30, "total": m.total / 2**30},
                "rede": self._velocidade(), "ligado": time.time() - psutil.boot_time()}
