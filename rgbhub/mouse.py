"""DPI dos mouses Logitech pelo protocolo HID++ 2.0, sem passar pelo G HUB.

Testado no G Pro X Superlight 2 pelo receptor. O DPI atual é lido pelo recurso 0x2202; a escolha é
gravada no perfil interno do mouse (0x8100), então continua valendo com o app fechado. Só os bytes
de DPI mudam: botões e o resto do perfil ficam como estão. Formato conferido com o Solaar: https://github.com/pwr-Solaar/Solaar
"""
import struct
import threading
import time

import hid

VID = 0x046D
NOME_APARELHO, DPI, PERFIS = 0x0005, 0x2202, 0x8100
PELO_MOUSE, FORMATO = 1, 7                      # modo do perfil interno; formato de memória que conhecemos
QUEM = 0x0B                                     # marca as nossas perguntas; o G HUB usa outra
APELIDOS = {"PRO X 2": "Logitech G Pro X Superlight 2"}
_trava = threading.Lock()


def limites(b):
    """(menor, maior) DPI a partir da lista de faixas: valores e, entre eles, passos marcados com 0xE000."""
    v = []
    for (n,) in struct.iter_unpack(">H", b[:len(b) // 2 * 2]):
        if n == 0:
            break
        if n < 0xE000:
            v.append(n)
    return min(v), max(v)


def crc16(dados):
    c = 0xFFFF
    for b in dados:
        c ^= b << 8
        for _ in range(8):
            c = (c << 1 ^ 0x1021 if c & 0x8000 else c << 1) & 0xFFFF
    return c


def perfil_ativo(lista):
    """Setor do primeiro perfil ligado, no índice de perfis (4 bytes cada: setor, ligado?, 0)."""
    for i in range(0, 60, 4):
        setor = int.from_bytes(lista[i:i + 2], "big")
        if setor == 0xFFFF:
            break
        if lista[i + 2] == 1:
            return setor
    raise RuntimeError("o mouse não tem perfil interno ligado")


def com_dpi(perfil, v):
    """O perfil com `v` na posição de DPI em uso. São 5, a partir do byte 4: X, Y e altura de leitura."""
    if perfil[2] > 4 or not 100 <= v <= 44000:
        raise RuntimeError("DPI ou perfil fora do esperado")
    b = bytearray(perfil)
    struct.pack_into("<HH", b, 4 + 5 * perfil[2], v, v)
    b[-2:] = crc16(b[:-2]).to_bytes(2, "big")
    return bytes(b)


class Mouse:
    """Uma conversa com o mouse. `with Mouse() as m:`; erro se não houver nenhum acordado."""

    def __enter__(self):
        _trava.acquire()
        try:
            for d in hid.enumerate(VID):
                if d["usage_page"] != 0xFF00 or d["usage"] != 2:
                    continue
                self.h = hid.device()
                try:
                    self.h.open_path(d["path"])
                except OSError:
                    continue
                for self.n in (1, 0xFF):        # pelo receptor; pelo cabo
                    try:
                        self.dpi_em = self._recurso(DPI)
                        return self
                    except RuntimeError:
                        pass
                self.h.close()
            raise RuntimeError("o mouse não respondeu")
        except BaseException:
            _trava.release()
            raise

    def __exit__(self, *a):
        self.h.close()
        _trava.release()

    def _pedir(self, recurso, func, *dados, espera=0.4):
        f = func << 4 | QUEM
        if self.h.write(bytes([0x11, self.n, recurso, f, *dados]).ljust(20, b"\0")) < 0:
            raise RuntimeError("o mouse não aceitou a pergunta")
        fim = time.time() + espera
        while time.time() < fim:
            r = bytes(self.h.read(64, 100))
            if len(r) >= 7 and r[1] == self.n:
                if r[2:4] == bytes([recurso, f]):
                    return r[4:20]
                if r[2:5] == bytes([0xFF, recurso, f]):
                    raise RuntimeError(f"o mouse recusou (erro {r[5]})")
        raise RuntimeError("o mouse não respondeu")

    def _recurso(self, codigo):
        i = self._pedir(0, 0, codigo >> 8, codigo & 0xFF)[0]
        if not i:
            raise RuntimeError("este mouse não deixa mudar o DPI por aqui")
        return i

    def nome(self):
        i = self._recurso(NOME_APARELHO)
        n, s = self._pedir(i, 0)[0], b""
        while len(s) < n:
            s += self._pedir(i, 1, len(s))
        s = s[:n].decode("ascii", "replace").strip()
        return APELIDOS.get(s, "Logitech " + s)

    def faixa(self):
        b = b""
        for pagina in range(12):
            b += self._pedir(self.dpi_em, 2, 0, 0, pagina)[3:]
            if b"\0\0" in [b[i:i + 2] for i in range(0, len(b) - 1, 2)]:
                break
        return limites(b)

    def _atual(self):
        r = self._pedir(self.dpi_em, 5, 0)
        x, _, y, _, lod = struct.unpack_from(">4HB", r, 1)
        return x, y, lod

    def dpi(self):
        return self._atual()[0]

    # ---------- memória do mouse ----------
    def _ler_setor(self, p, setor, tam):
        b = b""
        while len(b) < tam:
            pos = min(len(b), tam - 16)
            b = b[:pos] + self._pedir(p, 5, *struct.pack(">HH", setor, pos))
        if crc16(b[:-2]) != int.from_bytes(b[-2:], "big"):
            raise RuntimeError("a memória do mouse veio com erro na leitura")
        return b

    def _gravar_setor(self, p, setor, b):
        self._pedir(p, 6, *struct.pack(">HHH", setor, 0, len(b)), espera=2)
        for i in range(0, len(b), 16):
            self._pedir(p, 7, *b[i:i + 16].ljust(16, b"\xff"), espera=2)
        self._pedir(p, 8, espera=2)

    def por_dpi(self, v):
        """Grava o DPI no perfil interno e deixa o mouse nele: vale sem nenhum programa aberto."""
        p = self._recurso(PERFIS)
        desc = self._pedir(p, 0)
        if desc[1] != FORMATO:
            raise RuntimeError("ainda não sei gravar o DPI neste modelo")
        tam = int.from_bytes(desc[7:9], "big")
        setor = perfil_ativo(self._ler_setor(p, 0, tam))
        antes = self._ler_setor(p, setor, tam)
        depois = com_dpi(antes, v)
        if depois != antes:                     # a memória gasta: só grava se mudou
            self._gravar_setor(p, setor, depois)
            if self._ler_setor(p, setor, tam) != depois:
                self._gravar_setor(p, setor, antes)
                raise RuntimeError("o mouse não confirmou a gravação")
        self._pedir(p, 1, PELO_MOUSE)
        self._pedir(p, 3, *struct.pack(">H", setor))    # recarrega o perfil
        time.sleep(0.3)
        agora = self.dpi()
        if agora != v:
            raise RuntimeError(f"o mouse ficou em {agora} DPI")


def plugado():
    return any(d["usage_page"] == 0xFF00 and d["usage"] == 2 for d in hid.enumerate(VID))
