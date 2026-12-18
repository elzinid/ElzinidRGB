"""Atalho na pasta Inicializar do Windows (só criado se o usuário marcar a opção)."""
import os
import subprocess
import sys

PASTA = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")
NOME = "ElzinidRGB.lnk"


def ativo(pasta=PASTA):
    return os.path.isfile(os.path.join(pasta, NOME))


def definir(ligar, pasta=PASTA, exe=None):
    destino = os.path.join(pasta, NOME)
    if not ligar:
        if os.path.isfile(destino):
            os.remove(destino)
        return
    exe = exe or sys.executable
    env = dict(os.environ, RGB_LNK=destino, RGB_EXE=exe, RGB_DIR=os.path.dirname(exe))
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:RGB_LNK);"
              "$s.TargetPath=$env:RGB_EXE;$s.Arguments='--bandeja';$s.WorkingDirectory=$env:RGB_DIR;$s.Save()")
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], env=env, check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)
    if not os.path.isfile(destino):
        raise RuntimeError("o atalho não foi criado")
