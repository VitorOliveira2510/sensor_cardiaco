
"""
Tkinter + Matplotlib para ler porta serial e plotar SOMENTE BPM em tempo real.
Agora com:
 - Botão "Limpar gráfico"
 - Botão "Como posicionar o sensor?" (janela com instruções)

Formato esperado (ajuste parse_line se precisar):
  "BPM: 72"

Dependências:
  pip install pyserial matplotlib


Tkinter + Matplotlib para ler porta serial e plotar SOMENTE BPM em tempo real.
Interface Ultra-Premium com cores roxo escuro (#600f6e) e verde neon (#147818)
"""
import queue
import re
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

try:
    import serial
    from serial.tools import list_ports
except ValueError:
    serial = None
    list_ports = None

APP_TITLE = ("💓 Monitor Serial BPM")
MAX_POINTS = 300
REFRESH_MS = 120
DEFAULT_BAUD = 115200
YMIN_BPM = 40
YMAX_BPM = 180
SMOOTH_WINDOW = 5

RE_BPM = re.compile(r"BPM\s*:\s*(\d+|--)", re.IGNORECASE)

def parse_line(line: str):
    mb = RE_BPM.search(line)
    if not mb:
        return None
    s = mb.group(1)
    if s == "--":
        return None
    try:
        return int(s)
    except:
        return None

def list_serial_ports():
    if list_ports is None:
        return []
    return [p.device for p in list_ports.comports()]

