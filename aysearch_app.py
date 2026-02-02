import os
import sys
import asyncio
import subprocess
import threading
import queue
from pathlib import Path
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox
from tkinter import font as tkfont

APP_NAME = "AySearch"
IS_FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(sys.executable).parent if IS_FROZEN else Path(__file__).resolve().parent
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))


REQUIRED_ENV_KEYS = {"TG_API_ID", "TG_API_HASH"}


def _env_has_required_keys(path: Path) -> bool:
    if not path.exists():
        return False
    data = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, value = stripped.split("=", 1)
        data[name.strip()] = value.strip()
    return all(data.get(key) for key in REQUIRED_ENV_KEYS)


def resolve_env_file() -> Path:
    candidates = [APP_DIR / ".env", APP_DIR.parent / ".env"]
    for candidate in candidates:
        if _env_has_required_keys(candidate):
            return candidate
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return APP_DIR / ".env"


ENV_FILE = resolve_env_file()
SCRIPT_FILE = APP_DIR / "stream_and_send.py"
ICON_FILE = RESOURCE_DIR / "aysearch.ico"

ENV_FIELDS = [
    {"key": "TG_API_ID", "label": "Telegram API ID", "type": "text"},
    {"key": "TG_API_HASH", "label": "Telegram API Hash", "type": "text"},
    {"key": "TG_BOT_TOKEN", "label": "Bot Token", "type": "text"},
    {"key": "TG_TARGET_CHAT", "label": "Target Chat ID", "type": "text"},
    {"key": "USE_AI_FILTER", "label": "Use AI Filter", "type": "bool"},
    {"key": "PREDICT_THRESHOLD", "label": "AI Threshold", "type": "float", "min": 0.1, "max": 0.99, "step": 0.01},
    {"key": "VALID_PER_CHAT", "label": "Valid per Channel", "type": "int", "min": 1, "max": 1000},
    {"key": "DUPLICATE_WINDOW_DAYS", "label": "Duplicate Window (days)", "type": "int", "min": 1, "max": 60},
    {"key": "SEND_DELAY_SECONDS", "label": "Send Delay (s)", "type": "float", "min": 0.0, "max": 60.0, "step": 0.1},
    {"key": "MAX_MESSAGES_PER_CHAT", "label": "Max Messages per Channel", "type": "int", "min": 1, "max": 5000},
    {"key": "MAX_TOTAL_MESSAGES", "label": "Max Total Messages", "type": "int", "min": 0, "max": 50000},
    {"key": "INCLUDE_CHATS", "label": "Include Chats (comma)", "type": "text"},
    {"key": "EXCLUDE_CHATS", "label": "Exclude Chats (comma)", "type": "text"},
    {"key": "DOWNLOAD_MEDIA", "label": "Download Media", "type": "bool"},
    {"key": "DRY_RUN", "label": "Dry Run", "type": "bool"},
]


def load_env() -> dict:
    if not ENV_FILE.exists():
        return {}
    data = {}
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, value = stripped.split("=", 1)
        data[name.strip()] = value.strip()
    return data


def save_env(env_data: dict) -> None:
    existing_lines = []
    if ENV_FILE.exists():
        existing_lines = ENV_FILE.read_text(encoding="utf-8").splitlines()

    handled = set()
    output = []
    for line in existing_lines:
        if not line.strip() or line.strip().startswith("#") or "=" not in line:
            output.append(line)
            continue
        name, _ = line.split("=", 1)
        key = name.strip()
        if key in env_data:
            output.append(f"{key}={env_data[key]}")
            handled.add(key)
        else:
            output.append(line)

    for field in ENV_FIELDS:
        key = field["key"]
        if key not in handled:
            output.append(f"{key}={env_data.get(key, '')}")

    ENV_FILE.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")


def resolve_python() -> str:
    venv_python = APP_DIR / ".venv" / "Scripts" / "python.exe"
    if venv_python.exists():
        return str(venv_python)
    return sys.executable


def run_stream_script() -> int:
    os.environ["PYTHONIOENCODING"] = "utf-8"
    os.chdir(str(APP_DIR))
    from stream_and_send import stream_and_send

    asyncio.run(stream_and_send())
    return 0


class AySearchApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1200x760")
        self.configure(bg="#0F1115")
        if ICON_FILE.exists():
            try:
                self.iconbitmap(str(ICON_FILE))
            except Exception:
                pass

        self.env_data = load_env()
        self.process = None
        self.process_thread = None
        self.log_queue = queue.Queue()

        self._init_theme()
        self._build_ui()
        self._load_fields()
        self.after(200, self._poll_logs)

    def _init_theme(self):
        base_font = "Google Sans"
        try:
            if base_font not in tkfont.families(self):
                base_font = "Segoe UI"
        except Exception:
            base_font = "Segoe UI"

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("App.TFrame", background="#11141A")
        style.configure("Sidebar.TFrame", background="#0F1115")
        style.configure("Sidebar.TButton", background="#141824", foreground="#E5E7EB", padding=10)
        style.map("Sidebar.TButton", background=[("active", "#1A1F2B")])
        style.configure("Accent.TButton", background="#3B82F6", foreground="#FFFFFF", padding=10)
        style.map("Accent.TButton", background=[("active", "#2563EB")])
        style.configure("Secondary.TButton", background="#1F2430", foreground="#E5E7EB", padding=10)
        style.map("Secondary.TButton", background=[("active", "#252B38")])
        style.configure("App.TLabel", background="#11141A", foreground="#E5E7EB", font=(base_font, 10))
        style.configure("Title.TLabel", background="#0F1115", foreground="#E5E7EB", font=(base_font, 18, "bold"))
        style.configure("Subtitle.TLabel", background="#11141A", foreground="#9CA3AF", font=(base_font, 10))
        style.configure("Status.TLabel", background="#11141A", foreground="#9CA3AF", font=(base_font, 10))
        style.configure("Card.TFrame", background="#11141A")
        style.configure("App.TEntry", fieldbackground="#0F1218", foreground="#E5E7EB")

        self.option_add("*Font", (base_font, 10))

    def _build_ui(self):
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        sidebar = ttk.Frame(self, style="Sidebar.TFrame")
        sidebar.grid(row=0, column=0, sticky="ns")
        sidebar.grid_rowconfigure(4, weight=1)

        title = ttk.Label(sidebar, text="AySearch", style="Title.TLabel")
        title.grid(row=0, column=0, padx=16, pady=(20, 12), sticky="w")

        self.btn_dashboard = ttk.Button(sidebar, text="Dashboard", style="Sidebar.TButton", command=lambda: self._switch_page("dashboard"))
        self.btn_settings = ttk.Button(sidebar, text="Paramètres", style="Sidebar.TButton", command=lambda: self._switch_page("settings"))
        self.btn_console = ttk.Button(sidebar, text="Console", style="Sidebar.TButton", command=lambda: self._switch_page("console"))

        self.btn_dashboard.grid(row=1, column=0, padx=12, pady=6, sticky="ew")
        self.btn_settings.grid(row=2, column=0, padx=12, pady=6, sticky="ew")
        self.btn_console.grid(row=3, column=0, padx=12, pady=6, sticky="ew")

        content = ttk.Frame(self, style="App.TFrame")
        content.grid(row=0, column=1, sticky="nsew", padx=0, pady=0)
        content.grid_rowconfigure(1, weight=1)
        content.grid_columnconfigure(0, weight=1)

        top_bar = ttk.Frame(content, style="App.TFrame")
        top_bar.grid(row=0, column=0, sticky="ew", padx=24, pady=24)
        top_bar.grid_columnconfigure(1, weight=1)

        self.status_label = ttk.Label(top_bar, text="Idle", style="Status.TLabel")
        self.status_label.grid(row=0, column=0, sticky="w")

        self.btn_start = ttk.Button(top_bar, text="Lancer", style="Accent.TButton", command=self._start_process)
        self.btn_stop = ttk.Button(top_bar, text="Stop", style="Secondary.TButton", command=self._stop_process)
        self.btn_stop.state(["disabled"])
        self.btn_start.grid(row=0, column=2, padx=(0, 8))
        self.btn_stop.grid(row=0, column=3)

        self.page_container = ttk.Frame(content, style="App.TFrame")
        self.page_container.grid(row=1, column=0, sticky="nsew", padx=24, pady=(0, 24))
        self.page_container.grid_rowconfigure(0, weight=1)
        self.page_container.grid_columnconfigure(0, weight=1)

        self.pages = {
            "dashboard": self._build_dashboard(),
            "settings": self._build_settings(),
            "console": self._build_console(),
        }
        self._switch_page("dashboard")

    def _build_dashboard(self):
        frame = ttk.Frame(self.page_container, style="App.TFrame")
        frame.grid(row=0, column=0, sticky="nsew")
        frame.grid_columnconfigure(0, weight=1)

        card = ttk.Frame(frame, style="Card.TFrame")
        card.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        card.grid_columnconfigure(0, weight=1)

        headline = ttk.Label(card, text="Contrôle en temps réel", style="App.TLabel")
        subtitle = ttk.Label(card, text="Lancez le traitement IA, vérifiez l'état et ajustez vos réglages.", style="Subtitle.TLabel")
        headline.grid(row=0, column=0, padx=16, pady=(16, 4), sticky="w")
        subtitle.grid(row=1, column=0, padx=16, pady=(0, 12), sticky="w")

        btn_open = ttk.Button(card, text="Ouvrir dossier data", style="Secondary.TButton", command=self._open_data_folder)
        btn_open.grid(row=2, column=0, padx=16, pady=(0, 16), sticky="w")

        stats = ttk.Frame(frame, style="Card.TFrame")
        stats.grid(row=1, column=0, sticky="ew")
        stats.grid_columnconfigure(0, weight=1)

        self.stat_last_run = ttk.Label(stats, text="Dernier lancement: —", style="App.TLabel")
        self.stat_env_file = ttk.Label(stats, text=f"Fichier .env: {ENV_FILE}", style="App.TLabel")
        self.stat_script = ttk.Label(stats, text=f"Script: {SCRIPT_FILE}", style="App.TLabel")
        self.stat_last_run.grid(row=0, column=0, padx=16, pady=(16, 4), sticky="w")
        self.stat_env_file.grid(row=1, column=0, padx=16, pady=4, sticky="w")
        self.stat_script.grid(row=2, column=0, padx=16, pady=(4, 16), sticky="w")

        return frame

    def _build_settings(self):
        frame = ttk.Frame(self.page_container, style="App.TFrame")
        frame.grid(row=0, column=0, sticky="nsew")
        frame.grid_columnconfigure(1, weight=1)

        self.field_vars = {}
        row = 0
        for field in ENV_FIELDS:
            label = ttk.Label(frame, text=field["label"], style="App.TLabel")
            label.grid(row=row, column=0, sticky="w", padx=(0, 16), pady=6)

            if field["type"] == "bool":
                var = tk.BooleanVar(value=False)
                widget = ttk.Checkbutton(frame, variable=var)
            elif field["type"] == "int":
                var = tk.IntVar(value=0)
                widget = ttk.Spinbox(frame, from_=field.get("min", 0), to=field.get("max", 100000), textvariable=var, width=12)
            elif field["type"] == "float":
                var = tk.DoubleVar(value=0.0)
                widget = ttk.Spinbox(frame, from_=field.get("min", 0.0), to=field.get("max", 9999.0), increment=field.get("step", 0.1), textvariable=var, width=12)
            else:
                var = tk.StringVar(value="")
                widget = ttk.Entry(frame, textvariable=var, style="App.TEntry")

            widget.grid(row=row, column=1, sticky="ew", pady=6)
            self.field_vars[field["key"]] = (var, field)
            row += 1

        actions = ttk.Frame(frame, style="App.TFrame")
        actions.grid(row=row + 1, column=1, sticky="e", pady=12)
        btn_reload = ttk.Button(actions, text="Recharger", style="Secondary.TButton", command=self._load_fields)
        btn_save = ttk.Button(actions, text="Enregistrer", style="Accent.TButton", command=self._save_fields)
        btn_reload.grid(row=0, column=0, padx=6)
        btn_save.grid(row=0, column=1, padx=6)

        return frame

    def _build_console(self):
        frame = ttk.Frame(self.page_container, style="App.TFrame")
        frame.grid(row=0, column=0, sticky="nsew")
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)

        self.console = tk.Text(frame, bg="#0B0E13", fg="#E5E7EB", insertbackground="#E5E7EB", relief="flat")
        self.console.grid(row=0, column=0, sticky="nsew")

        actions = ttk.Frame(frame, style="App.TFrame")
        actions.grid(row=1, column=0, sticky="e", pady=8)
        btn_copy = ttk.Button(actions, text="Copier", style="Secondary.TButton", command=self._copy_console)
        btn_clear = ttk.Button(actions, text="Effacer", style="Secondary.TButton", command=self._clear_console)
        btn_copy.grid(row=0, column=0, padx=6)
        btn_clear.grid(row=0, column=1, padx=6)

        return frame

    def _switch_page(self, page_key: str):
        for key, frame in self.pages.items():
            if key == page_key:
                frame.tkraise()

    def _load_fields(self):
        self.env_data = load_env()
        for key, (var, field) in self.field_vars.items():
            value = self.env_data.get(key, "")
            if field["type"] == "bool":
                var.set(value.lower() in {"1", "true", "yes"})
            elif field["type"] == "int":
                var.set(int(value) if value.isdigit() else 0)
            elif field["type"] == "float":
                try:
                    var.set(float(value))
                except ValueError:
                    var.set(0.0)
            else:
                var.set(value)

    def _save_fields(self):
        for key, (var, field) in self.field_vars.items():
            if field["type"] == "bool":
                self.env_data[key] = "true" if var.get() else "false"
            elif field["type"] == "int":
                self.env_data[key] = str(var.get())
            elif field["type"] == "float":
                self.env_data[key] = f"{float(var.get()):.2f}"
            else:
                self.env_data[key] = str(var.get()).strip()

        save_env(self.env_data)
        self._append_console("Paramètres enregistrés dans .env")

    def _append_console(self, text: str):
        if text:
            self.console.insert("end", text.rstrip() + "\n")
            self.console.see("end")

    def _start_process(self):
        if self.process:
            return
        if not IS_FROZEN and not SCRIPT_FILE.exists():
            messagebox.showerror("Erreur", f"Script introuvable: {SCRIPT_FILE}")
            return

        self._save_fields()

        env = os.environ.copy()
        for key, value in self.env_data.items():
            if value:
                env[key] = value

        if IS_FROZEN:
            cmd = [sys.executable, "--run-script"]
        else:
            cmd = [resolve_python(), str(SCRIPT_FILE)]

        self.process = subprocess.Popen(
            cmd,
            cwd=str(APP_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

        self.status_label.config(text="Running")
        self.btn_start.state(["disabled"])
        self.btn_stop.state(["!disabled"])
        self._append_console("Lancement du script...")

        self.process_thread = threading.Thread(target=self._read_process_output, daemon=True)
        self.process_thread.start()

    def _read_process_output(self):
        if not self.process or not self.process.stdout:
            return
        for line in self.process.stdout:
            self.log_queue.put(line)
        self.log_queue.put("__PROCESS_DONE__")

    def _poll_logs(self):
        try:
            while True:
                line = self.log_queue.get_nowait()
                if line == "__PROCESS_DONE__":
                    self._on_process_finished()
                    break
                timestamp = datetime.now().strftime("%H:%M:%S")
                self._append_console(f"[{timestamp}] {line}")
        except queue.Empty:
            pass
        self.after(200, self._poll_logs)

    def _stop_process(self):
        if not self.process:
            return
        self._append_console("Arrêt demandé...")
        self.process.terminate()

    def _on_process_finished(self):
        self._append_console("Process terminé.")
        self.status_label.config(text="Idle")
        self.btn_start.state(["!disabled"])
        self.btn_stop.state(["disabled"])
        self.process = None
        self.stat_last_run.config(text="Dernier lancement: " + datetime.now().strftime("%d/%m/%Y %H:%M"))

    def _open_data_folder(self):
        data_dir = APP_DIR / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(str(data_dir))

    def _copy_console(self):
        self.clipboard_clear()
        self.clipboard_append(self.console.get("1.0", "end"))

    def _clear_console(self):
        self.console.delete("1.0", "end")


def main():
    if "--run-script" in sys.argv:
        sys.exit(run_stream_script())

    app = AySearchApp()
    app.mainloop()


if __name__ == "__main__":
    main()
