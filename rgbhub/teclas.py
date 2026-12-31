"""Configuração do Akko TAC75 HE: curso das teclas magnéticas, função de cada uma, macros, cores e opções.

Tudo fica gravado no próprio teclado. As configurações são colunas (uma por assunto) de 128 posições:
0xE5 lê, 0x65 grava; a função das teclas fica em mapas (0x8A/0x0A, e 0x90/0x10 com o Fn). O teclado não
confere nada do que recebe, então os limites são conferidos aqui, e cada gravação é lida de volta.
0x1C/0x1E (calibração) só por Calibracao. Nunca enviar 0x7F nem 0xAC: apagam o firmware e a memória.
Formato: https://github.com/kayzidev/open-akko e https://github.com/echtzeit-solutions/monsgeek-akko-linux (GPL-3.0)
"""
import threading
import time

import hid

from . import acoes_teclado as acoes, efeitos_teclado, keyboard
from .teclados import VID

MODELO = 2782                                   # só o TAC75 HE: a posição de cada tecla muda entre modelos
LER, GRAVAR, GET_TAXA, SET_TAXA, AO_VIVO = 0xE5, 0x65, 0x83, 0x03, 0x1B
GET_PERFIL, SET_PERFIL, GET_OPCOES, SET_OPCOES = 0x84, 0x04, 0x89, 0x09
LER_MAPA, GRAVAR_MAPA, LER_FN, GRAVAR_FN, LER_MACRO, GRAVAR_MACRO, GRAVAR_FOTO = 0x8A, 0x0A, 0x90, 0x10, 0x8B, 0x0B, 0x0C
RESTAURAR, SOLTAS, FUNDO = 0x01, 0x1C, 0x1E
ACIONA, SOLTA, RT_APERTA, RT_SOLTA, PONTO1, TEMPO, ZONA, MODO, ETAPAS, PAR, TOPO, SWITCH = 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 251, 252
LARGAS = (ACIONA, SOLTA, RT_APERTA, RT_SOLTA, PONTO1, ZONA)     # 2 bytes por tecla; ETAPAS, 4; as outras, 1
EM_BLOCO = (MODO, ACIONA, SOLTA, RT_APERTA, RT_SOLTA, ZONA)     # as que ele aceita gravar todas de uma vez
COLUNAS = (MODO, *LARGAS, TEMPO, PAR, TOPO, ETAPAS, SWITCH)
MAPAS = ("mapa0", "mapa1", "mapa2", "mapa3")    # função da tecla; do 1 ao 3, as ações extras dela
FN = "fn"
RT, SEM_PAR = 0x80, 255
NORMAL, VARIAS, DOIS_USOS, TRAVA, REPETE, SNAP = 0, 2, 3, 4, 5, 7
EXTRAS = {VARIAS: 3, DOIS_USOS: 1}              # quantos mapas extras cada tipo usa
SWITCHES = {0: "Starlight", 24: "Star Attraction", 31: "Lightning", 2: "Jade Pro", 3: "Jade Gaming", 4: "Heavenly King", 5: "Magneto"}
POSICOES = 128
LIMITES = {ACIONA: (0.1, 3.3), SOLTA: (0.1, 3.3), RT_APERTA: (0.005, 2.0), RT_SOLTA: (0.005, 2.0), ZONA: (0.0, 1.5), TOPO: (0.0, 1.0)}
TAXAS = (8000, 4000, 2000, 1000, 500, 250, 125)         # Hz, na ordem do código do teclado

