"""ElzinidRGB: ícone na bandeja + painel para LEDs e telinha.

Sem a janela aberta, o app só fica esperando: a CPU fica em ~0%.
"""
import gc
import locale
import logging
import logging.handlers
import os
import queue
import socket
import sys
import threading
import tkinter as tk

import psutil
import pystray
from PIL import Image, ImageDraw

from . import atualizar, config, webcam
from .dualsense import Luz
from .leds import LedController
from .screen import ScreenController

log = logging.getLogger("rgbhub")
SINGLE_INSTANCE_PORT = 47321


def _setup_logging():
    os.makedirs(config.LOG_DIR, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(os.path.join(config.LOG_DIR, "elzinidrgb.log"),
                                             maxBytes=512_000, backupCount=1, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(h)


def _icon_image(lado=64):
    """O emblema: um E cortado em três lâminas dentro de um hexágono preto."""
    S = lado * 4
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def hexagono(r, cor):
        d.polygon([(S / 2 + S * r * x, S / 2 + S * r * y) for x, y in
                   ((0, -1), (0.866, -0.5), (0.866, 0.5), (0, 1), (-0.866, 0.5), (-0.866, -0.5))], fill=cor)
    vermelho, branco, preto = (225, 10, 10), (255, 255, 255), (0, 0, 0)
    hexagono(0.5, branco)
    hexagono(0.455, preto)
    hexagono(0.415, vermelho)
    hexagono(0.355, preto)
    for y, fim, cor in ((0.335, 0.70, branco), (0.455, 0.60, vermelho), (0.575, 0.70, branco)):
        d.polygon([(S * x, S * v) for x, v in ((0.30, y), (fim, y), (fim - 0.07, y + 0.09), (0.30, y + 0.09))], fill=cor)
    return img.resize((lado, lado), Image.LANCZOS)


class App:
    def __init__(self):
        self.cfg = config.load()
        self.ui_q = queue.Queue()
        self.icone = _icon_image()
        self.atualizacao = None         # versão nova encontrada
        self._avisou = False
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("ElzinidRGB")
        self.panel = None
        self.status_var = tk.StringVar(value="Pronto")
        self.leds = LedController(on_status=self._post_status)
        self.screen = ScreenController(on_status=self._post_status)
        self.dualsense = Luz(self.cfg["dualsense"], lambda mem: self.leds.cor_ventoinhas(self.cfg["leds"], mem))
        self.tray = pystray.Icon("elzinidrgb", self.icone, "ElzinidRGB", menu=pystray.Menu(
            pystray.MenuItem("Abrir painel", lambda: self.ui_q.put(self.open_panel), default=True),
            pystray.MenuItem(lambda i: "Desligar LEDs" if self.cfg["leds"]["ligado"] else "Ligar LEDs",
                             lambda: self.ui_q.put(self.toggle_leds)),
            pystray.MenuItem(lambda i: "Desligar ventoinhas" if self.cfg["leds"]["ligado"] and self.cfg["leds"]["ventoinhas_ligadas"]
                             else "Ligar ventoinhas",
                             lambda: self.ui_q.put(self.toggle_ventoinhas)),
            pystray.MenuItem(lambda i: "Desligar tela" if self.cfg["tela"]["ligada"] else "Ligar tela",
                             lambda: self.ui_q.put(self.toggle_screen)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Sair", lambda: self.ui_q.put(self.quit)),
        ))

    # ---------- infra ----------
    def _post_status(self, msg):
        self.ui_q.put(lambda: self.status_var.set(msg))

    def _poll(self):
        try:
            while True:
                self.ui_q.get_nowait()()
        except queue.Empty:
            pass
        self.root.after(250, self._poll)

    def save(self):
        config.save(self.cfg)
        try:
            self.tray.update_menu()
        except Exception:
            pass

    def apply_leds(self, intro="nenhuma"):
        led_cfg = dict(self.cfg["leds"])

        def worker():
            try:
                self.leds.apply(led_cfg, intro=intro,
                                refresh_names=lambda n: self.ui_q.put(lambda: self._refresh_devices(n)))
            except Exception as e:
                log.exception("LEDs")
                self._post_status(f"Erro nos LEDs: {e}")
        threading.Thread(target=worker, daemon=True).start()

    def apply_screen(self):
        self.screen.apply(self.cfg["tela"])

    def toggle_leds(self):
        self.cfg["leds"]["ligado"] = not self.cfg["leds"]["ligado"]
        self.save()
        self._sync_panel()
        self.apply_leds()

    def toggle_ventoinhas(self):
        L = self.cfg["leds"]
        acesas = L["ligado"] and L["ventoinhas_ligadas"]
        L["ventoinhas_ligadas"] = not acesas
        L["ligado"] = L["ligado"] or not acesas         # com tudo apagado, ligar as ventoinhas liga o app
        self.save()
        self._sync_panel()
        self.apply_leds()

    def toggle_screen(self):
        self.cfg["tela"]["ligada"] = not self.cfg["tela"]["ligada"]
        self.save()
        self._sync_panel()
        self.apply_screen()

    def quit(self):
        self.dualsense.parar()
        self.leds.parar()
        self.tray.stop()
        self.screen.stop()
        self.root.destroy()

    # ---------- painel ----------
    def open_panel(self):
        if self.panel is None:
            # Importado só aqui: na bandeja, a interface nem chega a ser carregada.
            import customtkinter as ctk
            # A biblioteca da tela usa vírgula decimal (pt-BR), que o Tk não aceita.
            locale.setlocale(locale.LC_NUMERIC, "C")
            ctk.set_appearance_mode("dark")
            # O CTk vigia o tema 33x/s e o zoom 10x/s; o tema aqui é fixo.
            ctk.AppearanceModeTracker.update_loop_interval = 3_600_000
            ctk.ScalingTracker.update_loop_interval = 1000
            from .panel import Painel
            self.panel = Painel(self)
            self.panel.protocol("WM_DELETE_WINDOW", self._close_panel)
            threading.Thread(target=self._aquecer, daemon=True).start()
        self.leds.painel_aberto(self.cfg["leds"]["fitas"], True)
        self.panel.deiconify()
        self.panel.lift()
        self.panel.focus_force()

    def _aquecer(self):
        try:
            self.leds.aquecer(self.cfg["leds"].get("fechar_openrgb", True))
        except Exception as e:
            self._post_status(f"Luzes: {e}")

    def procurar_fita(self, pronto):
        """pronto(): chamado na interface quando a busca acaba."""
        self.status_var.set("Procurando fita Bluetooth...")

        def worker():
            from . import fitas
            try:
                achadas, erro = fitas.procurar(), None
            except Exception as e:
                log.exception("Busca de fita")
                achadas, erro = [], e
            self.ui_q.put(lambda: self._achou_fita(achadas, erro, pronto))
        threading.Thread(target=worker, daemon=True).start()

    def _achou_fita(self, achadas, erro, pronto):
        from .fitas import NOME
        L = self.cfg["leds"]
        novas = [e for e, _ in achadas if e not in L["fitas"].values()]
        if erro:
            self.status_var.set("Não consegui usar o Bluetooth. Veja se ele está ligado no Windows")
        elif novas:
            n, i = NOME, 2
            while n in L["fitas"]:
                n, i = f"{NOME} {i}", i + 1
            L["fitas"][n], L["tipos"][n], L["dispositivos"][n] = novas[0], "LEDSTRIP", False
            L["separados"][n] = {"efeito": "fixo", "cor": "#FFFFFF", "brilho": 50}
            self.save()
            self._refresh_devices(list(dict.fromkeys([*(self.leds.device_names or L["dispositivos"]), n])))
            self.apply_leds()
            self.status_var.set("Fita adicionada. Ela deve acender em branco" if len(novas) == 1 else
                                "Adicionei a fita mais próxima. Se não for a sua, clique em Remover")
        elif achadas:
            self.status_var.set("Essa fita já está na lista")
        else:
            self.status_var.set("Nenhuma fita achada. Ligue a fita e feche o MR Star no celular")
        pronto()

    def remover_fita(self, n):
        L = self.cfg["leds"]
        for k in ("fitas", "tipos", "dispositivos", "separados", "brilhos"):
            L[k].pop(n, None)
        self.save()
        self._refresh_devices([x for x in (self.leds.device_names or L["dispositivos"]) if x != n], vazio=True)
        self.apply_leds()

    def testar_sincronia(self):
        """Tudo pisca junto por 15 s, para a pessoa ver se a fita está adiantada ou atrasada."""
        L = self.cfg["leds"]
        cfg = {**L, "ligado": True, "ventoinhas_ligadas": True, "efeito": "piscar", "cor": "#FFFFFF", "velocidade": 70,
               "brilho": max(40, L["brilho"]), "brilhos": {}, "dispositivos": {n: True for n in L["dispositivos"]},
               "conectores": {k: {i: v for i, v in a.items() if i != "luz"} for k, a in L["conectores"].items()}}
        self.status_var.set("Tudo pisca junto por 15 segundos. Mexa em Adiantar até a fita piscar igual")

        def worker():
            try:
                self.leds.apply(cfg)
            except Exception as e:
                log.exception("Teste da fita")
                self._post_status(f"Não consegui testar: {e}")
        threading.Thread(target=worker, daemon=True).start()
        if self._fim_teste:
            self.root.after_cancel(self._fim_teste)
        self._fim_teste = self.root.after(15000, self.apply_leds)

    _fim_teste = None

    def testar_tela(self):
        self.leds.testar_tela()
        self.status_var.set("Esquerda vermelha, em cima verde, direita azul. Trocado? Ligue Inverter lados")

    def testar_conector(self, aparelho, zona, canal):
        cfg = dict(self.cfg["leds"])

        def worker():
            try:
                self.leds.testar(cfg, aparelho, zona, canal)
            except Exception as e:
                log.exception("Teste do conector")
                self._post_status(f"Não consegui acender: {e}")
        threading.Thread(target=worker, daemon=True).start()

    def procurar_atualizacao(self, pedida=False):
        """Uma vez por dia sozinho, ou pelo botão."""
        if not atualizar.disponivel():
            return

        def worker():
            try:
                info = atualizar.procurar()
            except Exception as e:
                log.warning("Atualização: %s", e)
                if pedida:
                    self._post_status(f"Não consegui procurar atualização: {e}")
                return
            self.ui_q.put(lambda: self._achou(info, pedida))
        threading.Thread(target=worker, daemon=True).start()

    def _achou(self, info, pedida):
        self.atualizacao = info
        if info is None:
            if pedida:
                self.status_var.set("Você já tem a versão mais nova.")
            return
        self._sync_panel()
        if self.panel is None and not self._avisou:
            self._avisou = True
            try:
                self.tray.notify(f"Versão {info['versao']} disponível. Abra o app para atualizar.", "ElzinidRGB")
            except Exception:
                pass

    def atualizar(self):
        info = self.atualizacao

        def worker():
            try:
                atualizar.baixar(info, lambda p: self._post_status(f"Baixando a atualização... {p}%"))
                self.ui_q.put(instalar)
            except Exception as e:
                log.exception("Atualização")
                self._post_status(f"A atualização não deu certo: {e}")
                self.ui_q.put(self._sync_panel)

        def instalar():
            atualizar.iniciar_troca()
            self.quit()
        threading.Thread(target=worker, daemon=True).start()

    def _todo_dia(self):
        self.procurar_atualizacao()
        self.root.after(24 * 3600 * 1000, self._todo_dia)

    def copiar_relatorio(self):
        self.status_var.set("Procurando os aparelhos...")

        def worker():
            try:
                texto = self.leds.relatorio()
            except Exception as e:
                log.exception("Relatório")
                self._post_status(f"Não consegui fazer o relatório: {e}")
                return

            def copiar():
                self.root.clipboard_clear()
                self.root.clipboard_append(texto)
                self.status_var.set("Relatório copiado! Agora é só colar (Ctrl+V) na conversa.")
            self.ui_q.put(copiar)
        threading.Thread(target=worker, daemon=True).start()

    def _close_panel(self):
        import customtkinter as ctk
        p, self.panel = self.panel, None
        self.leds.painel_aberto(self.cfg["leds"]["fitas"], False)
        ctk.ScalingTracker.window_widgets_dict.pop(p, None)
        ctk.ScalingTracker.window_dpi_scaling_dict.pop(p, None)
        p.destroy()
        ctk.ScalingTracker.update_loop_running = False
        gc.collect()

    def _sync_panel(self):
        if self.panel is not None:
            self.panel.sincronizar()

    def _refresh_devices(self, names, vazio=False):
        if self.panel is not None and (names or vazio):
            self.panel.dispositivos(names)

    # ---------- execução ----------
    def run(self):
        self.tray.run_detached()
        self.dualsense.iniciar()
        threading.Thread(target=webcam.vigiar, args=(self.cfg["webcam"],), daemon=True).start()
        self.apply_screen()
        self.apply_leds(intro=self.cfg["leds"]["inicializacao"])
        if "--bandeja" not in sys.argv:
            self.open_panel()
        threading.Thread(target=atualizar.limpar, daemon=True).start()
        self.root.after(30_000, self._todo_dia)
        self._poll()
        self.root.mainloop()


def main():
    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", SINGLE_INSTANCE_PORT))
    except OSError:
        # já está rodando: pede para a instância aberta mostrar o painel
        try:
            socket.create_connection(("127.0.0.1", SINGLE_INSTANCE_PORT), timeout=2).close()
        except OSError:
            pass
        return
    lock.listen(1)
    _setup_logging()
    try:
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)  # nunca disputa CPU com jogos
    except Exception:
        pass
    signal = [p for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower().startswith("signalrgb")]
    app = App()
    if signal:
        app.status_var.set("Aviso: o SignalRGB está aberto e pode brigar pelos LEDs.")

    def ouvir():
        while True:
            try:
                conn, _ = lock.accept()
            except OSError:
                return
            try:
                conn.settimeout(0.5)
                pedido = conn.recv(8)
            except OSError:
                pedido = b""
            conn.close()
            app.ui_q.put(app.quit if pedido == b"sair" else app.open_panel)
    threading.Thread(target=ouvir, daemon=True).start()
    app.run()


if __name__ == "__main__":
    main()
