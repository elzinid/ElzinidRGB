"""Monta o ElzinidRGB-Instalador.exe. Rode gerar_exe.ps1 antes.

Uso: python instalador/montar.py   (a partir da raiz do projeto)
Só entra o que está listado aqui: configurações e registros pessoais ficam de fora.
"""
import glob
import hashlib
import json
import os
import subprocess
import sys
import zipfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = os.path.join(RAIZ, "build", "instalador")
OPENRGB = r"C:\Program Files\OpenRGB"
SYS32 = r"C:\Windows\System32"
MSVC = ("msvcp140", "msvcp140_1", "msvcp140_2", "msvcp140_codecvt_ids", "vcruntime140", "vcruntime140_1")
GPL2 = r"C:\Program Files\Git\ucrt64\share\licenses\xz\COPYING.GPLv2"
sys.path.insert(0, RAIZ)
from rgbhub.atualizar import assinatura_ok  # noqa: E402
from rgbhub.versao import VERSAO  # noqa: E402

TURING = os.path.join(RAIZ, "vendor", "turing-smart-screen-python")


def arvore(origem, destino):
    for d, pastas, nomes in os.walk(origem):
        pastas[:] = [p for p in pastas if p != "__pycache__"]
        for n in nomes:
            if not n.endswith((".pyc", ".log")):
                c = os.path.join(d, n)
                yield c, os.path.join(destino, os.path.relpath(c, origem))


def lista():
    r = lambda *p: os.path.join(RAIZ, *p)
    yield from ((c, d) for c, d in _tudo(r("ElzinidRGB"), "app"))
    for p in ("*.exe", "*.dll", "*.bin"):
        for c in glob.glob(os.path.join(OPENRGB, p)):
            yield c, "OpenRGB/" + os.path.basename(c)
    for p in ("imageformats", "platforms", "styles"):
        yield from arvore(os.path.join(OPENRGB, p), "OpenRGB/" + p)
    for n in MSVC:
        yield os.path.join(SYS32, n + ".dll"), f"OpenRGB/{n}.dll"
    ff = glob.glob(os.path.join(os.environ["LOCALAPPDATA"], "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*",
                                "ffmpeg*"))[0]
    yield os.path.join(ff, "bin", "ffmpeg.exe"), "ffmpeg/ffmpeg.exe"
    yield os.path.join(ff, "LICENSE"), "ffmpeg/LICENSE"
    yield os.path.join(ff, "README.txt"), "ffmpeg/README.txt"
    for n in ("LEIA-ME.txt", "LICENCAS.txt"):
        yield r("instalador", n), n
    yield from arvore(r("rgbhub"), "codigo-fonte/rgbhub")
    for n in ("instalar.pyw", "montar.py", "requirements.txt", "LEIA-ME.txt", "LICENCAS.txt"):
        yield r("instalador", n), "codigo-fonte/instalador/" + n
    yield from arvore(r("sensor"), "codigo-fonte/sensor")
    yield from arvore(r("meupc"), "codigo-fonte/meupc")
    for n in ("elzinidrgb.pyw", "elzinidrgb.ico", "gerar_exe.ps1"):
        yield r(n), "codigo-fonte/" + n
    yield from arvore(os.path.join(TURING, "library"), "codigo-fonte/vendor/turing-smart-screen-python/library")
    for n in ("LICENSE", "README.md", "AUTHORS", "COPYRIGHT"):
        yield os.path.join(TURING, n), "codigo-fonte/vendor/turing-smart-screen-python/" + n
    yield os.path.join(TURING, "LICENSE"), "codigo-fonte/LICENSE"
    yield GPL2, "codigo-fonte/LICENSE-GPL2"


def _tudo(origem, destino):
    for d, _, nomes in os.walk(origem):
        for n in nomes:
            c = os.path.join(d, n)
            yield c, os.path.join(destino, os.path.relpath(c, origem))


def main():
    os.makedirs(B, exist_ok=True)
    zipf = os.path.join(B, "pacote.zip")
    vistos = set()
    with zipfile.ZipFile(zipf, "w", zipfile.ZIP_LZMA) as z:
        for c, d in lista():
            d = d.replace("\\", "/")
            if d not in vistos:
                vistos.add(d)
                z.write(c, d)
    print("pacote: %d arquivos, %d MB" % (len(vistos), os.path.getsize(zipf) >> 20), flush=True)
    ico = os.path.join(RAIZ, "elzinidrgb.ico")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onefile",
                    "--name", "ElzinidRGB-Instalador", "--paths", RAIZ, "--icon", ico, "--add-data", zipf + ";.",
                    "--add-data", ico + ";.", "--workpath", B, "--specpath", B, "--distpath", RAIZ,
                    "--log-level", "ERROR", os.path.join(RAIZ, "instalador", "instalar.pyw")], check=True)
    exe = os.path.join(RAIZ, "ElzinidRGB-Instalador.exe")
    print("pronto: %s, %d MB" % (exe, os.path.getsize(exe) >> 20))
    atualizacao()


def atualizacao():
    """Pacote menor (sem OpenRGB e ffmpeg), assinado, para o botão Atualizar."""
    pasta = os.path.join(RAIZ, "publicar")
    os.makedirs(pasta, exist_ok=True)
    z_, j, s = (os.path.join(pasta, "atualizacao." + e) for e in ("zip", "json", "sig"))
    with zipfile.ZipFile(z_, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for c, d in lista():
            d = d.replace("\\", "/")
            if not d.startswith(("OpenRGB/", "ffmpeg/")):
                z.write(c, d)
    with open(z_, "rb") as f:
        dados = f.read()
    with open(j, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"versao": VERSAO, "sha256": hashlib.sha256(dados).hexdigest(), "tamanho": len(dados)}, f)
    subprocess.run(["openssl", "dgst", "-sha256", "-sign", os.path.join(RAIZ, "chave_privada", "elzinidrgb.pem"),
                    "-out", s, j], check=True)
    with open(j, "rb") as f, open(s, "rb") as g:
        assert assinatura_ok(f.read(), g.read()), "a assinatura não confere com a chave pública do app"
    print("atualização %s: %d MB" % (VERSAO, len(dados) >> 20))


if __name__ == "__main__":
    main()