# posição, nome, largura (em teclas); None = vão
LINHAS = (
    ((0, "Esc", 1), (None, "", .25), (6, "F1", 1), (12, "F2", 1), (18, "F3", 1), (24, "F4", 1), (None, "", .25),
     (30, "F5", 1), (36, "F6", 1), (42, "F7", 1), (48, "F8", 1), (None, "", .25), (54, "F9", 1), (60, "F10", 1),
     (66, "F11", 1), (72, "F12", 1), (None, "", .25), (78, "Del", 1), (84, "Ins", 1)),
    ((1, "`", 1), *((7 + 6 * i, n, 1) for i, n in enumerate("1234567890-=")), (79, "Back", 2), (85, "Home", 1)),
    ((2, "Tab", 1.5), *((8 + 6 * i, n, 1) for i, n in enumerate("QWERTYUIOP[]")), (80, "\\", 1.5), (86, "PgUp", 1)),
    ((3, "Caps", 1.75), *((9 + 6 * i, n, 1) for i, n in enumerate("ASDFGHJKL;'")), (81, "Enter", 2.25), (87, "PgDn", 1)),
    ((4, "Shift", 2.25), *((16 + 6 * i, n, 1) for i, n in enumerate("ZXCVBNM,./")), (76, "Shift", 1.75), (82, "↑", 1), (88, "End", 1)),
    ((5, "Ctrl", 1.25), (17, "Win", 1.25), (23, "Alt", 1.25), (41, "Espaço", 6.25), (59, "Alt", 1), (65, "Fn", 1),
     (71, "Ctrl", 1), (77, "←", 1), (83, "↓", 1), (89, "→", 1)),
)
NOMES = {p: n for l in LINHAS for p, n, _ in l if p is not None}
WASD = (14, 9, 15, 21)
FABRICA = dict(zip((*range(11), *range(12, 29), *range(30, 35), *range(36, 47), *range(48, 53), *range(54, 90)), (
    41, 53, 43, 57, 225, 224, 58, 30, 20, 4, 100, 59, 31, 26, 22, 29, 227, 60, 32, 8, 7, 27, 226, 61, 33, 21, 9, 6,
    62, 34, 23, 10, 25, 63, 35, 28, 11, 5, 44, 64, 36, 24, 13, 17, 65, 37, 12, 14, 16, 66, 38, 18, 15, 54, 230,
    67, 39, 19, 51, 55, 0, 68, 45, 47, 52, 56, 228, 69, 46, 48, 50, 229, 80, 76, 42, 49, 40, 82, 81, 73, 74, 75, 78, 77, 79)))
ORIGINAL = {p: acoes.acao(0, 0, FABRICA[p], 0) if p != 65 else acoes.FN for p in NOMES}


def pacote(comando, *dados, corpo=b""):
    """65 bytes: [report 0][comando + 6 dados][checksum][56 bytes]."""
    b = bytearray(65)
    b[1:2 + len(dados)] = bytes([comando, *dados])
    b[8] = 255 - (sum(b[1:8]) & 0xFF)
    b[9:9 + len(corpo)] = corpo
    assert len(b) == 65
    return bytes(b)


def unidade(versao):
    """Milímetros de cada passo, conforme a versão do firmware (0x0502 = 5.02)."""
    if not versao:
        raise RuntimeError("o teclado não informou a versão do firmware")
    return 0.005 if versao >= 0x0500 else 0.01 if versao >= 0x0300 else 0.1


def tamanho(c):
    return 4 if c in (ETAPAS, FN, *MAPAS) else 2 if c in LARGAS else 1


def conferir(e, u):
    """Erro se houver algum valor que o teclado não deva receber."""
    for c in (*COLUNAS, *MAPAS, FN):
        if len(e[c]) != POSICOES:
            raise RuntimeError("configuração incompleta")
    for p in NOMES:
        def erro(o_que):
            raise RuntimeError(f"{o_que} na tecla {NOMES[p]}")
        for c, (menor, maior) in LIMITES.items():
            v = e[c][p] * u
            if not (menor - 1e-6 <= v <= maior + 1e-6) and not (c in (RT_APERTA, RT_SOLTA) and v == 0):
                erro("valor fora do limite")
        tipo = e[MODO][p] & 0x7F
        if tipo not in (NORMAL, VARIAS, DOIS_USOS, TRAVA, REPETE, SNAP):
            erro("tipo desconhecido")
        if tipo == SNAP:
            o = e[PAR][p]
            if o == p or o not in NOMES or e[MODO][o] & 0x7F != SNAP or e[PAR][o] != p:
                raise RuntimeError("snap tap sem par")
        if tipo == VARIAS and not 0.1 <= e[PONTO1][p] * u < e[ACIONA][p] * u:
            erro("a metade precisa vir antes do fundo")
        if tipo == DOIS_USOS and not 5 <= e[TEMPO][p] <= 100:
            erro("tempo fora do limite")
        if e[SWITCH][p] not in SWITCHES:
            erro("switch desconhecido")


