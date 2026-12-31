"""O que uma tecla do teclado magnético pode fazer: outra tecla, atalho, mídia, mouse, macro...

Cada ação são 4 bytes, guardados aqui como um número (byte 0 = o menor). As macros são listas de
eventos (código, apertou?, espera em ms). Formato: https://github.com/kayzidev/open-akko (GPL-3.0).
"""
import ctypes


def acao(*b):
    return int.from_bytes(bytes(b), "little")


DESLIGADA = 0
MACROS = 20
CONTROLES = range(224, 232)

# código USB -> nome (teclado americano, como o TAC75)
TECLAS = {
    **{4 + i: c for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ")}, **{30 + i: c for i, c in enumerate("1234567890")},
    40: "Enter", 41: "Esc", 42: "Backspace", 43: "Tab", 44: "Espaço", 45: "-", 46: "=", 47: "[", 48: "]", 49: "\\",
    51: ";", 52: "'", 53: "`", 54: ",", 55: ".", 56: "/", 57: "Caps Lock", **{58 + i: f"F{i + 1}" for i in range(12)},
    70: "Print Screen", 71: "Scroll Lock", 72: "Pause", 73: "Insert", 74: "Home", 75: "Page Up", 76: "Delete", 77: "End",
    78: "Page Down", 79: "→", 80: "←", 81: "↓", 82: "↑", 83: "Num Lock", 84: "Num /", 85: "Num *", 86: "Num -",
    87: "Num +", 88: "Num Enter", **{89 + i: f"Num {(i + 1) % 10}" for i in range(10)}, 99: "Num .", 100: "\\ (ISO)",
    101: "Menu", **{104 + i: f"F{i + 13}" for i in range(12)}, 135: "/ (ABNT)",
    224: "Ctrl", 225: "Shift", 226: "Alt", 227: "Win", 228: "Ctrl dir.", 229: "Shift dir.", 230: "Alt dir.", 231: "Win dir.",
}
# (código, 0) no segundo número: tecla estendida
_SCAN = {
    **dict(zip((0x1E, 0x30, 0x2E, 0x20, 0x12, 0x21, 0x22, 0x23, 0x17, 0x24, 0x25, 0x26, 0x32, 0x31, 0x18, 0x19, 0x10, 0x13,
                0x1F, 0x14, 0x16, 0x2F, 0x11, 0x2D, 0x15, 0x2C), range(4, 30))),
    **{2 + i: 30 + i for i in range(10)}, 0x1C: 40, 0x01: 41, 0x0E: 42, 0x0F: 43, 0x39: 44, 0x0C: 45, 0x0D: 46, 0x1A: 47,
    0x1B: 48, 0x2B: 49, 0x27: 51, 0x28: 52, 0x29: 53, 0x33: 54, 0x34: 55, 0x35: 56, 0x3A: 57,
    **{0x3B + i: 58 + i for i in range(10)}, 0x57: 68, 0x58: 69, 0x46: 71, 0x45: 83, 0x37: 85, 0x4A: 86, 0x4E: 87,
    0x4F: 89, 0x50: 90, 0x51: 91, 0x4B: 92, 0x4C: 93, 0x4D: 94, 0x47: 95, 0x48: 96, 0x49: 97, 0x52: 98, 0x53: 99,
    0x56: 100, 0x73: 135, 0x1D: 224, 0x2A: 225, 0x38: 226, 0x36: 229,
    0xE037: 70, 0xE052: 73, 0xE047: 74, 0xE049: 75, 0xE053: 76, 0xE04F: 77, 0xE051: 78, 0xE04D: 79, 0xE04B: 80,
    0xE050: 81, 0xE048: 82, 0xE035: 84, 0xE01C: 88, 0xE05D: 101, 0xE05B: 227, 0xE05C: 231, 0xE01D: 228, 0xE038: 230,
    0xE11D: 72,
}
_POR_VK = {0x13: 72, 0x90: 83, 0x2C: 70, 0xA0: 225, 0xA1: 229, 0xA2: 224, 0xA3: 228, 0xA4: 226, 0xA5: 230}
_LADOS = {"Shift_R": 229, "Control_R": 228, "Alt_R": 230}


def tecla_do_evento(e):
    """Tecla apertada na janela (evento do Tk) -> código USB, seja qual for o idioma do Windows."""
    if e.keysym in _LADOS:
        return _LADOS[e.keysym]
    if e.keycode in _POR_VK:
        return _POR_VK[e.keycode]
    return _SCAN.get(ctypes.windll.user32.MapVirtualKeyW(e.keycode, 4))


def atalho(teclas):
    """Até 3 teclas juntas (Ctrl, Shift... na frente) -> ação."""
    t = sorted(dict.fromkeys(teclas), key=lambda k: k not in CONTROLES)
    if not 1 <= len(t) <= 3:
        raise ValueError("um atalho tem de 1 a 3 teclas")
    return acao(0, 0, t[0], 0) if len(t) == 1 else acao(0, *[0] * (3 - len(t)), *t)


def macro(i, modo=0):
    """O teclado lê a macro n no lugar da 2n (defeito dele): por isso aqui só se usam as posições pares."""
    return acao(9, modo, 2 * i, 0)


FN = acao(10, 1, 0, 0)
MODOS_MACRO = ("Ao apertar", "Liga e desliga", "Enquanto segura")
GRUPOS = {
    "Letras": {TECLAS[k]: acao(0, 0, k, 0) for k in range(4, 30)},
    "Números e sinais": {TECLAS[k]: acao(0, 0, k, 0) for k in (*range(30, 40), 45, 46, 47, 48, 49, 51, 52, 53, 54, 55, 56, 100, 135)},
    "F1 a F24": {TECLAS[k]: acao(0, 0, k, 0) for k in (*range(58, 70), *range(104, 116))},
    "Edição e setas": {TECLAS[k]: acao(0, 0, k, 0) for k in (40, 41, 42, 43, 44, 57, 73, 76, 74, 77, 75, 78, 82, 81, 80, 79, 70, 71, 72, 101)},
    "Ctrl, Shift, Alt, Fn": {**{TECLAS[k]: acao(0, 0, k, 0) for k in CONTROLES}, "Fn": FN, "Travar o Fn": acao(10, 13, 0, 0)},
    "Teclado numérico": {TECLAS[k]: acao(0, 0, k, 0) for k in range(83, 100)},
    "Atalhos": {"Copiar": atalho((224, 6)), "Colar": atalho((224, 25)), "Mostrar a área de trabalho": atalho((227, 7)),
                "Abrir pastas": atalho((227, 8)), "Bloquear o PC": atalho((227, 15)), "Recortar a tela": atalho((227, 225, 22)),
                "Gerenciador de tarefas": atalho((224, 225, 41)), "Trocar idioma": atalho((224, 44)),
                "Lupa: aumentar": atalho((227, 46)), "Lupa: diminuir": atalho((227, 45))},
    "Som e música": {"Aumentar volume": acao(3, 0, 233, 0), "Diminuir volume": acao(3, 0, 234, 0), "Mudo": acao(3, 0, 226, 0),
                     "Tocar ou pausar": acao(3, 0, 205, 0), "Próxima": acao(3, 0, 181, 0), "Anterior": acao(3, 0, 182, 0),
                     "Parar": acao(3, 0, 183, 0), "Abrir o tocador": acao(3, 0, 131, 1)},
    "Programas e internet": {"Calculadora": acao(3, 0, 146, 1), "E-mail": acao(3, 0, 138, 1), "Meu computador": acao(3, 0, 148, 1),
                             "Pesquisar": acao(3, 0, 33, 2), "Página inicial": acao(3, 0, 35, 2), "Voltar": acao(3, 0, 36, 2),
                             "Recarregar": acao(3, 0, 39, 2)},
    "Mouse": {"Clique esquerdo": acao(1, 0, 240, 0), "Clique direito": acao(1, 0, 241, 0), "Clique do meio": acao(1, 0, 242, 0),
              "Botão voltar": acao(1, 0, 243, 0), "Botão avançar": acao(1, 0, 244, 0)},
    "Teclado e PC": {"Luz mais forte": acao(13, 2, 1, 0), "Luz mais fraca": acao(13, 2, 2, 0), "Próximo perfil": acao(8, 0, 1, 0),
                     "Perfil anterior": acao(8, 0, 2, 0), "Trocar de perfil": acao(8, 0, 3, 0),
                     "Brilho da tela +": acao(3, 0, 111, 0), "Brilho da tela -": acao(3, 0, 112, 0),
                     "Suspender o PC": acao(2, 0, 130, 0), "Desligar o PC": acao(2, 0, 129, 0)},
}
_NOMES = {v: n for g in GRUPOS.values() for n, v in g.items()}
_NOMES |= {acao(8, 0, 4, i): f"Perfil {i + 1}" for i in range(4)}


def nome(v):
    if v in _NOMES:
        return _NOMES[v]
    b = v.to_bytes(4, "little")
    if v == DESLIGADA:
        return "Nada"
    if b[0] == 9:
        return f"Macro {b[2] // 2 + 1}" if b[2] % 2 == 0 else "Macro do site"
    if b[0] == 0:
        return "+".join(TECLAS.get(k, "?") for k in b[1:] if k)
    return "Do teclado"


def aceita(v):
    """Só os tipos de ação que este teclado conhece."""
    b = v.to_bytes(4, "little")
    if b[0] == 9:
        return b[1] in (0, 1, 2) and b[2] in range(0, 2 * MACROS, 2) and not b[3]
    return b[0] in (0, 1, 2, 3, 8, 10, 13)


# ---------- as 4 etapas da tecla de várias ações ----------
ETAPAS = ("Metade ao descer", "Fundo", "Saiu do fundo", "Metade ao subir")
VAZIO, TOQUE, SEGURA = range(3)


def ler_etapas(b):
    """Byte do teclado -> 4 estados. SEGURA vale daquela etapa até a seguinte."""
    return [(VAZIO, TOQUE, SEGURA, SEGURA)[b >> 2 * i & 3] for i in range(4)]


def montar_etapas(e):
    b = 0
    for i, v in enumerate(e):
        if v == SEGURA and i == 3:
            raise ValueError("não dá para segurar depois que a tecla subiu")
        b |= (0 if v == VAZIO else 1 if v == TOQUE else 3 if e[i + 1] == SEGURA else 2) << 2 * i
    return b


# ---------- macros ----------
BOTOES = {240: "Clique esquerdo", 241: "Clique direito", 242: "Clique do meio", 243: "Botão voltar", 244: "Botão avançar"}


def montar_macro(vezes, eventos):
    """[(código, apertou?, espera em ms depois)] -> 256 bytes."""
    if not 1 <= vezes <= 65535:
        raise ValueError("repetições fora do limite")
    b = bytearray(vezes.to_bytes(2, "little"))
    for k, apertou, ms in eventos:
        if k not in TECLAS and k not in BOTOES or not 0 <= ms <= 65535:
            raise ValueError("evento desconhecido")
        b += bytes([k, apertou << 7 | ms]) if 1 <= ms <= 127 else bytes([k, apertou << 7]) + ms.to_bytes(2, "little")
    if len(b) > 252:
        raise ValueError("a macro ficou comprida demais para o teclado")
    return bytes(b).ljust(256, b"\0")


def ler_macro(b):
    """256 bytes -> (vezes, eventos). ValueError se tiver algo que este programa não faz."""
    vezes, i, eventos = int.from_bytes(b[:2], "little"), 2, []
    if vezes == 65535 or not any(b[2:6]):
        return 1, []
    while i + 4 <= len(b) and any(b[i:i + 4]):
        k, x = b[i], b[i + 1]
        if k not in TECLAS and k not in BOTOES:
            raise ValueError("macro de outro programa")
        ms = x & 127
        if not ms:
            ms, i = int.from_bytes(b[i + 2:i + 4], "little"), i + 2
        eventos.append((k, x >> 7, ms))
        i += 2
    return vezes or 1, eventos
