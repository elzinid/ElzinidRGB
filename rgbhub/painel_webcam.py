"""Periféricos > Webcam: imagem, enquadramento, foco e luz, direto na câmera."""
import logging
import subprocess
import threading
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageTk

from . import webcam
from .video import achar_ffmpeg

log = logging.getLogger("rgbhub.webcam")
VIGIA = 4000        # ms entre uma leitura e outra, só com a aba na tela
VISTA = 416, 234
NOMES = {"brilho": "Brilho", "contraste": "Contraste", "saturacao": "Saturação", "nitidez": "Nitidez", "zoom": "Zoom",
         "pan": "Lados", "tilt": "Altura", "foco": "Foco", "exposicao": "Exposição", "branco": "Tom"}
SUFIXO = {"brilho": "%", "contraste": "%", "saturacao": "%", "nitidez": "%", "zoom": "%", "branco": "K"}
PRONTOS = {"Natural": (50, 50, 50, 50), "Vivo": (52, 62, 68, 58), "Suave": (54, 42, 48, 30), "Cinema": (46, 64, 40, 45),
           "P&B": (50, 58, 0, 55)}
IMAGEM = "brilho", "contraste", "saturacao", "nitidez"


class AbaWebcam:
    """`p` é o Painel, de onde vêm as peças e a configuração."""

    def __init__(self, p, pai):
        from .panel import CAMPO, FRACO
        self.p, self.pai, self.c = p, pai, p.cfg["webcam"]
        self._ocupado, self._pedidos, self._nome, self._limites, self._ff = False, {}, None, {}, None
        self.reguas, self.autos, self.chaves = {}, {}, {}
        esq, dir_ = p.colunas(pai)

        c = p.cartao(esq, "Webcam")
        self.estado = ctk.CTkLabel(c, text="Procurando a webcam...", font=p.f(12), text_color=FRACO, anchor="w", height=20)
        self.estado.pack(fill="x", padx=16)
        esc = ctk.ScalingTracker.get_window_scaling(p)
        self._tam = tuple(round(v * esc) // 2 * 2 for v in VISTA)
        self._vazio = ImageTk.PhotoImage(Image.new("RGB", self._tam, CAMPO))
        self.vista = tk.Label(c, bd=0, bg=CAMPO, fg=FRACO, image=self._vazio, compound="center", font=("Segoe UI", 10),
                              text="A câmera só liga quando você pedir")
        self.vista.pack(padx=16, pady=8)
        self.b_ver = p.botao(c, "Ver imagem", self._ver, height=32)
        self.b_ver.pack(fill="x", padx=16, pady=(0, 12))

        c = p.cartao(esq, "Enquadramento")
        self.l_angulo = ctk.CTkFrame(c, fg_color="transparent")
        self.l_angulo.pack(fill="x", padx=16, pady=(2, 8))
        ctk.CTkLabel(self.l_angulo, text="Ângulo", width=86, anchor="w", font=p.f()).pack(side="left")
        self.angulo = self._segmentos(self.l_angulo, [f"{v}°" for v in webcam.ANGULOS],
                                      lambda t: self._mudar("angulo", int(t[:-1])))
        self.angulo.pack(side="left", fill="x", expand=True, padx=8)
        for n in ("zoom", "pan", "tilt"):
            self._regua(c, n)
        self._chave(c, "espelhar", "Espelhar a imagem")
        ctk.CTkLabel(c, text="Lados e altura funcionam com zoom.", font=p.f(12), text_color=FRACO, anchor="w",
                     height=18).pack(fill="x", padx=16, pady=(0, 10))

        c = p.cartao(dir_, "Imagem")
        l = ctk.CTkFrame(c, fg_color="transparent")
        l.pack(fill="x", padx=13, pady=(0, 8))
        l.grid_columnconfigure(tuple(range(len(PRONTOS))), weight=1, uniform="jeito")
        self.jeitos = {}
        for i, (n, v) in enumerate(PRONTOS.items()):
            b = self.jeitos[n] = p.botao(l, n, lambda v=v: self._mudar_varios(dict(zip(IMAGEM, v))), width=50, height=34,
                                         border_width=2)
            b.grid(row=0, column=i, padx=3, sticky="ew")
        for n in IMAGEM:
            self._regua(c, n)
        self._chave(c, "hdr", "HDR (equilibra claro e escuro)")
        self._chave(c, "antitremor", "Evitar que a luz do ambiente pisque")

        c = p.cartao(dir_, "Foco e luz", "No automático a câmera decide. Desligue para ajustar à mão.")
        for n, t in (("foco", "Foco automático"), ("exposicao", "Exposição automática"), ("branco", "Tom automático")):
            s = self.autos[n] = p.chave(c, t, True, lambda v, n=n: self._auto(n, v))
            s.pack(anchor="w", padx=16, pady=(4, 2))
            self._regua(c, n)
            if n == "foco":
                self.b_foco = p.botao(c, "Focar em mim e travar", self._focar, height=32)
                self.b_foco.pack(fill="x", padx=16, pady=(2, 4))
                ctk.CTkLabel(c, text="Fique no meio da imagem. Mudou de lugar? É só clicar de novo.", font=p.f(12),
                             text_color=FRACO, anchor="w", height=18).pack(fill="x", padx=16, pady=(0, 8))
        p.botao(c, "Voltar ao padrão", self._padrao, height=32).pack(fill="x", padx=16, pady=(4, 14))

        self._espera = pai.after(VIGIA, self._vigiar)
        pai.bind("<Map>", lambda e: self._vigiar())     # olha na hora em que a aba aparece
        pai.bind("<Unmap>", lambda e: self._parar())
        pai.bind("<Destroy>", lambda e: self._parar())

    # ---------- peças ----------
    def _segmentos(self, pai, valores, comando):
        from .panel import BORDA, CAMPO, DESTAQUE, DESTAQUE2, TEXTO
        return ctk.CTkSegmentedButton(pai, values=valores, command=comando, font=self.p.f(), height=28, fg_color=CAMPO,
                                      unselected_color=CAMPO, unselected_hover_color=BORDA, selected_color=DESTAQUE,
                                      selected_hover_color=DESTAQUE2, text_color=TEXTO, corner_radius=10)

    def _regua(self, pai, n):
        s = self.reguas[n] = self.p.deslizante(pai, NOMES[n], 0, 100, 0, lambda v: self._mudar(n, v), SUFIXO.get(n, ""))
        antes = s.cget("command")

        def arrastou(v):                                # muda na câmera enquanto arrasta
            antes(v)
            self._mudar(n, int(v), False)
        s.configure(command=arrastou)

    def _chave(self, pai, n, texto):
        s = self.chaves[n] = self.p.chave(pai, texto, False, lambda v: self._mudar(n, v))
        s.pack(anchor="w", padx=16, pady=(2, 10))

    # ---------- mudanças ----------
    def _mudar(self, n, v, guardar=True):
        self._mudar_varios({n: v}, guardar)

    def _mudar_varios(self, quais, guardar=True):
        if not self._limites:
            return                                      # sem webcam
        if "angulo" in quais:                           # o ângulo escolhe o zoom e volta para o meio
            for d in (self._pedidos, self.c):
                for n in ("zoom", "pan", "tilt"):
                    d.pop(n, None)
        self._pedidos.update(quais)
        self.c.update(quais)
        if guardar:
            self.p.app.save()
        self._falar()

    def _auto(self, n, liga):
        self._mudar(n, "auto" if liga else self._limites.get(n, {}).get("valor", 0))

    def _padrao(self):
        d = {n: "auto" if x["auto_existe"] else x["padrao"] for n, x in self._limites.items()}
        if self.l_angulo.winfo_manager():
            d = {n: v for n, v in d.items() if n not in ("zoom", "pan", "tilt")}
            d.update(angulo=78, espelhar=False, antitremor=True)
        self._mudar_varios(d)

    # ---------- conversa com a câmera ----------
    def _falar(self):
        """Uma conversa por vez: aplica os últimos pedidos, se houver, e lê como a câmera está."""
        if self._ocupado:
            return
        self._ocupado, pedidos, self._pedidos = True, self._pedidos, {}

        def worker():
            nome, lido, extras, ruins = None, {}, {}, []
            try:
                with webcam.Webcam() as w:
                    nome, ruins = w.nome, w.aplicar(pedidos)
                    lido, extras = w.ler(), w.extras()
            except OSError as e:
                log.debug("%s", e)
            except Exception:
                log.exception("Webcam")
            self.p.app.ui_q.put(lambda: self._respondeu(nome, lido, extras, ruins))
        threading.Thread(target=worker, daemon=True).start()

    def _respondeu(self, nome, lido, extras, ruins):
        self._ocupado = False
        if not self.pai.winfo_exists():
            return
        if self._pedidos:
            return self._falar()
        self._nome, self._limites = nome, lido
        self.estado.configure(text="Conectada" if nome else "Nenhuma webcam encontrada.")
        if ruins:
            self.p.app.status_var.set("A webcam não aceitou: " + ", ".join(NOMES.get(n, n).lower() for n in ruins))
        self._mostrar(lido, extras)

    def _mostrar(self, lido, extras):
        from .panel import CAMPO, DESTAQUE
        for n, s in self.reguas.items():
            x = lido.get(n)
            if x and n in webcam.SO_LIGADA and n in self.c:
                x = {**x, "valor": self.c[n]}           # com a imagem desligada ela responde 0
            if x and n == "foco" and not x["auto"] and isinstance(self.c.get(n), int):
                x = {**x, "valor": self.c[n]}           # desligada, ela responde o mínimo
            livre = bool(x) and not x["auto"]
            jeito = (x["min"], x["max"], x["valor"], livre) if x else None
            if getattr(s, "jeito", 0) == jeito:
                continue
            s.jeito = jeito
            s.configure(state="normal" if livre else "disabled", progress_color=DESTAQUE if livre else CAMPO)
            if x:
                s.configure(from_=x["min"], to=x["max"])
                s.mostrar(x["valor"])
        for n, s in self.autos.items():
            x = lido.get(n)
            self._por_chave(s, bool(x and x["auto"]), bool(x and x["auto_existe"]))
        for n, s in self.chaves.items():
            self._por_chave(s, bool(self.c.get(n, extras.get(n))), "angulo" in extras)
        if "angulo" in extras:
            self.angulo.set(f"{extras['angulo']}°")
        self.angulo.configure(state="normal" if "angulo" in extras else "disabled")
        agora = tuple(lido[n]["valor"] for n in IMAGEM) if all(n in lido for n in IMAGEM) else None
        for n, b in self.jeitos.items():
            b.configure(border_color=DESTAQUE if PRONTOS[n] == agora else CAMPO)

    @staticmethod
    def _por_chave(s, ligada, existe):
        s.configure(state="normal")
        s.select() if ligada else s.deselect()
        if not existe:
            s.configure(state="disabled")

    def _vigiar(self):
        if not self.pai.winfo_exists():
            return
        self.pai.after_cancel(self._espera)
        self._espera = self.pai.after(VIGIA, self._vigiar)
        if self.pai.winfo_ismapped() and self.p.state() != "iconic":
            self._falar()
        else:
            self._parar()

    def _focar(self):
        exe = achar_ffmpeg()
        if self._ocupado or not self._nome or not exe:
            return
        via = bool(self._ff)
        self._parar("Procurando o foco...")
        self._ocupado = True
        self.b_foco.configure(state="disabled", text="Focando... fique parado")

        def worker():
            v, erro = None, "a webcam não respondeu"
            try:
                v = webcam.focar(exe)
            except OSError as e:
                erro = str(e)
            except Exception:
                log.exception("Foco da webcam")
            self.p.app.ui_q.put(lambda: pronto(v, erro))

        def pronto(v, erro):
            self._ocupado = False
            if v is not None:
                self.c["foco"] = v
                self.p.app.save()
            self.p.app.status_var.set("Foco travado em você" if v is not None else "Foco: " + erro)
            if self.pai.winfo_exists():
                self.b_foco.configure(state="normal", text="Focar em mim e travar")
                self._falar()
                if via and self.pai.winfo_ismapped():
                    self._ver()
                elif not self._ff:
                    self.vista.configure(text="A câmera só liga quando você pedir")
        threading.Thread(target=worker, daemon=True).start()

    # ---------- imagem ao vivo ----------
    def _ver(self):
        if self._ff:
            return self._parar()
        exe = achar_ffmpeg()
        if not self._nome or not exe:
            self.p.app.status_var.set("Nenhuma webcam encontrada" if exe else "O ffmpeg não foi encontrado")
            return
        w, h = self._tam
        self._ff = ff = subprocess.Popen(
            [exe, "-v", "error", *self._entrada(), "-an", "-vf", f"fps=15,scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08000000)
        self._quadro, self._foto = None, ImageTk.PhotoImage("RGB", self._tam)
        self.b_ver.configure(text="Parar")
        self.vista.configure(text="Ligando a câmera...")

        def ler():
            while len(b := ff.stdout.read(w * h * 3)) == w * h * 3:
                self._quadro = b
            ff.stdout.close()
            ff.wait()
        threading.Thread(target=ler, daemon=True).start()
        self._pintar(ff)

    def _entrada(self):
        return ["-f", "dshow", "-rtbufsize", "64M", "-video_size", "1280x720", "-framerate", "30", "-i", f"video={self._nome}"]

    def _pintar(self, ff):
        if ff is not self._ff:
            return
        b, self._quadro = self._quadro, None
        if b:
            self._foto.paste(Image.frombytes("RGB", self._tam, b))
            if self.vista.cget("text"):
                self.vista.configure(image=self._foto, text="")
        elif ff.poll() is not None:
            self._parar("Outro programa está usando a câmera.\nFeche ele (o NVIDIA Broadcast, por exemplo) para ver aqui.\n"
                        "Os ajustes funcionam mesmo assim.")
            return
        self.pai.after(33, self._pintar, ff)

    def _parar(self, aviso="A câmera só liga quando você pedir"):
        ff, self._ff = self._ff, None
        if not ff:
            return
        if ff.poll() is None:
            ff.kill()
        if self.vista.winfo_exists():
            self.vista.configure(image=self._vazio, text=aviso)
            self.b_ver.configure(text="Ver imagem")

    def arrumar(self):
        """O painel chama nas mudanças de configuração; aqui nada depende dela."""
