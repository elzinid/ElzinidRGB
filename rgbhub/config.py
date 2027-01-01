"""Configuração persistente (config.json na pasta do projeto)."""
import copy
import json
import os
import sys
import threading

# No executável, a raiz é a pasta acima de "ElzinidRGB\\ElzinidRGB.exe".
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(
    sys.executable if getattr(sys, "frozen", False) else __file__)))
CONFIG_PATH = os.path.join(ROOT, "config.json")
LOG_DIR = os.path.join(ROOT, "logs")
if getattr(sys, "frozen", False):      # a biblioteca da tela grava log.log na pasta atual
    os.makedirs(LOG_DIR, exist_ok=True)
    os.chdir(LOG_DIR)

DEFAULTS = {
    "leds": {
        "ligado": True,
        "ventoinhas_ligadas": True,    # apaga só as ventoinhas e quem as acompanha
        "efeito": "fixo",          # fixo | respirar | piscar | arco-iris
        "cor": "#00AAFF",
        "cor2": "#FF2020",         # segunda cor, só nos efeitos de duas cores
        "fundo": "#000000",        # cor atrás da barra, só no efeito Barra passando (preto = apagado)
        "largura": 30,             # 10 a 80 (%): tamanho da barra, no mesmo efeito
        "brilho": 100,             # 5 a 100 (%)
        "inicializacao": "relampago",  # nenhuma | relampago | partes
        "velocidade": 100,         # 20 a 300 (%), só nos efeitos animados pelo PC
        "leds_por_conector": 100,  # LEDs enviados a cada conector ARGB
        "leds_por_ventoinha": 24,  # LEDs em uma volta da ventoinha
        "dispositivos": {},        # nome -> segue as ventoinhas? (ausente = sim)
        "conectores": {},          # "aparelho|zona" -> {"ordem": [0,1,2], "leds": n} e, em
                                   # sequência, {"modelo": chave, "ventoinhas": n, "passar": bool, "paralelo": bool}.
                                   # "luz": {"efeito", "cor", "cor2", "fundo"} = luz própria do grupo
        "passar_grupos": False,    # o efeito atravessa os grupos em vez de se repetir em cada um
        "zonas": {},               # nome -> [[zona, tamanho ajustável?]]
        "tipos": {},               # nome -> tipo do aparelho no OpenRGB
        "fitas": {},               # nome -> endereço das fitas Bluetooth adicionadas
        "fita_adianto": 60,        # ms: adianta a fita para ela mudar junto com as ventoinhas
        "separados": {},           # nome -> {efeito, cor, brilho, cor2, velocidade} de quem não segue
        "brilhos": {},             # nome -> brilho próprio de quem segue (ausente = o das ventoinhas)
        "fechar_openrgb": True,    # fecha o OpenRGB depois de aplicar (consumo zero)
    },
    "controle": {                  # 8BitDo Ultimate 2: fica gravado nele, só é enviado quando a pessoa muda
        "ligado": True,
        "efeito": "arco-iris",
        "cor": "#0060FF",
        "cor2": "#FF2020",
        "brilho": 100,
        "velocidade": 7,           # 1 a 15, só no Anel de fogo
    },
    "webcam": {},                  # só o que a pessoa mudou: nome -> valor ou "auto" (webcam.CONTROLES e extras)
    "dualsense": {                 # controle do PS5: ele esquece ao desligar, o app manda de novo ao conectar
        "ligado": True,
        "efeito": "fixo",          # as chaves de dualsense_efeitos.CATEGORIAS
        "cor": "#0060FF",
        "cor2": "#FF2020",
        "brilho": 100,
        "velocidade": 100,         # 20 a 300 (%)
        "jogador": "Apagadas",     # Apagadas | 1 a 4 | Todas
    },
    "minhas_cores": [],            # cores criadas no painel, a mais nova primeiro
    "tela": {
        "ligada": True,
        "arquivo": "",             # imagem ou GIF
        "fps_max": 12,
        "brilho": 60,
        "girar": 0,                # 0 / 90 / 180 / 270
    },
}

_lock = threading.Lock()


def _merge(base, extra):
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load():
    try:
        with open(CONFIG_PATH, encoding="utf-8-sig") as f:
            return _merge(DEFAULTS, json.load(f))
    except (OSError, ValueError):
        return copy.deepcopy(DEFAULTS)


def save(cfg):
    with _lock:
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        os.replace(tmp, CONFIG_PATH)