def pacotes(antes, depois, perfil=0, camada_fn=(0, 0)):
    """[(pacote, pausa)] que levam de um estado ao outro. Só o último de cada parte manda gravar: gasta menos a memória."""
    mudou = {c: [p for p in NOMES if antes[c][p] != depois[c][p]] for c in (*COLUNAS, *MAPAS, FN)}
    if not all(acoes.aceita(depois[c][p]) for c in (*MAPAS, FN) for p in mudou[c]):
        raise RuntimeError("função que o teclado não conhece")
    saida = []
    mapa = [(p, i, depois[c][p]) for i, c in enumerate(MAPAS) for p in mudou[c]]
    for n, (p, i, v) in enumerate(mapa, 1):
        fim = n == len(mapa)
        saida.append((pacote(GRAVAR_MAPA, perfil, p, 0, 0, int(fim), i, corpo=v.to_bytes(4, "little")), 1 if fim else 0.02))
    for p in mudou[FN]:
        saida.append((pacote(GRAVAR_FN, *camada_fn, p, corpo=depois[FN][p].to_bytes(4, "little")), 0.15))
    passos, poucas = [], sum(len(mudou[c]) for c in COLUNAS if c != SWITCH) <= 30
    for c in COLUNAS[:-1]:
        n = tamanho(c)
        if poucas or c not in EM_BLOCO:         # em bloco, o teclado apaga os pares em vez de gravar
            passos += [((c, 0, p), depois[c][p].to_bytes(n, "little"), 0.02) for p in mudou[c]]
        elif mudou[c]:
            b = b"".join(v.to_bytes(n, "little") for v in depois[c])
            passos += [((c, 1, i // 56), b[i:i + 56], 0.1) for i in range(0, len(b), 56)]
    saida += [(pacote(GRAVAR, *d, int(i == len(passos) - 1), corpo=b), s) for i, (d, b, s) in enumerate(passos)]
    if mudou[SWITCH]:                           # memória à parte, igual nos 3 perfis: gravar uma tecla só apaga as outras
        if passos:
            saida.append((saida.pop()[0], 1))
        b = bytes(v if v in SWITCHES else 0 for v in depois[SWITCH])
        saida += [(pacote(GRAVAR, SWITCH, 1, i, int(i == 2), corpo=b[56 * i:56 * i + 56]), 0.1) for i in range(3)]
    return saida


def iguais(a, b):
    """Só as teclas contam: as posições sem tecla mudam sozinhas."""
    return a.keys() == b.keys() and all(a[c][p] == b[c][p] for c in a for p in NOMES)


class Teclas:
    """Uma conversa com o teclado: `with Teclas() as t:`. As luzes esperam enquanto ela dura."""

    def __enter__(self):
        keyboard.trava.acquire()
        try:
            caminho, _, modelo = keyboard._achar()
            if modelo != MODELO:
                raise RuntimeError("teclado não encontrado pelo cabo USB")
            self.h = hid.device()
            self.h.open_path(caminho)
            try:
                self.u = unidade(int.from_bytes(self._pedir(keyboard.GET_ID)[7:9], "little"))
            except BaseException:
                self.h.close()
                raise
            return self
        except BaseException:
            keyboard.trava.release()
            raise

    def __exit__(self, *a):
        self.h.close()
        keyboard.trava.release()

    def _enviar(self, b):
        if self.h.send_feature_report(b) < 0:
            raise RuntimeError("o teclado recusou o comando")

    def _receber(self):
        r = bytes(self.h.get_feature_report(0, 65))
        if len(r) != 65:
            raise RuntimeError("o teclado não respondeu")
        return r[1:]

    def _pedir(self, comando):
        self._enviar(pacote(comando))
        for i in range(5):
            time.sleep(0.012 * (i + 1))
            r = self._receber()
            if r[0] == comando:
                return r
        raise RuntimeError("o teclado não respondeu")

    def _paginas(self, n, *pedido):
        """`pedido` tem None no lugar do número da página."""
        b = b""
        for i in range(n):
            self._enviar(pacote(*(i if x is None else x for x in pedido)))
            time.sleep(0.002)                   # ele acerta até sem espera; quem confere é a segunda leitura
            b += self._receber()
        return b

    def _coluna(self, c):
        if c in MAPAS:
            b = self._paginas(8, LER_MAPA, self.perfil, 255, None, MAPAS.index(c))
        elif c == FN:
            b = self._paginas(8, LER_FN, *self.camada_fn, 255, None)
        elif c == ETAPAS:                       # vem agrupado por ação, não por tecla
            b = self._paginas(8, LER, 10, 1, None)
            b = b"".join(b[p::POSICOES] for p in range(POSICOES))
        else:
            b = self._paginas(2 * tamanho(c), LER, c, 1, None)
        n = tamanho(c)
        v = [int.from_bytes(b[n * p:n * p + n], "little") for p in range(POSICOES)]
        return [0 if c == SWITCH and x == 255 else x for x in v]        # 255 = memória nunca gravada

    def _situar(self):
        """Tudo é lido e gravado no perfil em uso, e no Fn escolhido nas opções."""
        self.perfil, o = self._pedir(GET_PERFIL)[1], self._pedir(GET_OPCOES)
        self.camada_fn = (o[1] if o[1] < 2 else 0, o[2] if o[2] < 2 else 0)

    def _tudo(self):
        return {c: self._coluna(c) for c in (*COLUNAS, *MAPAS, FN)}

    def ler(self, lido=None):
        """{coluna: 128 valores}. As páginas vêm sem identificação, por isso lê até duas leituras baterem (`lido` conta)."""
        self._situar()
        a = self._tudo()
        if lido and iguais(a, lido):
            return a
        for _ in range(2):
            b = self._tudo()
            if iguais(a, b):
                return b
            a = b
        raise RuntimeError("a leitura do teclado veio com erro")

    def gravar(self, depois, lido=None, perfil=None):
        """`lido` e `perfil`: como estava quando a pessoa começou a mexer."""
        conferir(depois, self.u)
        self._situar()
        if perfil is not None and perfil != self.perfil:
            raise RuntimeError("o perfil mudou no teclado. Desfaça e tente de novo")
        antes = self._tudo()
        if not lido or not iguais(antes, lido):
            antes = self.ler()
        onde = self.perfil, self.camada_fn
        lista = pacotes(antes, depois, *onde)
        if not lista:
            return
        try:
            self._mandar(lista)
            certo = iguais(self._tudo(), depois) or iguais(self.ler(), depois)
        except Exception:
            self._mandar(pacotes(self.ler(), antes, *onde))
            raise
        if not certo:
            self._mandar(pacotes(self.ler(), antes, *onde))
            raise RuntimeError("o teclado não confirmou a gravação")

    def _mandar(self, lista):
        for b, pausa in lista:
            self._enviar(b)
            time.sleep(pausa)
        time.sleep(1)                           # apagar e regravar a memória interna

    # ---------- opções: valem na hora ----------
    def _por(self, certo, *comando):
        for i in range(40):                     # confirma em uns 15 ms
            if i % 10 == 0:                     # ocupado gravando outra coisa, ele ignora: manda de novo
                self._enviar(pacote(*comando))
            if certo():
                return
            time.sleep(0.02)
        raise RuntimeError("o teclado não confirmou a mudança")

    def perfil_atual(self):
        return self._pedir(GET_PERFIL)[1]

    def por_perfil(self, n):
        self._por(lambda: self._pedir(GET_PERFIL)[1] == n, SET_PERFIL, n)

    def opcoes(self):
        r = self._pedir(GET_OPCOES)
        return {"sistema": r[1], "fn": r[2], "esbarrao": r[3], "estavel": r[4], "setas": r[5]}

    def por_opcao(self, nome, v):
        o = {**self.opcoes(), nome: int(v)}
        if not (o["fn"] < 2 and o["esbarrao"] < 2 and o["estavel"] <= 5 and o["setas"] < 2):
            raise RuntimeError("opção fora do limite")
        self._por(lambda: self.opcoes() == o, SET_OPCOES, *o.values())
        time.sleep(0.4)                         # termina de gravar
        return o

    def macro(self, i):
        a, b = (self._paginas(4, LER_MACRO, i, None) for _ in range(2))
        if a != b:
            raise RuntimeError("a leitura do teclado veio com erro")
        return a

    def por_macro(self, i, b):
        if not 0 <= i < acoes.MACROS or len(b) != 256:
            raise RuntimeError("macro fora do limite")          # da posição 56 em diante, ele apaga a calibração
        n = max(1, -(-(len(b.rstrip(b"\0")) + 4) // 56))         # vai junto o fim da macro: quatro zeros
        self._mandar([(pacote(GRAVAR_MACRO, 2 * i, k, 56, int(k == n - 1), corpo=b[56 * k:56 * k + 56]), 0.05) for k in range(n)])
        util = min(56 * n, 256)
        if self.macro(i)[:util] != b[:util]:
            raise RuntimeError("o teclado não confirmou a macro")

    def por_foto(self, i, cores):
        """Cor de cada tecla, {posição: "#RRGGBB"}, em um dos 5 desenhos. Este o teclado não deixa ler de volta."""
        if not 0 <= i < 5:
            raise RuntimeError("desenho fora do limite")
        b = bytearray(378)
        for p, c in cores.items():
            if p in NOMES:
                b[3 * p:3 * p + 3] = bytes.fromhex(c.lstrip("#"))
        self._mandar([(pacote(GRAVAR_FOTO, i, 255, k, len(b[56 * k:56 * k + 56]), int(k == 6), corpo=b[56 * k:56 * k + 56]), 0.05)
                      for k in range(7)])
        r = self._pedir(keyboard.GET_LED)
        if r[1] == efeitos_teclado.MODO_DESENHO:                # já estava mostrando: manda de novo, para trocar na hora
            self._enviar(bytes([0]) + bytes([keyboard.SET_LED, *r[1:8], 255 - ((keyboard.SET_LED + sum(r[1:8])) & 255)]) + bytes(55))
            time.sleep(0.2)

    def restaurar(self):
        """Volta tudo ao que veio de fábrica."""
        self._enviar(pacote(RESTAURAR))
        time.sleep(3)

    def taxa(self):
        c = self._pedir(GET_TAXA)[2]
        return TAXAS[c] if c < len(TAXAS) else None

    def por_taxa(self, hz):
        if self.taxa() != hz:
            self._enviar(pacote(SET_TAXA, 0, TAXAS.index(hz)))
            time.sleep(0.5)
            if self.taxa() != hz:
                raise RuntimeError("o teclado não confirmou a taxa")


def curso(r):
    """(posição, passos) de um aviso de tecla se movendo; None se for outra coisa."""
    if len(r) >= 5 and r[0] == 5 and r[1] == AO_VIVO and r[4] < POSICOES:
        return r[4], r[2] | r[3] << 8
    return None


class Curso:
    """Quanto cada tecla está afundada agora, em mm. Só a profundidade, e só enquanto estiver ligado."""

    def __init__(self):
        self.agora, self._fim = {}, threading.Event()
        with Teclas() as t:
            self.u = t.u
            t._enviar(pacote(AO_VIVO, 1))
        for d in hid.enumerate(VID):
            if d["usage_page"] == 0xFFFF and d["usage"] == 1:
                threading.Thread(target=self._ouvir, args=(d["path"],), daemon=True).start()

    def _ouvir(self, caminho):
        h = hid.device()
        try:
            h.open_path(caminho)
            while not self._fim.is_set():
                c = curso(h.read(64, 50))
                if c:
                    self.agora[c[0]] = c[1] * self.u
        except (OSError, ValueError):
            pass
        finally:
            h.close()

    def fechar(self):
        self._fim.set()
        with Teclas() as t:
            t._enviar(pacote(AO_VIVO, 0))


class Calibracao:
    """O teclado reaprende o começo e o fim do curso de cada tecla, como no site da Akko.

    `comecar` com as teclas soltas; depois cada tecla precisa ir até o fundo. Encerrar com alguma
    faltando deixa essa tecla sem medida, por isso `acabar` só aceita com todas prontas."""
    PRONTA = 300                                # abaixo disso, a tecla ainda não chegou ao fundo

    def __init__(self):
        self.prontas = set()

    def comecar(self):
        with Teclas() as t:
            t._enviar(pacote(SOLTAS, 1))
            time.sleep(2)
            t._enviar(pacote(SOLTAS, 0))
            time.sleep(0.1)
            t._enviar(pacote(FUNDO, 1))
            time.sleep(0.5)

    def olhar(self):
        with Teclas() as t:
            b = t._paginas(4, LER, 254, 1, None)
        self.prontas |= {p for p in NOMES if int.from_bytes(b[2 * p:2 * p + 2], "little") >= self.PRONTA}
        return self.prontas

    def acabar(self):
        if self.prontas != set(NOMES):
            raise RuntimeError("ainda faltam teclas")
        with Teclas() as t:
            t._enviar(pacote(FUNDO, 0))
            time.sleep(1)
