"""Instalador do ElzinidRGB. Não pede administrador: instala só para o usuário atual.

Opções para teste: --pasta DIR (instala em DIR, sem janela, atalhos nem registro).
"""
import os
import queue
import shutil
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import winreg
import zipfile
from tkinter import ttk

from rgbhub.versao import VERSAO

NOME = "ElzinidRGB"
MARCA = "instalado.txt"
AQUI = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
PACOTE = os.path.join(AQUI, "pacote.zip")
PADRAO = os.path.join(os.environ["LOCALAPPDATA"], "Programs", NOME)
TROCAR = ("app", "OpenRGB", "ffmpeg", "codigo-fonte")       # refeitas ao atualizar
FUNDO, CARTAO, TEXTO, FRACO, DESTAQUE = "#080808", "#141414", "#FFFFFF", "#A8A8A8", "#E10A0A"


def fechar_app_aberto():
    try:
        with socket.create_connection(("127.0.0.1", 47321), timeout=1) as c:
            c.sendall(b"sair")
            time.sleep(0.3)
    except OSError:
        return
    time.sleep(4)


def apagar_pasta(p):
    for tentativa in range(10):
        if not os.path.isdir(p):
            return
        try:
            shutil.rmtree(p)
        except OSError:
            if tentativa == 9:
                raise RuntimeError("feche o ElzinidRGB e o OpenRGB e tente de novo")
            time.sleep(1)


def extrair(destino, progresso):
    destino = os.path.abspath(destino)
    if os.path.isdir(destino) and os.listdir(destino) and not os.path.isfile(os.path.join(destino, MARCA)):
        raise RuntimeError(f"a pasta {destino} já existe e tem outras coisas dentro")
    os.makedirs(destino, exist_ok=True)
    with zipfile.ZipFile(PACOTE) as z:
        livre, total = shutil.disk_usage(destino).free, sum(i.file_size for i in z.infolist())
        if livre < total + 200_000_000:
            raise RuntimeError("falta espaço no disco (precisa de uns 600 MB)")
        with open(os.path.join(destino, MARCA), "w") as f:
            f.write(VERSAO)
        for n in TROCAR:
            apagar_pasta(os.path.join(destino, n))
        feito = 0
        for i in z.infolist():
            alvo = os.path.abspath(os.path.join(destino, i.filename))
            if not alvo.startswith(destino + os.sep):
                raise RuntimeError("pacote inválido")
            if i.is_dir():
                continue
            os.makedirs(os.path.dirname(alvo), exist_ok=True)
            with z.open(i) as de, open(alvo, "wb") as para:
                while bloco := de.read(1 << 20):
                    para.write(bloco)
                    feito += len(bloco)
                    progresso(feito * 100 / total)


def atalho(lnk, exe, args=""):
    env = dict(os.environ, RGB_LNK=lnk, RGB_EXE=exe, RGB_DIR=os.path.dirname(exe), RGB_ARGS=args)
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:RGB_LNK);$s.TargetPath=$env:RGB_EXE;"
              "$s.Arguments=$env:RGB_ARGS;$s.WorkingDirectory=$env:RGB_DIR;$s.Save()")
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], env=env, check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)


def area_de_trabalho():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                        r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
        return os.path.expandvars(winreg.QueryValueEx(k, "Desktop")[0])     # pode estar no OneDrive


def registrar(destino, exe, desktop):
    menu = os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs")
    atalho(os.path.join(menu, NOME + ".lnk"), exe)
    if desktop:
        atalho(os.path.join(area_de_trabalho(), NOME + ".lnk"), exe)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                          rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{NOME}") as k:
        for n, v in (("DisplayName", NOME), ("DisplayVersion", VERSAO), ("DisplayIcon", exe),
                     ("InstallLocation", destino), ("UninstallString", f'"{exe}" --desinstalar')):
            winreg.SetValueEx(k, n, 0, winreg.REG_SZ, v)
        for n in ("NoModify", "NoRepair"):
            winreg.SetValueEx(k, n, 0, winreg.REG_DWORD, 1)