class SerialReader(threading.Thread):
    def __init__(self, ser, out_queue: queue.Queue, stop_event: threading.Event):
        super().__init__(daemon=True)
        self.ser = ser
        self.out_queue = out_queue
        self.stop_event = stop_event

    def run(self):
        try:
            while not self.stop_event.is_set():
                try:
                    raw = self.ser.readline()
                except Exception as e:
                    self.out_queue.put(f"__ERROR__ {e}")
                    break
                if not raw:
                    continue
                try:
                    txt = raw.decode(errors="ignore").strip()
                except Exception:
                    txt = ""
                if txt:
                    self.out_queue.put(txt)
        except Exception as e:
            self.out_queue.put(f"__ERROR__ {e}")

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1200x750")
        self.minsize(1100, 650)
        self.configure(bg="#1f1f2e")

        # Estado
        self.ser = None
        self.serial_thread = None
        self.queue = queue.Queue()
        self.stop_event = threading.Event()
        self.connected = False
        self.echo_console = tk.BooleanVar(value=True)
        self.echo_log = tk.BooleanVar(value=True)
        self.smooth_on = tk.BooleanVar(value=True)

        self.data_x = []
        self.data_bpm = []
        self.data_bpm_sm = []

        # Construção UI
        self._build_header()
        self._build_controls()
        self._build_cards()
        self._build_plot_and_log()

        self.refresh_ports()
        self.after(REFRESH_MS, self.update_loop)

    # ---------- HEADER ----------
    def _build_header(self):
        header = tk.Frame(self, bg="#1f1f2e", padx=20, pady=15)
        header.pack(fill="x")
        tk.Label(header, text=APP_TITLE, font=("Segoe UI Semibold", 26), fg="#ffffff", bg="#1f1f2e").pack(side="left")
        self.status = tk.Label(header, text="Desconectado", font=("Segoe UI", 12, "bold"), fg="#00ff6c", bg="#1f1f2e")
        self.status.pack(side="right")

    # ---------- CONTROLS ----------
    def _build_controls(self):
        controls = tk.Frame(self, bg="#1f1f2e", padx=20, pady=10)
        controls.pack(fill="x")

        tk.Label(controls, text="Porta:", font=("Segoe UI", 11, "bold"), fg="#147818", bg="#1f1f2e").grid(row=0, column=0, sticky="w")
        self.cmb_port = ttk.Combobox(controls, width=18, state="readonly")
        self.cmb_port.grid(row=0, column=1, padx=(5, 12))
        ttk.Button(controls, text="Atualizar", command=self.refresh_ports).grid(row=0, column=2, padx=(0,12))

        tk.Label(controls, text="Baud:", font=("Segoe UI", 11, "bold"), fg="#147818", bg="#1f1f2e").grid(row=0, column=3, sticky="w")
        self.cmb_baud = ttk.Combobox(controls, width=12, state="readonly", values=["9600","19200","38400","57600","115200"])
        self.cmb_baud.set(str(DEFAULT_BAUD))
        self.cmb_baud.grid(row=0, column=4, padx=(5,12))

        # Botões com hover effect
        def hover(btn, enter=True):
            if enter: btn.config(bg="#600f6e" if btn.cget("bg")=="#147818" else "#147818")
            else: btn.config(bg="#147818" if btn.cget("bg")=="#600f6e" else "#600f6e")

        self.btn_connect = tk.Button(controls, text="Conectar", command=self.connect_serial, bg="#147818", fg="white", font=("Segoe UI", 10, "bold"), relief="flat", activebackground="#600f6e")
        self.btn_connect.grid(row=0, column=5, padx=(5,5))
        self.btn_connect.bind("<Enter>", lambda e: hover(self.btn_connect))
        self.btn_connect.bind("<Leave>", lambda e: hover(self.btn_connect))

        self.btn_disconnect = tk.Button(controls, text="Desconectar", command=self.disconnect_serial, state="disabled", bg="#600f6e", fg="white", font=("Segoe UI", 10, "bold"), relief="flat", activebackground="#147818")
        self.btn_disconnect.grid(row=0, column=6, padx=(5,5))
        self.btn_disconnect.bind("<Enter>", lambda e: hover(self.btn_disconnect))
        self.btn_disconnect.bind("<Leave>", lambda e: hover(self.btn_disconnect))

        self.btn_clear = tk.Button(controls, text="Limpar gráfico", command=self.clear_graph, bg="#147818", fg="white", font=("Segoe UI", 10, "bold"), relief="flat", activebackground="#600f6e")
        self.btn_clear.grid(row=0,column=7,padx=(5,5))
        self.btn_clear.bind("<Enter>", lambda e: hover(self.btn_clear))
        self.btn_clear.bind("<Leave>", lambda e: hover(self.btn_clear))

        self.btn_help = tk.Button(controls, text="Como posicionar sensor?", command=self.show_sensor_guide, bg="#600f6e", fg="white", font=("Segoe UI", 10, "bold"), relief="flat", activebackground="#147818")
        self.btn_help.grid(row=0,column=8,padx=(5,0))
        self.btn_help.bind("<Enter>", lambda e: hover(self.btn_help))
        self.btn_help.bind("<Leave>", lambda e: hover(self.btn_help))

        # Checkbuttons estilo moderno
        style = ttk.Style()
        style.configure("TCheckbutton", foreground="white", background="#1f1f2e", font=("Segoe UI", 10, "bold"))
        ttk.Checkbutton(controls, text="Serial print no console", variable=self.echo_console, style="TCheckbutton").grid(row=1,column=0,columnspan=3,sticky="w", pady=(5,0))
        ttk.Checkbutton(controls, text="Mostrar LOG", variable=self.echo_log, style="TCheckbutton").grid(row=1,column=3,columnspan=2,sticky="w", pady=(5,0))
        ttk.Checkbutton(controls, text="Suavizar (média móvel)", variable=self.smooth_on, style="TCheckbutton").grid(row=1,column=5,columnspan=2,sticky="w", pady=(5,0))

    # ---------- CARDS ----------
    def _build_cards(self):
        cards_frame = tk.Frame(self, bg="#1f1f2e", padx=20, pady=10)
        cards_frame.pack(fill="x")

        card = tk.Frame(cards_frame, bg="#600f6e", bd=0, relief="flat")
        card.grid(row=0, column=0, padx=10, pady=5, sticky="nsew")
        card.configure(highlightbackground="#147818", highlightthickness=3)
        card.configure(borderwidth=2)

        tk.Label(card, text="Batimento (BPM)", font=("Segoe UI", 14, "bold"), fg="white", bg="#600f6e").pack(anchor="w", padx=16, pady=(8,2))
        self.lbl_bpm = tk.Label(card, text="--", font=("Segoe UI Semibold", 50), fg="#00ff6c", bg="#600f6e")
        self.lbl_bpm.pack(anchor="center", padx=12, pady=(0,12))

        cards_frame.grid_columnconfigure(0, weight=1)

    # ---------- GRÁFICO E LOG ----------
    def _build_plot_and_log(self):
        main = ttk.Panedwindow(self, orient="vertical")
        main.pack(fill="both", expand=True, padx=16, pady=(5,16))

        # Gráfico
        plot_frame = tk.Frame(main, bg="#1f1f2e")
        main.add(plot_frame, weight=3)
        self.fig_bpm = Figure(figsize=(10,4), dpi=100, facecolor="#1f1f2e")
        self.ax_bpm = self.fig_bpm.add_subplot(111)
        self.ax_bpm.set_facecolor("#2b2b3e")
        self.ax_bpm.set_title("BPM em Tempo Real", color="#ffffff", fontsize=16)
        self.ax_bpm.set_xlabel("Amostras", color="white")
        self.ax_bpm.set_ylabel("BPM", color="white")
        self.ax_bpm.tick_params(colors="white")
        self.ax_bpm.grid(True, linestyle="--", linewidth=0.7, alpha=0.6)
        # verde 00ff6c

        self.line_bpm_raw, = self.ax_bpm.plot([], [], linewidth=2.5, color="#aa13eb", label="BPM")
        self.line_bpm_sm, = self.ax_bpm.plot([], [], linewidth=3.5, color="#00ff6c", label="BPM (suavizado)")
        self.ax_bpm.legend(facecolor="#1f1f2e", edgecolor="#147818", labelcolor="white", fontsize=10)

        self.ax_bpm.set_ylim(YMIN_BPM,YMAX_BPM)
        self.ax_bpm.set_xlim(0, MAX_POINTS-1)

        self.canvas_bpm = FigureCanvasTkAgg(self.fig_bpm, master=plot_frame)
        self.canvas_bpm.get_tk_widget().pack(fill="both", expand=True)

        # LOG
        log_frame = tk.Frame(main, bg="#121212")
        self.txt_log = tk.Text(log_frame, height=10, wrap="none", bg="#121212", fg="#00ff6c", insertbackground="#147818", font=("Consolas",11))
        yscroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=yscroll.set)
        self.txt_log.pack(side="left", fill="both", expand=True)
        yscroll.pack(side="right", fill="y")
        main.add(log_frame, weight=1)

    # ---------- SERIAL ----------
    def refresh_ports(self):
        ports = list_serial_ports() if list_ports else []
        self.cmb_port["values"] = ports
        if ports and (not self.cmb_port.get() or self.cmb_port.get() not in ports):
            self.cmb_port.set(ports[0])

    def connect_serial(self):
        if self.connected:
            return
        if serial is None:
            messagebox.showerror("Erro","pyserial não encontrada. pip install pyserial")
            return
        port = self.cmb_port.get().strip()
        if not port:
            messagebox.showwarning("Atenção","Selecione uma porta serial.")
            return
        try:
            baud = int(self.cmb_baud.get())
        except:
            baud = DEFAULT_BAUD
        try:
            self.ser = serial.Serial(port, baudrate=baud, timeout=0.2)
            time.sleep(0.2)
            self.stop_event.clear()
            self.serial_thread = SerialReader(self.ser,self.queue,self.stop_event)
            self.serial_thread.start()
            self.connected=True
            self.status.config(text=f"Conectado em {port} @ {baud} bps")
            self.btn_connect.config(state="disabled")
            self.btn_disconnect.config(state="normal")
        except Exception as e:
            messagebox.showerror("Erro",f"Não foi possível abrir {port}:\n{e}")
            self.connected=False
            self.ser=None

    def disconnect_serial(self):
        if not self.connected: return
        try: self.stop_event.set(); self.serial_thread.join(timeout=1.0)
        except: pass
        try:
            if self.ser and self.ser.is_open: self.ser.close()
        except: pass
        self.ser=None
        self.connected=False
        self.status.config(text="Desconectado")
        self.btn_connect.config(state="normal")
        self.btn_disconnect.config(state="disabled")

    # ---------- GRÁFICO ----------
    def clear_graph(self):
        self.data_x.clear()
        self.data_bpm.clear()
        self.data_bpm_sm.clear()
        self.lbl_bpm.config(text="--")
        self.line_bpm_raw.set_data([],[])
        self.line_bpm_sm.set_data([],[])
        self.ax_bpm.set_ylim(YMIN_BPM,YMAX_BPM)
        self.ax_bpm.set_xlim(0,MAX_POINTS-1)
        self.canvas_bpm.draw_idle()

    def show_sensor_guide(self):
        win=tk.Toplevel(self)
        win.title("Como posicionar sensor")
        win.geometry("700x520"); win.transient(self); win.grab_set()
        txt=tk.Text(win,wrap="word",bg="#1f1f2e",fg="#00ff6c",font=("Consolas",11))
        txt.pack(fill="both",expand=True,padx=16,pady=16)
        guia=("Guia de posicionamento:\n\n"
              "1) Dedo: pressione suavemente.\n"
              "2) Orelha: clip no lóbulo.\n"
              "3) Evite luz direta.\n"
              "4) Dedo aquecido = melhor leitura.\n"
              "5) Arduino: cadência estável.\n"
              "6) Sinal bom: BPM estável e curva regular.\n")
        txt.insert("1.0",guia); txt.config(state="disabled")
        tk.Button(win,text="Fechar",command=win.destroy,bg="#147818",fg="white",font=("Segoe UI",10,"bold"),relief="flat",activebackground="#600f6e").pack(pady=(0,12))

    # ---------- AUX ----------
    def log_line(self,text:str):
        if self.echo_console.get():
            try: print(text,flush=True)
            except: pass
        if self.echo_log.get():
            try: self.txt_log.insert("end",text+"\n"); self.txt_log.see("end")
            except: pass

    def _append_sample(self,bpm_val):
        if not self.data_x: self.data_x.append(0)
        else: self.data_x.append(self.data_x[-1]+1)
        if bpm_val is None: self.data_bpm.append(self.data_bpm[-1] if self.data_bpm else None)
        else: self.data_bpm.append(bpm_val)
        if len(self.data_x)>MAX_POINTS:
            self.data_x=self.data_x[-MAX_POINTS:]; self.data_bpm=self.data_bpm[-MAX_POINTS:]
        self.data_bpm_sm=self._moving_average(self.data_bpm,max(1,SMOOTH_WINDOW)) if self.smooth_on.get() else self.data_bpm[:]

    @staticmethod
    def _moving_average(arr,w):
        if w<=1 or not arr: return arr[:]
        out=[]; s=0.0; q=[]
        for v in arr:
            if v is None: v=out[-1] if out else None
            if v is None: out.append(None); continue
            q.append(v); s+=v
            if len(q)>w: s-=q.pop(0)
            out.append(s/len(q))
        return out

    # ---------- LOOP ----------
    def update_loop(self):
        try:
            while True:
                line=self.queue.get_nowait()
                if isinstance(line,str) and line.startswith("__ERROR__"):
                    self.log_line(line)
                    messagebox.showerror("Erro de leitura", line.replace("__ERROR__ ",""))
                    self.disconnect_serial()
                    break
                self.log_line(line)
                bpm=parse_line(str(line))
                if bpm is not None: self.lbl_bpm.config(text=f"{bpm}")
                elif self.data_bpm: self.lbl_bpm.config(text=f"{self.data_bpm[-1]}")
                self._append_sample(bpm)
        except queue.Empty: pass
        if self.data_x:
            def _nanify(seq): return [float("nan") if v is None else float(v) for v in seq]
            x=list(range(len(self.data_x))); y_raw=_nanify(self.data_bpm); y_sm=_nanify(self.data_bpm_sm)
            self.line_bpm_raw.set_data(x,y_raw); self.line_bpm_sm.set_data(x,y_sm)
            self.ax_bpm.set_ylim(YMIN_BPM,YMAX_BPM); self.ax_bpm.set_xlim(0,MAX_POINTS-1)
            self.canvas_bpm.draw_idle()
        self.after(REFRESH_MS,self.update_loop)

    def on_close(self):
        try: self.disconnect_serial()
        finally: self.destroy()

def main():
    app=App()
    app.protocol("WM_DELETE_WINDOW",app.on_close)
    app.mainloop()

if __name__=="__main__":
    main()
