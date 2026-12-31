"""LEDs do controle 8BitDo Ultimate 2 Wireless, direto por HID, sem o programa da 8BitDo.

Funciona pelo receptor 2.4G ou pelo cabo, com o controle ligado. As cores ficam gravadas no
próprio controle, então só escreve quando algo muda e nunca em animação. Só mexe nas partes de
LED do perfil: botões, analógicos e macros ficam como estão. Protocolo (MIT):
https://github.com/MiguelSanzBr/8bitdo-ultimate2-linux/blob/main/docs/PROTOCOL.md
"""
import colorsys
import struct
import threading
import time

import hid

NOME = "8BitDo Ultimate 2"
VID = 0x2DC8
PID, USO = 0x310B, 0xFF7A                       # o controle ligado; dormindo, o receptor vira 6013
TAMANHO, PEDACO = 1592, 45
GRAVAR, LER, SALVAR, RELATORIOS, POR_TEMA, LER_TEMA = 1, 2, 6, 7, 0x40, 0x41
LIGADO = 0x20200911                             # marca de "parte em uso"
_trava = threading.Lock()


def crc16(dados):
    c = 0xFFFF
    for b in dados:
        c ^= b
        for _ in range(8):
            c = (c >> 1) ^ (0xA001 if c & 1 else 0)
    return c


def pacote(cmd, sub=0, dados=b"", total=0, pos=0, tam=None, crc=True):
    dados = dados.ljust(len(dados) if tam is None else tam, b"\0")
    return (b"\x81\x04" + struct.pack("<HHHHII", cmd, sub, len(dados), crc16(dados) if crc else 0, total, pos)
            + dados).ljust(64, b"\0")


def resposta(r, cmd):
    """Os dados da resposta a cmd, ou None se for outra coisa."""
    if len(r) >= 18 and r[:4] == b"\x02\x04\x04\x00" and struct.unpack_from("<H", r, 4)[0] == cmd:
        n = struct.unpack_from("<H", r, 6)[0]
        return n, r[18:18 + n]
    return None


def _caminho():
    return next((d["path"] for d in hid.enumerate(VID, PID) if d["usage_page"] == USO), None)


def conectado():
    return _caminho() is not None


def nome():
    """O modelo, se o controle ou o receptor dele estiver no PC (mesmo dormindo); senão None."""
    return NOME if any(d["product_id"] in (PID, 0x6013) for d in hid.enumerate(VID)) else None


class Controle:
    def __enter__(self):
        _trava.acquire()
        try:
            p = _caminho()
            if p is None:
                raise RuntimeError("o controle está desligado ou dormindo")
            self.h = hid.device()
            self.h.open_path(p)
        except BaseException:
            _trava.release()
            raise
        return self

    def __exit__(self, *a):
        self.h.close()
        _trava.release()

    def _pedir(self, cmd, espera=0.5, tentativas=8, **kw):
        for _ in range(tentativas):
            while self.h.read(64, 1):           # joga fora respostas atrasadas
                pass
            if self.h.write(pacote(cmd, **kw)) < 0:
                raise RuntimeError("o controle desconectou")
            fim = time.time() + espera
            while time.time() < fim:
                r = resposta(bytes(self.h.read(64, 100)), cmd)
                if r:
                    return r
        raise RuntimeError("o controle não respondeu")

    def ler(self, ini=0, fim=TAMANHO):
        b = bytearray()
        while len(b) < fim - ini:
            n, d = self._pedir(LER, total=TAMANHO, pos=ini + len(b), tam=min(PEDACO, fim - ini - len(b)))
            if not n:
                raise RuntimeError("o controle não deixou ler a configuração")
            b += d
        return bytes(b)

    def tema(self):
        n, d = self._pedir(LER_TEMA)
        return d[0] if n else None

    def por_tema(self, t):
        self._pedir(POR_TEMA, sub=t)

    def bateria(self):
        self.h.write(bytes.fromhex("81042101000006").ljust(64, b"\0"))
        for _ in range(4):
            r = bytes(self.h.read(64, 80))
            if r[:6] == bytes.fromhex("020404002101") and r[18] <= 100:
                return r[18]
        return None                             # pelo cabo ele não diz

    def gravar(self, antes, depois):
        """Escreve só os pedaços que mudaram, salva e confere. Devolve False se já estava assim."""
        difs = [i for i in range(0, TAMANHO, 4) if antes[i:i + 4] != depois[i:i + 4]]
        if not difs:
            return False
        trechos = []
        for i in difs:                          # junta vizinhos; cada pacote leva até 44 bytes
            if trechos and i + 4 - trechos[-1][0] <= 44:
                trechos[-1][1] = i + 4
            else:
                trechos.append([i, i + 4])
        self._pedir(RELATORIOS, sub=0, crc=False)
        try:
            for ini, fim in sorted(trechos, key=lambda t: -t[0]):       # o cabeçalho, que ativa o perfil, por último
                while ini < fim:
                    n, _ = self._pedir(GRAVAR, dados=depois[ini:fim], total=TAMANHO, pos=ini)
                    if not n:
                        raise RuntimeError("o controle recusou a mudança")
                    ini += n
            time.sleep(0.1)
            self._pedir(SALVAR, sub=0x123, crc=False, espera=3, tentativas=2)
        finally:
            self._pedir(RELATORIOS, sub=1, crc=False)       # sem isto os botões ficam mudos
        if any(self.ler(a, b) != depois[a:b] for a, b in trechos):
            raise RuntimeError("o controle não confirmou a mudança")
        return True


