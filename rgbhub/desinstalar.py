"""Remove o ElzinidRGB instalado: atalhos, registro e só as pastas que o instalador criou."""
import ctypes
import os
import shutil
import socket
import subprocess
import sys
import time
import winreg

import psutil

from . import autostart
from .config import ROOT

CHAVE = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ElzinidRGB"
MARCA = "instalado.txt"         # só existe em pasta criada pelo instalador
PASTAS = ("app_novo", "app_velho", "OpenRGB", "ffmpeg", "codigo-fonte", "logs")
ARQUIVOS = ("config.json", "config.json.tmp", "LICENCAS.txt", "LEIA-ME.txt", MARCA)


def pedir_para_fechar(porta=47321):
    try:
        with socket.create_connection(("127.0.0.1", porta), timeout=2) as c:
            c.sendall(b"sair")
            time.sleep(0.3)
    except OSError:
        return
    time.sleep(3)


def fechar_openrgb_da(pasta):
    alvo = os.path.normcase(os.path.join(pasta, "OpenRGB", "OpenRGB.exe"))
    for p in psutil.process_iter(["exe"]):
        if os.path.normcase(p.info["exe"] or "") == alvo:
            try:
                p.terminate()
                p.wait(5)
            except psutil.Error:
                pass


def main():
    silencioso = "--silencioso" in sys.argv
    if not getattr(sys, "frozen", False) or not os.path.isfile(os.path.join(ROOT, MARCA)):
        return
    if not silencioso and ctypes.windll.user32.MessageBoxW(
            None, "Remover o ElzinidRGB deste computador?", "ElzinidRGB", 0x24) != 6:
        return
    if "--teste" not in sys.argv:
        pedir_para_fechar()
    fechar_openrgb_da(ROOT)
    if "--teste" not in sys.argv:
        autostart.definir(False)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            desktop = os.path.expandvars(winreg.QueryValueEx(k, "Desktop")[0])     # pode estar no OneDrive
        for pasta in (desktop, os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs")):
            atalho = os.path.join(pasta, autostart.NOME)
            if os.path.isfile(atalho):
                os.remove(atalho)
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, CHAVE)
        except OSError:
            pass
    os.chdir(os.environ.get("TEMP", "C:\\"))
    for n in PASTAS:
        shutil.rmtree(os.path.join(ROOT, n), ignore_errors=True)
    for n in ARQUIVOS:
        try:
            os.remove(os.path.join(ROOT, n))
        except OSError:
            pass
    if not silencioso:
        ctypes.windll.user32.MessageBoxW(None, "O ElzinidRGB foi removido.", "ElzinidRGB", 0x40)
    # A pasta do próprio programa só pode sair depois que ele fechar. O segundo rd não
    # tem /s: só apaga a raiz se ela estiver vazia.
    app = os.path.dirname(os.path.abspath(sys.executable))
    subprocess.Popen(f'cmd.exe /d /c "ping -n 4 127.0.0.1 >nul & rd /s /q "{app}" & rd "{ROOT}""',
                     creationflags=subprocess.CREATE_NO_WINDOW)
