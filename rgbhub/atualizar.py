"""Atualização pelo próprio app, a partir das versões publicadas no GitHub.

1. procurar(): lê atualizacao.json e só aceita se a assinatura bater com a chave pública daqui.
2. baixar(): baixa o pacote, confere o SHA-256 e extrai em app_novo.
3. O programa de app_novo (--trocar) espera este fechar, troca a pasta app e o abre de novo.

Só vale para quem usou o instalador. Configurações ficam fora da pasta app e não são tocadas.
"""
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import winreg
import zipfile

from .config import ROOT
from .versao import CHAVE_N, SITE, VERSAO

log = logging.getLogger("rgbhub.atualizar")

BASE = SITE
NOVO, VELHO, APP = (os.path.join(ROOT, n) for n in ("app_novo", "app_velho", "app"))
EXE = "ElzinidRGB.exe"
LIMITE = 400 * 1024 * 1024
_SHA256 = bytes.fromhex("3031300d060960864801650304020105000420")


def disponivel():
    return bool(BASE and getattr(sys, "frozen", False) and os.path.isfile(os.path.join(ROOT, "instalado.txt")))


def _numeros(v):
    return tuple(int(x) for x in v.split("."))


def assinatura_ok(dados, assinatura, n=CHAVE_N):
    """RSA PKCS#1 v1.5 com SHA-256 e expoente 65537."""
    tam = (n.bit_length() + 7) // 8
    if not n or len(assinatura) != tam:
        return False
    info = _SHA256 + hashlib.sha256(dados).digest()
    esperado = b"\x00\x01" + b"\xff" * (tam - len(info) - 3) + b"\x00" + info
    return pow(int.from_bytes(assinatura, "big"), 65537, n).to_bytes(tam, "big") == esperado


def _ler(nome, maximo):
    req = urllib.request.Request(BASE + nome, headers={"User-Agent": "ElzinidRGB"})
    with urllib.request.urlopen(req, timeout=20) as r:
        dados = r.read(maximo + 1)
    if len(dados) > maximo:
        raise RuntimeError("arquivo maior que o esperado")
    return dados


def procurar():
    """-> {"versao", "sha256", "tamanho", "notas"} se houver versão nova; senão None."""
    dados = _ler("atualizacao.json", 100_000)
    if not assinatura_ok(dados, _ler("atualizacao.sig", 10_000)):
        raise RuntimeError("a assinatura da atualização não confere")
    info = json.loads(dados)
    return info if _numeros(info["versao"]) > _numeros(VERSAO) else None


def baixar(info, progresso=lambda pct: None):
    if not 0 < info["tamanho"] < LIMITE:
        raise RuntimeError("tamanho inválido")
    pacote = os.path.join(ROOT, "atualizacao.zip")
    try:
        h, feito = hashlib.sha256(), 0
        req = urllib.request.Request(BASE + "atualizacao.zip", headers={"User-Agent": "ElzinidRGB"})
        with urllib.request.urlopen(req, timeout=30) as r, open(pacote, "wb") as f:
            while bloco := r.read(1 << 18):
                feito += len(bloco)
                if feito > info["tamanho"]:
                    break
                h.update(bloco)
                f.write(bloco)
                progresso(int(feito * 100 / info["tamanho"]))
        if feito != info["tamanho"] or h.hexdigest() != info["sha256"]:
            raise RuntimeError("o arquivo baixado não confere")
        shutil.rmtree(NOVO, ignore_errors=True)
        with zipfile.ZipFile(pacote) as z:
            for i in z.infolist():
                if not os.path.abspath(os.path.join(NOVO, i.filename)).startswith(NOVO + os.sep):
                    raise RuntimeError("pacote inválido")
            z.extractall(NOVO)
        if not os.path.isfile(os.path.join(NOVO, "app", EXE)):
            raise RuntimeError("pacote incompleto")
    finally:
        if os.path.isfile(pacote):
            os.remove(pacote)


def iniciar_troca():
    """Chame logo antes de sair do app."""
    subprocess.Popen([os.path.join(NOVO, "app", EXE), "--trocar"], cwd=ROOT,
                     creationflags=subprocess.DETACHED_PROCESS)


def trocar():
    """Roda a partir de app_novo, depois que o app antigo fechar."""
    raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(sys.executable))))
    novo, velho, app = (os.path.join(raiz, n) for n in ("app_novo", "app_velho", "app"))
    if not os.path.isfile(os.path.join(raiz, "instalado.txt")) or os.path.basename(
            os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))) != "app_novo":
        return
    shutil.rmtree(velho, ignore_errors=True)
    trocou = False
    for _ in range(60):                 # o rename só funciona depois que o app antigo fechar
        try:
            os.rename(app, velho)
            trocou = True
            break
        except OSError:
            time.sleep(0.5)
    if trocou:
        try:
            shutil.copytree(os.path.join(novo, "app"), app)
        except OSError:                 # disco cheio, antivírus...: volta para a versão antiga
            shutil.rmtree(app, ignore_errors=True)
            os.rename(velho, app)
        else:
            for n in os.listdir(novo):
                de, para = os.path.join(novo, n), os.path.join(raiz, n)
                try:
                    if n == "codigo-fonte":
                        shutil.rmtree(para, ignore_errors=True)
                        shutil.copytree(de, para)
                    elif os.path.isfile(de):
                        shutil.copy2(de, para)
                except OSError:
                    pass
    subprocess.Popen([os.path.join(app, EXE)], cwd=app, creationflags=subprocess.DETACHED_PROCESS)


def limpar():
    """Na primeira abertura depois da troca."""
    if not disponivel():
        return
    for p in (NOVO, VELHO):
        for _ in range(10):
            if not os.path.isdir(p):
                break
            shutil.rmtree(p, ignore_errors=True)
            time.sleep(0.5)
    with open(os.path.join(ROOT, "instalado.txt"), "w") as f:
        f.write(VERSAO)
    try:        # versão mostrada em Aplicativos do Windows
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ElzinidRGB",
                            0, winreg.KEY_READ | winreg.KEY_WRITE) as k:
            if os.path.normcase(winreg.QueryValueEx(k, "InstallLocation")[0]) == os.path.normcase(ROOT):
                winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, VERSAO)
    except OSError:
        pass