# ---------- perfil ----------
# O controle aceita e devolve qualquer número de tema, até os que não existem: ler de volta não prova
# que acendeu. Só 2 a 5 são conhecidos; 6 era o que estava nele de fábrica, e não é arco-íris.
TEMAS = {"arco-iris": 4, "fogo": 3, "rastro": 2, "fixo": 4, "duas": 4, "degrade": 4, "desligado": 5}
NOME_PERFIL = "ElzinidRGB"
_BOTOES = (0x2000, 0x1000, 0x10, 0x20, 0x400, 0x800, 0x4000, 0x8000, 0x2, 0x4, 0x8, 0x1, 0x10000, 0x20000,
           0x200, 0x100, 0x80, 0x40, 0, 0, 0, 0)            # cada botão faz o que está escrito nele
_FORA = 0x20190000                              # parte guardada mas não usada: vale o padrão de fábrica


def _nome(s):
    return s.encode("utf-16-be").ljust(32, b"\0")


def _perfil_novo(b, s):
    """Um perfil que só muda as luzes. As outras partes ficam fora de uso, com valores neutros."""
    def por(pos, fmt, *v):
        struct.pack_into("<" + fmt, b, pos, *v)
    por(116 + 12 * s, "Iff", _FORA, 1.0, 1.0)
    por(152 + 8 * s, "I4B", _FORA, 0, 128, 0, 128)
    por(176 + 8 * s, "I4B", _FORA, 0, 255, 0, 255)
    por(200 + 8 * s, "II", _FORA, 0)
    por(224 + 92 * s, "23I", _FORA, *_BOTOES)
    b[500 + 216 * s:716 + 216 * s] = struct.pack("<I", _FORA) + bytes(212)
    por(1148 + 8 * s, "I4B", _FORA, 1, 100, 1, 100)
    por(1172 + 12 * s, "II4B", _FORA, 0, 0, 10, 40, 0)
    b[20 + 32 * s:52 + 32 * s] = _nome(NOME_PERFIL)
    por(4 * s, "I", LIGADO)
    por(18, "H", s)


def _cor(h, brilho):
    return sum(round(int(h[i:i + 2], 16) * brilho / 100) << d for i, d in ((1, 16), (3, 8), (5, 0)))


def aneis(e):
    """As 24 cores "#RRGGBB" dos modos parados: 12 do analógico esquerdo e 12 do direito, a partir do topo."""
    a, b = e["cor"], e.get("cor2", "#FF2020")
    if e["efeito"] == "arco-iris":              # uma volta de cores em cada anel
        return ["#" + "".join("%02X" % round(v * 255) for v in colorsys.hsv_to_rgb(i % 12 / 12, 1, 1)) for i in range(24)]
    if e["efeito"] == "duas":
        return [a] * 12 + [b] * 12
    if e["efeito"] == "degrade":
        def meio(t):
            return "#" + "".join("%02X" % round(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t) for i in (1, 3, 5))
        return [meio(min(i, 12 - i) / 6) for i in range(12)] * 2
    return [a] * 24


def configurar(antes, e):
    """A configuração do controle com a escolha `e` aplicada. Não fala com o aparelho."""
    b = bytearray(antes)
    s = struct.unpack_from("<H", b, 18)[0]
    if s > 2:                                   # nenhum perfil ativo: usa o nosso, ou um lugar vazio
        marcas = struct.unpack_from("<3I", b, 0)
        nosso = [i for i in range(3) if marcas[i] == LIGADO and b[20 + 32 * i:52 + 32 * i] == _nome(NOME_PERFIL)]
        vazios = [i for i in range(3) if marcas[i] in (0, 0xFFFFFFFF)]
        if nosso:
            s = nosso[0]
            struct.pack_into("<H", b, 18, s)
        elif vazios:
            s = vazios[0]
            _perfil_novo(b, s)
        else:
            raise RuntimeError("ative um perfil no controle (botão de perfil) para mudar as cores")
    k, br = e["efeito"], int(e.get("brilho", 100))
    c1, c2 = _cor(e["cor"], br), _cor(e.get("cor2", "#000000"), br)
    if k == "rastro":
        struct.pack_into("<3I", b, 1208 + 12 * s, LIGADO, c1, c2)
    elif k == "fogo":
        struct.pack_into("<3I4B", b, 1244 + 16 * s, LIGADO, c1, c2, max(1, min(15, int(e.get("velocidade", 7)))), 0, 0, 0)
    elif TEMAS[k] == 4:
        struct.pack_into("<25I", b, 1292 + 100 * s, LIGADO, *(_cor(c, br) for c in aneis(e)))
    return bytes(b)


def aplicar(e):
    """Bloqueante: chame numa thread."""
    with Controle() as c:
        tema = TEMAS[e["efeito"]]
        if tema != 5:                           # desligado não tem cor
            antes = c.ler()
            c.gravar(antes, configurar(antes, e))
        if c.tema() != tema:
            c.por_tema(tema)


def situacao():
    """(ligado?, bateria em % ou None)"""
    if not conectado():
        return False, None
    try:
        with Controle() as c:
            return True, c.bateria()
    except (OSError, RuntimeError):
        return False, None