class Janela(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Instalar {NOME}")
        self.configure(bg=FUNDO)
        self.resizable(False, False)
        self.iconbitmap(os.path.join(AQUI, "elzinidrgb.ico"))
        self.q = queue.Queue()
        self.exe = None
        f = tk.Frame(self, bg=FUNDO, padx=28, pady=22)
        f.pack()
        tk.Label(f, text=NOME, bg=FUNDO, fg=TEXTO, font=("Segoe UI", 20, "bold")).pack(anchor="w")
        tk.Label(f, text="Luzes do PC e telinha do water cooler em um lugar só.", bg=FUNDO, fg=FRACO,
                 font=("Segoe UI", 10)).pack(anchor="w", pady=(0, 12))
        tk.Label(f, text="Feche antes outros programas de luz, como SignalRGB, MSI Center,\niCUE ou TURZX. "
                         "Inclui o OpenRGB e o ffmpeg.", bg=CARTAO, fg=TEXTO, justify="left", padx=14, pady=10,
                 font=("Segoe UI", 10)).pack(fill="x")
        self.desk = tk.BooleanVar(value=True)
        self.ck = tk.Checkbutton(f, text="Criar atalho na área de trabalho", variable=self.desk, bg=FUNDO, fg=TEXTO,
                                 selectcolor=CARTAO, activebackground=FUNDO, activeforeground=TEXTO,
                                 font=("Segoe UI", 10))
        self.ck.pack(anchor="w", pady=10)
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("v.Horizontal.TProgressbar", background=DESTAQUE, troughcolor=CARTAO, bordercolor=CARTAO,
                     lightcolor=DESTAQUE, darkcolor=DESTAQUE)
        self.barra = ttk.Progressbar(f, length=430, style="v.Horizontal.TProgressbar")
        self.barra.pack(fill="x")
        self.msg = tk.Label(f, text="Ocupa cerca de 400 MB.", bg=FUNDO, fg=FRACO, font=("Segoe UI", 10),
                            wraplength=430, justify="left")
        self.msg.pack(anchor="w", pady=6)
        self.bt = tk.Button(f, text="Instalar", command=self.instalar, bg=DESTAQUE, fg="#FFFFFF", relief="flat",
                            activebackground="#B00808", activeforeground="#FFFFFF", font=("Segoe UI", 12, "bold"), pady=6)
        self.bt.pack(fill="x")
        self.after(100, self.olhar)

    def olhar(self):
        try:
            while True:
                self.q.get_nowait()()
        except queue.Empty:
            pass
        self.after(100, self.olhar)

    def instalar(self):
        self.bt.config(state="disabled", text="Instalando...")
        self.ck.config(state="disabled")
        self.msg.config(text="Copiando os arquivos...", fg=FRACO)
        desk = self.desk.get()

        def trabalho():
            try:
                fechar_app_aberto()
                extrair(PADRAO, lambda p: self.q.put(lambda: self.barra.config(value=p)))
                exe = os.path.join(PADRAO, "app", NOME + ".exe")
                registrar(PADRAO, exe, desk)
                self.q.put(lambda: self.pronto(exe))
            except Exception as e:
                erro = str(e)
                self.q.put(lambda: self.falhou(erro))
        threading.Thread(target=trabalho, daemon=True).start()

    def pronto(self, exe):
        self.msg.config(text="Pronto! Ao abrir, ele acende as luzes com a cor padrão. "
                             "Fechar a janela deixa o app perto do relógio.", fg=TEXTO)
        self.bt.config(state="normal", text="Abrir o ElzinidRGB", command=lambda: self.abrir(exe))

    def abrir(self, exe):
        # pelo Explorer, para não herdar a pasta temporária do instalador
        subprocess.Popen(["explorer.exe", exe])
        self.destroy()

    def falhou(self, erro):
        self.msg.config(text=f"Não deu certo: {erro}", fg="#FF8A8A")
        self.bt.config(state="normal", text="Tentar de novo")


if __name__ == "__main__":
    if "--pasta" in sys.argv:
        extrair(sys.argv[sys.argv.index("--pasta") + 1], lambda p: None)
    else:
        Janela().mainloop()
