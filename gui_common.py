"""
Shared GUI building blocks (CustomTkinter): window shell with a sidebar, tool pages that run
work in background threads with a live log, History and Settings pages, language/theme switch.
"""
import io
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk

import db as dbmod
import i18n
from i18n import _

MONO = ("Consolas", 12) if sys.platform == "win32" else ("Menlo", 12) if sys.platform == "darwin" else ("DejaVu Sans Mono", 11)


# ---------------------------------------------------------------- output routing
class Router(io.TextIOBase):
    """Sends print() of each worker thread to its own page log."""

    def __init__(self, orig):
        self.orig, self.map = orig, {}

    def register(self, q):
        self.map[threading.get_ident()] = q

    def unregister(self):
        self.map.pop(threading.get_ident(), None)

    def write(self, s):
        q = self.map.get(threading.get_ident())
        if q is not None:
            q.put(s)
        elif self.orig is not None:  # None in a windowed EXE
            try:
                self.orig.write(s)
            except Exception:
                pass
        return len(s)

    def flush(self):
        if self.orig is not None:
            try:
                self.orig.flush()
            except Exception:
                pass


ROUTER = Router(sys.stdout)


def resource(name: str) -> Path:
    """Path to a bundled file, both from source and inside a PyInstaller EXE."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return base / name


def open_path(p):
    p = str(p)
    try:
        if sys.platform == "win32":
            os.startfile(p)  # noqa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", p])
        else:
            subprocess.Popen(["xdg-open", p])
    except Exception as e:
        messagebox.showerror("Error", str(e))



# ---------------------------------------------------------------- look & feel
# Night-blue design to match the app icons; every app has its own accent colour.
NAVY = {"bg": "#0a1024", "panel": "#111a37", "panel2": "#172349", "field": "#0d1531", "border": "#27345f",
        "text": "#e7ecff", "muted": "#8e9bc6", "row": "#0e1734", "row_alt": "#121c3d"}
LIGHT = {"bg": "#eef1f8", "panel": "#e2e7f3", "panel2": "#d6ddee", "field": "#ffffff", "border": "#c2cadf",
         "text": "#18203a", "muted": "#5d6888", "row": "#ffffff", "row_alt": "#f2f5fb"}
SECONDARY = ["#6a7698", "#26335f"]        # lists: tint_dark_palette() adjusts them in place
SECONDARY_HOVER = ["#5a6688", "#31417a"]
DANGER = ("#d64550", "#c23b47")
DANGER_HOVER = ("#bd3842", "#a8323c")
MUTED = (LIGHT["muted"], NAVY["muted"])
NAV_SELECTED = ("#cfd8ef", "#1c2a5e")
NAV_HOVER = ("#dbe2f2", "#16224d")
ACCENT = ["#3b8ed0", "#2f75b0", "#ffffff"]  # replaced by apply_theme()


NAVY_DEFAULT = dict(NAVY)


def mix(c1, c2, t):
    """Blend two '#rrggbb' colours: t=0 -> c1, t=1 -> c2."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return hex_color([round(x + (y - x) * t) for x, y in zip(a, b)])


def tint_dark_palette(avg):
    """Cards, menu and tables of the dark theme take the hue of the app's background picture."""
    NAVY.update(NAVY_DEFAULT)
    SECONDARY[1], SECONDARY_HOVER[1] = "#26335f", "#31417a"
    if not avg:
        return
    panel = mix(mix(avg, NAVY_DEFAULT["panel"], 0.45), "#000000", 0.15)
    NAVY.update(panel=panel, panel2=mix(panel, "#ffffff", 0.07), field=mix(panel, "#000000", 0.30),
                border=mix(panel, "#ffffff", 0.16), row=mix(panel, "#000000", 0.22),
                row_alt=mix(panel, "#000000", 0.12), bg=mix(avg, "#000000", 0.25))
    SECONDARY[1] = mix(panel, "#ffffff", 0.14)
    SECONDARY_HOVER[1] = mix(panel, "#ffffff", 0.22)


def load_background():
    """(picture, average colour) of background.png next to the program, or (None, None)."""
    try:
        from PIL import Image
        if resource("background.png").exists():
            src = Image.open(resource("background.png")).convert("RGB")
            return src, hex_color(src.resize((1, 1), Image.LANCZOS).getpixel((0, 0)))
    except Exception as e:
        print(f"background: {e}")
    return None, None


def apply_theme(accent=("#3b8ed0", "#2f75b0", "#ffffff")):
    """Fill CustomTkinter's theme with the app's colours. Call before any widget is created."""
    a, hover, on_accent = accent
    ACCENT[:] = [a, hover, on_accent]
    L, D = LIGHT, NAVY
    pair = lambda key: [L[key], D[key]]
    t = ctk.ThemeManager.theme

    def put(widget, **vals):
        for k, v in vals.items():
            if k in t.get(widget, {}):
                t[widget][k] = v
    put("CTk", fg_color=pair("bg"))
    put("CTkToplevel", fg_color=pair("bg"))
    put("CTkFrame", fg_color=pair("panel"), top_fg_color=pair("panel2"), border_color=pair("border"))
    put("CTkScrollableFrame", label_fg_color=pair("panel2"))
    put("CTkButton", fg_color=[a, a], hover_color=[hover, hover], text_color=[on_accent, on_accent],
        border_color=pair("border"), corner_radius=8)
    put("CTkLabel", text_color=pair("text"))
    put("CTkEntry", fg_color=pair("field"), border_color=pair("border"), text_color=pair("text"),
        placeholder_text_color=pair("muted"), corner_radius=8)
    for w in ("CTkCheckBox", "CTkRadioButton"):
        put(w, fg_color=[a, a], hover_color=[hover, hover], border_color=["#8a95b3", "#4a5a8f"],
            checkmark_color=[on_accent, on_accent], text_color=pair("text"))
    put("CTkSwitch", progress_color=[a, a], button_color=["#ffffff", "#e7ecff"], fg_color=pair("border"))
    put("CTkSlider", fg_color=pair("border"), progress_color=[a, a], button_color=[a, a],
        button_hover_color=[hover, hover])
    put("CTkProgressBar", fg_color=pair("border"), progress_color=[a, a])
    put("CTkSegmentedButton", fg_color=pair("panel2"), selected_color=[a, a], selected_hover_color=[hover, hover],
        unselected_color=pair("panel2"), unselected_hover_color=["#c4cde4", "#22306a"], text_color=pair("text"))
    put("CTkOptionMenu", fg_color=[a, a], button_color=[hover, hover], button_hover_color=[hover, hover],
        text_color=[on_accent, on_accent])
    put("CTkComboBox", fg_color=pair("field"), border_color=pair("border"), button_color=pair("border"),
        button_hover_color=[a, a], text_color=pair("text"))
    put("CTkScrollbar", button_color=["#b5bfd8", "#2a3769"], button_hover_color=["#97a3c3", "#3a4a8e"])
    put("CTkTextbox", fg_color=pair("field"), border_color=pair("border"), text_color=pair("text"),
        scrollbar_button_color=["#b5bfd8", "#2a3769"], scrollbar_button_hover_color=["#97a3c3", "#3a4a8e"])
    put("DropdownMenu", fg_color=pair("panel"), hover_color=pair("panel2"), text_color=pair("text"))


def style_tree():
    c = NAVY if ctk.get_appearance_mode() == "Dark" else LIGHT
    st = ttk.Style()
    st.theme_use("default")
    st.configure("Treeview", background=c["row"], fieldbackground=c["row"], foreground=c["text"], rowheight=27,
                 borderwidth=0, font=("", 10))
    st.map("Treeview", background=[("selected", ACCENT[0])], foreground=[("selected", ACCENT[2])])
    st.configure("Treeview.Heading", background=c["panel2"], foreground=c["text"], relief="flat",
                 font=("", 10, "bold"), padding=(6, 5))
    st.map("Treeview.Heading", background=[("active", c["border"])])



# ---------------------------------------------------------------- background picture ("glass")
def nine_slice(src, width, height, corner=0.40):
    """
    Scales the background to any window size without distorting the drawings in its corners:
    corners keep their proportions, only the smooth middle parts are stretched.
    """
    from PIL import Image
    w, h = src.size
    c = int(min(w, h) * corner)
    k = min(1.3, max(0.8, height / h * 0.75))     # corners close to their drawn size
    tc = max(1, min(int(c * k), width // 2, height // 2))
    out = Image.new("RGB", (width, height))
    sx = [0, c, w - c, w]
    tx = [0, tc, width - tc, width]
    sy = [0, c, h - c, h]
    ty = [0, tc, height - tc, height]
    for i in range(3):
        for j in range(3):
            box = (sx[i], sy[j], sx[i + 1], sy[j + 1])
            size = (tx[i + 1] - tx[i], ty[j + 1] - ty[j])
            if size[0] > 0 and size[1] > 0:
                out.paste(src.crop(box).resize(size, Image.LANCZOS), (tx[i], ty[j]))
    return out


def hex_color(rgb):
    return "#%02x%02x%02x" % tuple(rgb[:3])


class Glass(tk.Canvas):
    """
    A container that shows the part of the window background that lies behind it.
    Tk has no real transparency; this is the usual way to get the same look.
    """

    def __init__(self, master, app, **kw):
        super().__init__(master, highlightthickness=0, bd=0, bg=app.glass_base_color(), **kw)
        self.app = app
        self._photo = None
        self._pending = None
        app.glass.append(self)
        self.bind("<Configure>", lambda e: self.schedule(), add="+")

    def schedule(self, delay=20):
        if self._pending is None:
            try:
                self._pending = self.after(delay, self.redraw)
            except tk.TclError:
                pass

    def redraw(self):
        self._pending = None
        try:
            if not self.winfo_ismapped():
                return
            bg = self.app.bg_image
            w, h = self.winfo_width(), self.winfo_height()
            if bg is None:
                self.delete("bg")
                self.configure(bg=self.app.glass_base_color())
            elif w > 1 and h > 1:
                x = self.winfo_rootx() - self.app.body.winfo_rootx()
                y = self.winfo_rooty() - self.app.body.winfo_rooty()
                if x < 0 or y < 0 or x + w > bg.width + 2 or y + h > bg.height + 2:
                    return  # window is being resized: a new background is on its way
                from PIL import ImageTk
                self._photo = ImageTk.PhotoImage(bg.crop((x, y, x + w, y + h)))
                if self.find_withtag("bg"):
                    self.itemconfigure("bg", image=self._photo)
                else:
                    self.create_image(0, 0, anchor="nw", image=self._photo, tags="bg")
                self.tag_lower("bg")
            self.after_redraw()
        except tk.TclError:  # destroyed meanwhile
            if self in self.app.glass:
                self.app.glass.remove(self)

    def after_redraw(self):
        pass


class GlassText(Glass):
    """Hint text drawn straight onto the background (wraps to the available width)."""

    def __init__(self, master, app, text, **kw):
        super().__init__(master, app, height=20, **kw)
        self.text = text

    def after_redraw(self):
        dark = ctk.get_appearance_mode() == "Dark"
        w = max(100, self.winfo_width() - 4)
        self.delete("txt")
        self.create_text(2, 3, anchor="nw", text=self.text, width=w, tags="txt",
                         fill=NAVY["muted"] if dark else LIGHT["muted"], font=ui_font(12, widget=self))
        box = self.bbox("txt")
        if box:
            need = box[3] + 4
            if abs(need - self.winfo_height()) > 2:
                self.configure(height=need)


def ui_font(px, weight="normal", widget=None):
    """The interface font as a plain Tk font (for text drawn on a canvas), scaled for the screen."""
    fonts = ctk.ThemeManager.theme.get("CTkFont", {})
    key = "Windows" if sys.platform == "win32" else "macOS" if sys.platform == "darwin" else "Linux"
    family = fonts.get(key, {}).get("family", "TkDefaultFont")
    try:
        scale = ctk.ScalingTracker.get_widget_scaling(widget) if widget is not None else 1
    except Exception:
        scale = 1
    return (family, -int(px * scale), weight)


# ---------------------------------------------------------------- base page
class ToolPage(Glass):
    nav_key = ""
    has_log = True

    def __init__(self, master, app):
        super().__init__(master, app)
        self.out_q, self.ui_q = queue.Queue(), queue.Queue()
        self.thread = None
        self.last_line = ""
        self.grid_columnconfigure(0, weight=1)
        sc = self._scaling()
        self.grid_rowconfigure(0, minsize=int(62 * sc))  # page title is drawn on the background
        self.title_text = _(f"gui.{self.nav_key}")
        self.form = ctk.CTkFrame(self)
        self.form.grid(row=1, column=0, sticky="ew", padx=26, pady=6)
        self.form.grid_columnconfigure(1, weight=1)
        self.buttons = Glass(self, app)
        self.buttons.grid(row=2, column=0, sticky="ew", padx=26, pady=8)
        # table (if any) on top, log below; the grip bar between them can be dragged with the mouse
        self.body = Glass(self, app)
        self.body.grid(row=3, column=0, sticky="nsew", padx=26, pady=(0, 18))
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(2, weight=1)  # until a table is added the log takes the space
        self.extra = Glass(self.body, app)
        self.extra.grid_columnconfigure(0, weight=1)
        self.extra.grid_rowconfigure(0, weight=1)
        self.grip = None
        con = Glass(self.body, app)
        con.grid(row=2, column=0, sticky="nsew")
        con.grid_columnconfigure(0, weight=1)
        con.grid_rowconfigure(0, weight=1)
        self.console = ctk.CTkTextbox(con, font=MONO, wrap="word", height=170)
        self.console.grid(row=0, column=0, sticky="nsew")
        ctk.CTkButton(con, text=_("gui.clear_log"), width=90, height=24, fg_color=SECONDARY, hover_color=SECONDARY_HOVER,
                      command=lambda: self.console.delete("1.0", "end")).grid(row=1, column=0, sticky="e", pady=(4, 0))
        self.con_frame = con
        self.log_visible = True
        self.grid_rowconfigure(3, weight=1)
        self._row = 0
        self.build()
        self.after(100, self._poll)

    def build(self):
        pass

    def after_redraw(self):
        dark = ctk.get_appearance_mode() == "Dark"
        sc = self._scaling()
        self.delete("title")
        self.create_text(int(28 * sc), int(18 * sc), anchor="nw", text=self.title_text, tags="title",
                         fill=NAVY["text"] if dark else LIGHT["text"], font=ui_font(24, "bold", widget=self))

    def glass_text(self, parent, text):
        return GlassText(parent, self.app, text)

    # --- form helpers
    def label(self, text, row):
        ctk.CTkLabel(self.form, text=text, anchor="w").grid(row=row, column=0, sticky="w", padx=(12, 8), pady=5)

    def next_row(self):
        self._row += 1
        return self._row - 1

    def path_row(self, text, kind="dir", save_ext=None, value=""):
        r = self.next_row()
        self.label(text, r)
        var = tk.StringVar(value=value)
        ctk.CTkEntry(self.form, textvariable=var).grid(row=r, column=1, sticky="ew", pady=5)

        def browse():
            if kind == "dir":
                p = filedialog.askdirectory(parent=self)
            else:
                p = filedialog.asksaveasfilename(parent=self, defaultextension=save_ext,
                                                 filetypes=[(save_ext, f"*{save_ext}")])
            if p:
                var.set(p)
        ctk.CTkButton(self.form, text=_("gui.browse"), width=90, command=browse).grid(row=r, column=2, padx=12, pady=5)
        return var

    def entry_row(self, text, value="", width=None, hint=None):
        r = self.next_row()
        self.label(text, r)
        var = tk.StringVar(value=value)
        e = ctk.CTkEntry(self.form, textvariable=var, placeholder_text=hint or "")
        if width:
            e.configure(width=width)
        e.grid(row=r, column=1, sticky="w" if width else "ew", pady=5)
        return var

    @staticmethod
    def auto_wrap(label, margin=40):
        """
        Long hint texts wrap at the width of the area they are in instead of being cut off.
        The width is taken from the parent (not the label itself, whose size changes with the wrapping),
        and only real changes are applied, so resizing can never loop.
        """
        parent = label.master
        state = {"w": None}

        def fit(_event=None):
            w = parent.winfo_width() - max(0, label.winfo_x())  # the label may start in a later column
            if w < 50 or (state["w"] is not None and abs(w - state["w"]) < 8):
                return
            state["w"] = w
            scale = ctk.ScalingTracker.get_widget_scaling(label) or 1
            label.configure(wraplength=max(200, int((w - margin) / scale)))
        parent.bind("<Configure>", fit, add="+")
        label.after(200, fit)
        return label

    def hint_row(self, text):
        lbl = ctk.CTkLabel(self.form, text=text, text_color=MUTED, anchor="w", justify="left", wraplength=640)
        lbl.grid(row=self.next_row(), column=1, columnspan=2, sticky="ew", pady=(0, 4))
        self.auto_wrap(lbl)

    def options_row(self, text, options: dict, default):
        """options: {internal_value: shown_text} -> function returning the chosen internal value"""
        r = self.next_row()
        self.label(text, r)
        rev = {v: k for k, v in options.items()}
        var = tk.StringVar(value=options[default])
        ctk.CTkSegmentedButton(self.form, values=list(options.values()), variable=var).grid(row=r, column=1, sticky="w", pady=5)
        return lambda: rev[var.get()]

    def checks_row(self, items):
        """items: [(text, default)] -> list of BooleanVar"""
        r = self.next_row()
        f = ctk.CTkFrame(self.form, fg_color="transparent")
        f.grid(row=r, column=1, columnspan=2, sticky="w", pady=5)
        out = []
        for text, default in items:
            v = tk.BooleanVar(value=default)
            ctk.CTkCheckBox(f, text=text, variable=v).pack(side="left", padx=(0, 18))
            out.append(v)
        return out

    def files_row(self, filetypes=None):
        """Box with a file list + Add files / Add folder / Clear buttons. Returns the list (live)."""
        r = self.next_row()
        self.label(_("gui.files"), r)
        box = ctk.CTkTextbox(self.form, height=75)
        box.grid(row=r, column=1, sticky="ew", pady=5)
        bf = ctk.CTkFrame(self.form, fg_color="transparent")
        bf.grid(row=r, column=2, padx=12)
        files = []

        def refresh():
            box.delete("1.0", "end")
            box.insert("1.0", "\n".join(files))
            self.on_files_changed(files)

        def add_files():
            kw = {"filetypes": filetypes} if filetypes else {}
            files.extend(p for p in filedialog.askopenfilenames(parent=self, **kw) if p not in files)
            refresh()

        def add_folder():
            p = filedialog.askdirectory(parent=self)
            if p and p not in files:
                files.append(p)
                refresh()

        def clear():
            files.clear()
            refresh()
        self.refresh_files = refresh
        ctk.CTkButton(bf, text=_("gui.add_files"), width=120, command=add_files).pack(pady=2)
        ctk.CTkButton(bf, text=_("gui.add_folder"), width=120, command=add_folder).pack(pady=2)
        ctk.CTkButton(bf, text=_("gui.clear"), width=120, fg_color=SECONDARY, hover_color=SECONDARY_HOVER, command=clear).pack(pady=2)
        return files

    def on_files_changed(self, files):
        pass

    def button(self, text, cmd, color=None, side="left"):
        """color: None (accent), "secondary" or "danger" """
        b = ctk.CTkButton(self.buttons, text=text, command=cmd, width=140, height=34)
        if color in ("gray40", "secondary"):
            b.configure(fg_color=SECONDARY, hover_color=SECONDARY_HOVER, text_color="#ffffff")
        elif color in ("#b33a3a", "danger"):
            b.configure(fg_color=DANGER, hover_color=DANGER_HOVER, text_color="#ffffff")
        b.pack(side=side, padx=(0, 10))
        return b

    # --- table / log split
    LOG_MIN, TABLE_MIN = 60, 120

    def _scaling(self):
        try:
            return ctk.ScalingTracker.get_widget_scaling(self)
        except Exception:
            return 1.0

    def _setup_split(self):
        """Table gets all spare space; the log has a height the user can change with the grip bar."""
        self.extra.grid(row=0, column=0, sticky="nsew")
        self.body.grid_rowconfigure(0, weight=1)
        self.body.grid_rowconfigure(2, weight=0)
        self.grip = ctk.CTkFrame(self.body, height=22, corner_radius=6, cursor="sb_v_double_arrow",
                                 fg_color=(LIGHT["panel2"], NAVY["panel2"]))
        self.grip.grid(row=1, column=0, sticky="ew", pady=4)
        self.grip.grid_propagate(False)
        dots = ctk.CTkLabel(self.grip, text="• • • • •", height=12, font=ctk.CTkFont(size=9),
                            text_color=MUTED, cursor="sb_v_double_arrow")
        dots.place(relx=0.5, rely=0.5, anchor="center")
        for w in (self.grip, dots):
            w.bind("<ButtonPress-1>", self._grip_press)
            w.bind("<B1-Motion>", self._grip_drag)
            w.bind("<ButtonRelease-1>", self._grip_release)
            w.bind("<Double-Button-1>", lambda e: self.toggle_log())
            w.bind("<Enter>", lambda e: self.grip.configure(fg_color=ACCENT[0]))
            w.bind("<Leave>", lambda e: self.grip.configure(fg_color=(LIGHT["panel2"], NAVY["panel2"])))
        self.con_frame.grid_propagate(False)
        try:
            h = int(self.app.db.get(f"log_h_{self.nav_key}", "170"))
        except ValueError:
            h = 170
        self.set_log_height(h)
        # show/hide the log: a small button at the right end of the grip bar (stays visible when the log is hidden)
        self.b_log = ctk.CTkButton(self.grip, text=_("gui.log_hide") + " ▾", width=10, height=18, corner_radius=5,
                                   font=ctk.CTkFont(size=11), fg_color="transparent", hover_color=ACCENT[1],
                                   text_color=MUTED, command=self.toggle_log)
        self.b_log.place(relx=1.0, rely=0.5, anchor="e", x=-6)
        if self.app.db.get(f"log_hidden_{self.nav_key}") == "1":
            self.toggle_log()

    def set_log_height(self, h):
        h = max(self.LOG_MIN, int(h))
        self.con_frame.configure(height=int(h * self._scaling()))  # a canvas takes screen pixels
        self.log_h = h

    def _grip_press(self, e):
        self._drag = (e.y_root, self.log_h)

    def _grip_drag(self, e):
        start_y, start_h = self._drag
        total = self.body.winfo_height() / self._scaling()
        new_h = start_h - (e.y_root - start_y) / self._scaling()
        self.set_log_height(min(new_h, max(self.LOG_MIN, total - self.TABLE_MIN - 30)))

    def _grip_release(self, e):
        self.app.db.set(f"log_h_{self.nav_key}", str(int(self.log_h)))

    def toggle_log(self):
        self.log_visible = not self.log_visible
        if self.log_visible:
            self.con_frame.grid()
        else:
            self.con_frame.grid_remove()
        if hasattr(self, "b_log"):
            self.b_log.configure(text=_("gui.log_hide") + " ▾" if self.log_visible else _("gui.log_show") + " ▴")
        self.app.db.set(f"log_hidden_{self.nav_key}", "0" if self.log_visible else "1")

    def make_tree(self, cols: dict, height=8):
        """cols: {id: (title, width)}. Click a column title to sort; drag the grip bar to resize."""
        self._setup_split()
        f = ctk.CTkFrame(self.extra)
        f.grid(row=0, column=0, sticky="nsew", pady=(0, 4))
        f.grid_columnconfigure(0, weight=1)
        f.grid_rowconfigure(0, weight=1)
        tree = ttk.Treeview(f, columns=list(cols), show="headings", height=height)
        for c, (title, w) in cols.items():
            tree.heading(c, text=title, command=lambda c=c: self.sort_tree(tree, c))
            tree.column(c, width=w, anchor="w", stretch=True)
        tree._titles = {c: t for c, (t, _w) in cols.items()}
        tree._sort = (None, False)
        sb = ctk.CTkScrollbar(f, command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.grid(row=0, column=0, sticky="nsew", padx=2, pady=2)
        sb.grid(row=0, column=1, sticky="ns")
        return tree

    @staticmethod
    def sort_key(value):
        import ipaddress
        v = str(value).strip()
        try:
            return (0, int(ipaddress.ip_address(v)), "")
        except ValueError:
            pass
        num = v.replace(" ms", "").replace("\u00a0", "").replace(" ", "").replace(",", ".")
        try:
            return (1, float(num), "")
        except ValueError:
            return (3, 0, "") if v in ("", "—") else (2, 0, v.lower())

    def sort_tree(self, tree, col):
        last, desc = tree._sort
        desc = not desc if last == col else False
        rows = [(self.sort_key(tree.set(i, col)), i) for i in tree.get_children("")]
        rows.sort(key=lambda r: r[0], reverse=desc)
        empty = [r for r in rows if r[0][0] == 3]  # empty cells always at the bottom
        for n, (_k, i) in enumerate([r for r in rows if r[0][0] != 3] + empty):
            tree.move(i, "", n)
        tree._sort = (col, desc)
        for c, t in tree._titles.items():
            tree.heading(c, text=t + ((" ▼" if desc else " ▲") if c == col else ""))

    def resort(self, tree):
        """Keep the user's sort order after the table is refilled."""
        col, desc = tree._sort
        if col:
            tree._sort = (col, not desc)
            self.sort_tree(tree, col)

    # --- running work in the background
    def busy(self):
        return self.thread is not None and self.thread.is_alive()

    def write(self, text):
        self.console.insert("end", text)
        self.console.see("end")

    def call_ui(self, fn, *args):
        self.ui_q.put(lambda: fn(*args))

    def run(self, fn, action, done=None):
        if self.busy():
            return messagebox.showinfo(self.app.app_name, _("gui.busy"), parent=self)
        self.write(f"\n▶ {action}  [{datetime.now():%H:%M:%S}]\n")
        self.last_line = ""

        def target():
            ROUTER.register(self.out_q)
            status, result = "ok", None
            try:
                result = fn()
            except SystemExit as e:
                if e.code not in (None, 0):
                    status = "error"
                    print(e.code)
            except Exception as e:
                status = "error"
                print(f"✗ {e}")
                print(traceback.format_exc(limit=3))
            finally:
                ROUTER.unregister()
            self.ui_q.put(lambda: self._finish(action, status, result, done))

        self.thread = threading.Thread(target=target, daemon=True)
        self.thread.start()
        self.on_busy(True)

    def _finish(self, action, status, result, done):
        self.write(("✓ " + _("gui.done") if status == "ok" else "✗ " + _("gui.error")) + "\n")
        self.app.db.add_history(_(f"gui.{self.nav_key}"), action, status, self.last_line)
        self.on_busy(False)
        if done and status == "ok":
            done(result)

    def on_busy(self, busy):
        pass

    def stop(self):
        pass

    def _poll(self):
        chunks = []
        try:
            while True:
                chunks.append(self.out_q.get_nowait())
        except queue.Empty:
            pass
        if chunks:
            text = "".join(chunks)
            self.write(text)
            lines = [ln for ln in text.splitlines() if ln.strip()]
            if lines:
                self.last_line = lines[-1].strip()
        try:
            while True:
                self.ui_q.get_nowait()()
        except queue.Empty:
            pass
        self.after(120, self._poll)

    def error(self, text):
        messagebox.showerror(self.app.app_name, text, parent=self)

    def info(self, text):
        messagebox.showinfo(self.app.app_name, text, parent=self)

    def ask(self, text):
        return messagebox.askyesno(self.app.app_name, text, parent=self)

    def need_dir(self, path):
        if not path or not Path(path).expanduser().is_dir():
            self.error(_("gui.need_folder"))
            return False
        return True

    def on_show(self):
        pass


# ---------------------------------------------------------------- history
class HistoryPage(ToolPage):
    nav_key = "nav_history"

    def build(self):
        self.form.grid_remove()
        self.button(_("gui.refresh"), self.refresh)
        self.button(_("gui.clear_history"), self.clear, color="danger")
        self.tree = self.make_tree({"ts": (_("gui.h_time"), 150), "tool": (_("gui.h_tool"), 150),
                                    "action": (_("gui.h_action"), 170), "status": (_("gui.status"), 70),
                                    "details": (_("gui.h_details"), 420)}, height=16)
        self.con_frame.grid_remove()  # history has no log: the table takes everything
        self.grip.grid_remove()
        self.b_log.place_forget()

    def on_show(self):
        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for h in self.app.db.history():
            self.tree.insert("", "end", values=(h["ts"], h["tool"], h["action"],
                                                "✓" if h["status"] == "ok" else "✗", h["details"]))
        self.resort(self.tree)

    def clear(self):
        if self.ask(_("gui.confirm_clear")):
            self.app.db.clear_history()
            self.refresh()


# ---------------------------------------------------------------- settings
class SettingsPage(ToolPage):
    nav_key = "nav_settings"

    def build(self):
        r = self.next_row()
        self.label(_("gui.language"), r)
        self.lang = ctk.CTkOptionMenu(self.form, values=list(i18n.LANG_NAMES.values()), command=self.change_lang)
        self.lang.set(i18n.LANG_NAMES[i18n.get_lang()])
        self.lang.grid(row=r, column=1, sticky="w", pady=6)
        r = self.next_row()
        self.label(_("gui.theme"), r)
        self.themes = {"system": _("gui.theme_system"), "light": _("gui.theme_light"), "dark": _("gui.theme_dark")}
        self.theme = ctk.CTkSegmentedButton(self.form, values=list(self.themes.values()), command=self.change_theme)
        self.theme.set(self.themes.get(self.app.db.get("theme", "system"), self.themes["system"]))
        self.theme.grid(row=r, column=1, sticky="w", pady=6)

        if self.app.settings_extra:
            self.app.settings_extra(self)
        if self.app.telegram:
            r = self.next_row()
            ctk.CTkLabel(self.form, text=_("gui.telegram"), font=ctk.CTkFont(size=15, weight="bold")).grid(
                row=r, column=0, columnspan=2, sticky="w", padx=12, pady=(14, 2))
            r = self.next_row()
            self.label(_("gui.tg_token"), r)
            self.tok = tk.StringVar(value=self.app.db.get("tg_token", ""))
            ctk.CTkEntry(self.form, textvariable=self.tok, show="•").grid(row=r, column=1, sticky="ew", pady=5)
            self.chat = self.entry_row(_("gui.tg_chat"), self.app.db.get("tg_chat", ""), width=220)
            self.hint_row(_("gui.tg_help"))
            self.button(_("gui.save"), self.save)
            self.button(_("gui.tg_test"), self.test, color="secondary")
        if self.app.update_repo:
            r = self.next_row()
            ctk.CTkLabel(self.form, text=_("gui.upd_section"), font=ctk.CTkFont(size=15, weight="bold")).grid(
                row=r, column=0, columnspan=2, sticky="w", padx=12, pady=(14, 2))
            r = self.next_row()
            f = ctk.CTkFrame(self.form, fg_color="transparent")
            f.grid(row=r, column=1, columnspan=2, sticky="w", pady=4)
            v = tk.BooleanVar(value=self.app.db.get("upd_auto", "1") == "1")
            ctk.CTkCheckBox(f, text=_("gui.upd_auto"), variable=v,
                            command=lambda: self.app.db.set("upd_auto", "1" if v.get() else "0")).pack(side="left")
            ctk.CTkButton(f, text=_("gui.upd_check"), width=150, fg_color=SECONDARY, hover_color=SECONDARY_HOVER,
                          command=self.check_now).pack(side="left", padx=16)
        r = self.next_row()
        self.label(_("gui.data_folder"), r)
        ctk.CTkLabel(self.form, text=str(self.app.db.path.parent), anchor="w").grid(row=r, column=1, sticky="w")
        ctk.CTkButton(self.form, text=_("gui.open"), width=90, fg_color=SECONDARY, hover_color=SECONDARY_HOVER,
                      command=lambda: open_path(self.app.db.path.parent)).grid(row=r, column=2, padx=12, pady=6)
        ctk.CTkLabel(self.buttons, text=f"{self.app.app_name} {self.app.version}", text_color=MUTED).pack(side="right")

    def change_lang(self, name):
        self.app.change_lang(next(k for k, v in i18n.LANG_NAMES.items() if v == name))

    def check_now(self):
        self.write(_("gui.upd_checking") + "\n")
        check_updates(self.app, manual=True, report=lambda t: self.write(t + "\n"))

    def change_theme(self, shown):
        mode = next(k for k, v in self.themes.items() if v == shown)
        self.app.db.set("theme", mode)
        ctk.set_appearance_mode(mode)
        self.after(50, style_tree)
        if not any(p.busy() for p in self.app.pages.values()):
            self.app.after(60, self.app.rebuild)  # the background picture is used in the dark theme only
        else:
            self.app.after(60, self.app.render_background)

    def save(self):
        self.app.db.set("tg_token", self.tok.get().strip())
        self.app.db.set("tg_chat", self.chat.get().strip())
        self.write(_("gui.saved") + "\n")

    def test(self):
        self.save()
        tok, chat = self.app.tg()
        if not tok or not chat:
            return self.info(_("gui.tg_need"))

        def job():
            ok = i18n.telegram(tok, chat, f"✅ {self.app.app_name}: " + _("gui.tg_test_msg"))
            print(_("gui.tg_sent") if ok else _("gui.tg_not_sent"))
            if not ok:
                raise SystemExit(1)
        self.run(job, _("gui.tg_test"))



# ---------------------------------------------------------------- online updates
class UpdateDialog(ctk.CTkToplevel):
    """'A new version is available' window: what is new, progress, update / later / skip."""

    def __init__(self, app, info):
        super().__init__(app)
        self.app, self.info = app, info
        self.stop = threading.Event()
        self.title(_("gui.upd_title"))
        self.geometry("620x480")
        self.transient(app)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        ctk.CTkLabel(self, text=_("gui.upd_available", app=app.app_name, new=info["version"], cur=app.version),
                     font=ctk.CTkFont(size=17, weight="bold"), anchor="w", justify="left").grid(
            row=0, column=0, sticky="ew", padx=18, pady=(16, 4))
        ctk.CTkLabel(self, text=_("gui.upd_whats_new"), anchor="w", text_color=MUTED).grid(
            row=1, column=0, sticky="ew", padx=18)
        notes = ctk.CTkTextbox(self, wrap="word")
        notes.grid(row=2, column=0, sticky="nsew", padx=18, pady=6)
        notes.insert("1.0", info["notes"] or "—")
        notes.configure(state="disabled")
        self.status = ctk.CTkLabel(self, text="", anchor="w", text_color=MUTED)
        self.status.grid(row=3, column=0, sticky="ew", padx=18)
        self.bar = ctk.CTkProgressBar(self)
        self.bar.set(0)
        self.bar.grid(row=4, column=0, sticky="ew", padx=18, pady=(4, 6))
        bf = ctk.CTkFrame(self, fg_color="transparent")
        bf.grid(row=5, column=0, sticky="e", padx=18, pady=(4, 16))
        self.b_go = ctk.CTkButton(bf, text=_("gui.upd_now"), command=self.go)
        self.b_go.pack(side="left", padx=4)
        self.b_later = ctk.CTkButton(bf, text=_("gui.upd_later"), fg_color=SECONDARY, hover_color=SECONDARY_HOVER,
                                     command=self.close)
        self.b_later.pack(side="left", padx=4)
        self.b_skip = ctk.CTkButton(bf, text=_("gui.upd_skip"), fg_color=SECONDARY, hover_color=SECONDARY_HOVER,
                                    command=self.skip)
        self.b_skip.pack(side="left", padx=4)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(150, self._front)

    def _front(self):
        try:
            self.lift()
            self.focus_force()
        except tk.TclError:
            pass

    def close(self):
        self.stop.set()
        self.destroy()

    def skip(self):
        self.app.db.set("upd_skip", self.info["version"])
        self.close()

    def say(self, text, part=None):
        self.app.ui_calls.put(lambda: self._say(text, part))

    def _say(self, text, part):
        try:
            self.status.configure(text=text)
            if part is not None:
                self.bar.set(part)
        except tk.TclError:
            pass

    def go(self):
        if any(p.busy() for p in self.app.pages.values()) and not messagebox.askyesno(
                self.app.app_name, _("gui.upd_busy"), parent=self):
            return
        for b in (self.b_go, self.b_later, self.b_skip):
            b.configure(state="disabled")
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        import updater
        app, info = self.app, self.info
        try:
            tmp = Path(tempfile.mkdtemp(prefix="update-"))
            prog = lambda done, total: self.say(
                _("gui.upd_downloading", pct=int(done * 100 / total) if total else 0), done / total if total else None)
            if updater.is_frozen():
                found = updater.asset_for(info, app.app_name)
                if not found:
                    raise RuntimeError(_("gui.upd_no_build", os=updater.platform_key()))
                url, sha, _size = found
                archive = updater.download(url, tmp / "update.zip", sha, prog, self.stop)
                self.say(_("gui.upd_installing"), 1)
                cmd = updater.install_frozen(archive, app.app_name)
            else:
                app_dir = Path(__file__).resolve().parent
                if (app_dir / ".git").exists():
                    raise RuntimeError(_("gui.upd_git"))
                archive = updater.download(info["zipball"], tmp / "source.zip", "", prog, self.stop)
                self.say(_("gui.upd_installing"), 1)
                if updater.install_source(archive, app_dir):
                    self.say(_("gui.upd_pip"), 1)
                    updater.pip_install(app_dir, log=lambda t: self.say(t[-200:]))
                cmd = updater.source_command(app_dir)
            app.db.add_history(app.app_name, _("gui.upd_title"), "ok", f"{app.version} → {info['version']}")
            self.say(_("gui.upd_restarting"), 1)
            updater.launch(cmd)
            app.ui_calls.put(lambda: app.quit_app(ask=False))
        except InterruptedError:
            pass
        except Exception as e:
            app.db.add_history(app.app_name, _("gui.upd_title"), "error", str(e))
            self.say(_("gui.upd_failed", err=e), 0)
            app.ui_calls.put(lambda: self._failed())

    def _failed(self):
        try:
            self.b_later.configure(state="normal", text=_("gui.upd_open_page"),
                                   command=lambda: (open_path(self.info["page"]), self.close()))
            self.b_go.configure(state="normal", text=_("gui.upd_retry"))
        except tk.TclError:
            pass


def check_updates(app, manual=False, report=None):
    """Background check. manual=True: also report 'up to date' / errors via report(text)."""
    import updater

    def work():
        try:
            info = updater.fetch_latest(app.update_repo)
        except LookupError:
            if report:
                app.ui_calls.put(lambda: report(_("gui.upd_none_yet")))
            return
        except Exception as e:
            if report:
                app.ui_calls.put(lambda: report(_("gui.upd_offline", err=e)))
            return
        app.db.set("upd_last_check", str(int(time.time())))
        newer = updater.is_newer(info["version"], app.version)
        if newer and (manual or app.db.get("upd_skip") != info["version"]):
            app.ui_calls.put(lambda: UpdateDialog(app, info))
        elif report:
            app.ui_calls.put(lambda: report(_("gui.upd_latest", ver=app.version)))
    threading.Thread(target=work, daemon=True).start()

# ---------------------------------------------------------------- main window
class ShellApp(ctk.CTk):
    """
    app_name: brand name (window title, data folder)
    pages:    [(key, PageClass, icon)] — tool pages; History and Settings are added automatically
    telegram: show Telegram settings
    """

    def __init__(self, app_name, version, pages, telegram=False, extra_schema="", lang=None,
                 size="1100x780", setup=None, stop_events=(), close_hook=None, settings_extra=None,
                 minimized=False, accent=("#3b8ed0", "#2f75b0", "#ffffff"), update_repo=None):
        self.bg_src, self.bg_avg = load_background()
        tint_dark_palette(self.bg_avg)
        apply_theme(accent)  # before the window exists, so it gets the right background too
        super().__init__()
        sys.stdout = sys.stderr = ROUTER  # print() of worker threads -> page logs
        self.app_name, self.version, self.telegram = app_name, version, telegram
        self.page_specs = list(pages) + [("history", HistoryPage, "🕘"), ("settings", SettingsPage, "⚙️")]
        self.stop_events = list(stop_events)
        self.close_hook, self.settings_extra, self.minimized = close_hook, settings_extra, minimized
        self.update_repo = update_repo  # "owner/repo" on GitHub
        self.quit_hooks = []         # called once on real exit (e.g. remove the tray icon)
        self.ui_calls = queue.Queue()  # functions from other threads to run in the UI thread
        self.db = dbmod.DB(app_name, extra_schema)
        i18n.set_lang(lang or self.db.get("lang") or i18n.detect())
        ctk.set_appearance_mode(self.db.get("theme", "dark"))
        self.geometry(self._saved_geometry(size))
        self.minsize(900, 640)
        if self.db.get("win_zoomed") == "1":
            self.after(50, self._zoom)
        self.current = self.page_specs[0][0]
        self.pages = {}
        self.glass = []          # containers that show the background picture
        self.bg_image = None     # background scaled to the content area (dark theme only)
        self._bg_pending = None
        self.pumps = []  # (queue, page_key): text from background services -> page log
        self._set_icon()
        self.after(350, self._set_icon)  # CustomTkinter puts its own icon on Windows shortly after start
        if setup:
            setup(self)
        self.build()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(400, self._pump)
        if update_repo:
            import updater
            updater.cleanup_old(app_name)
            self.after(6000, self._auto_update_check)

    def _auto_update_check(self):
        """Once a day at most, quietly in the background."""
        try:
            last = int(self.db.get("upd_last_check", "0"))
        except ValueError:
            last = 0
        if self.db.get("upd_auto", "1") == "1" and time.time() - last > 20 * 3600:
            check_updates(self)

    def tg(self):
        return self.db.get("tg_token", ""), self.db.get("tg_chat", "")

    # --- background picture
    def use_background(self):
        return self.bg_src is not None and ctk.get_appearance_mode() == "Dark"

    def glass_base_color(self):
        if self.use_background():
            return self.bg_avg
        return NAVY["bg"] if ctk.get_appearance_mode() == "Dark" else LIGHT["bg"]

    def _schedule_background(self, _event=None):
        if self._bg_pending is not None:
            self.after_cancel(self._bg_pending)
        self._bg_pending = self.after(120, self.render_background)

    def render_background(self):
        self._bg_pending = None
        try:
            w, h = self.body.winfo_width(), self.body.winfo_height()
        except tk.TclError:
            return
        if w < 20 or h < 20:
            return
        self.bg_image = nine_slice(self.bg_src, w, h) if self.use_background() else None
        for g in list(self.glass):
            g.schedule(0)

    def refresh_glass(self):
        for g in list(self.glass):
            g.schedule(10)

    def rebuild(self):
        """Recreate all pages (after a language or theme change)."""
        for p in self.pages.values():
            p.destroy()
        self.side.destroy()
        self.body.destroy()
        self.pages = {}
        self.glass = []
        self.build()
        self._schedule_background()

    def _set_icon(self):
        try:
            if sys.platform == "win32" and resource("icon.ico").exists():
                self.iconbitmap(str(resource("icon.ico")))  # sharp in the taskbar and Alt+Tab
            elif resource("icon.png").exists():
                self._icon_img = tk.PhotoImage(file=str(resource("icon.png")))
                self.iconphoto(True, self._icon_img)
        except Exception:
            pass

    def _saved_geometry(self, default):
        """Last window size/position, if it still fits on the current screens."""
        import re
        g = self.db.get("win_geometry") or ""
        m = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", g)
        if not m:
            return default
        w, h, x, y = map(int, m.groups())
        sw, sh = self.winfo_vrootwidth() or self.winfo_screenwidth(), self.winfo_vrootheight() or self.winfo_screenheight()
        if w < 600 or h < 400 or x > sw - 100 or y > sh - 100 or x < -w + 100 or y < 0:
            return default.split("+")[0]
        return g

    def _zoom(self):
        try:
            if sys.platform.startswith("linux"):
                self.attributes("-zoomed", True)
            else:
                self.state("zoomed")
        except tk.TclError:
            pass

    def _remember_geometry(self):
        try:
            zoomed = self.state() == "zoomed" or (sys.platform.startswith("linux") and bool(self.attributes("-zoomed")))
            self.db.set("win_zoomed", "1" if zoomed else "0")
            if not zoomed and self.state() == "normal":
                self.db.set("win_geometry", self.geometry())
        except tk.TclError:
            pass

    def build(self):
        first_key = self.page_specs[0][0]
        self.title(f"{self.app_name} — {_(f'gui.nav_{first_key}')}" if len(self.page_specs) == 3 else self.app_name)
        style_tree()
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        side = ctk.CTkFrame(self, width=210, corner_radius=0, fg_color=(LIGHT["panel"], NAVY["panel"]))
        side.grid(row=0, column=0, sticky="nsw")
        side.grid_propagate(False)
        head = ctk.CTkFrame(side, fg_color="transparent")
        head.pack(fill="x", padx=14, pady=(18, 14))
        try:
            from PIL import Image
            img = Image.open(resource("icon.png"))
            self._logo = ctk.CTkImage(light_image=img, dark_image=img, size=(40, 40))
            ctk.CTkLabel(head, image=self._logo, text="").pack(side="left")
        except Exception:
            pass
        ctk.CTkLabel(head, text=self.app_name, font=ctk.CTkFont(size=18, weight="bold")).pack(side="left", padx=(10, 0))
        body = ctk.CTkFrame(self, corner_radius=0, fg_color="transparent")
        body.grid(row=0, column=1, sticky="nsew")
        body.bind("<Configure>", self._schedule_background, add="+")
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)
        self.nav = {}
        for key, cls, icon in self.page_specs:
            if key == "history":
                ctk.CTkFrame(side, height=1, fg_color=(LIGHT["border"], NAVY["border"])).pack(fill="x", padx=16, pady=8)
            b = ctk.CTkButton(side, text=f"{icon}  {_(f'gui.nav_{key}')}", anchor="w", height=36, corner_radius=8,
                              fg_color="transparent", text_color=(LIGHT["text"], NAVY["text"]),
                              hover_color=(NAV_HOVER[0], mix(NAVY["panel"], "#ffffff", 0.04)),
                              command=lambda k=key: self.show(k))
            b.pack(fill="x", padx=10, pady=2)
            self.nav[key] = b
            self.pages[key] = cls(body, self)
        lang = ctk.CTkOptionMenu(side, values=list(i18n.LANG_NAMES.values()), width=170,
                                 command=lambda n: self.change_lang(next(k for k, v in i18n.LANG_NAMES.items() if v == n)))
        lang.set(i18n.LANG_NAMES[i18n.get_lang()])
        lang.pack(side="bottom", pady=16, padx=14)
        self.side, self.body = side, body
        self.show(self.current)

    def show(self, key):
        for k, p in self.pages.items():
            p.grid_forget()
            self.nav[k].configure(fg_color="transparent")
        self.pages[key].grid(row=0, column=0, sticky="nsew")
        self.nav[key].configure(fg_color=(NAV_SELECTED[0], NAVY["panel2"]))
        self.current = key
        self.pages[key].on_show()
        self.after(30, self.refresh_glass)

    def _pump(self):
        try:
            while True:
                self.ui_calls.get_nowait()()
        except queue.Empty:
            pass
        for q, key in self.pumps:
            try:
                while True:
                    s = q.get_nowait()
                    page = self.pages.get(key)
                    if page is None:
                        continue
                    if s is None:
                        page.on_show()  # refresh request
                    else:
                        page.write(s)
            except queue.Empty:
                pass
        self.after(300, self._pump)

    def change_lang(self, code):
        if code == i18n.get_lang():
            return
        if any(p.busy() for p in self.pages.values()):
            messagebox.showinfo(self.app_name, _("gui.busy_change_lang"))
            return
        i18n.set_lang(code)
        self.db.set("lang", code)
        self.rebuild()

    def show_window(self):
        self.deiconify()
        self.lift()
        self.attributes("-topmost", True)
        self.after(300, lambda: self.attributes("-topmost", False))
        self.focus_force()

    def hide_window(self):
        self._remember_geometry()
        self.withdraw()

    def on_close(self):
        """Window close button. A close_hook may hide the window instead (background mode)."""
        if self.close_hook and self.close_hook(self):
            return
        self.quit_app()

    def quit_app(self, ask=True):
        if ask and any(p.busy() for p in self.pages.values()):
            self.show_window()
            if not messagebox.askyesno(self.app_name, _("gui.confirm_exit")):
                return
        self._remember_geometry()
        for ev in self.stop_events:
            ev.set()
        for hook in self.quit_hooks:
            try:
                hook()
            except Exception:
                pass
        self.destroy()
        import gc
        gc.collect()  # free Tk objects now, in this thread; never later inside a worker thread


def claim_single_instance(app_name):
    """
    Makes sure only one copy of the app runs. Returns a listening socket for the first copy,
    or None if another copy is already running (that copy is asked to show its window).
    """
    import socket
    import zlib
    port = 49152 + zlib.crc32(app_name.encode()) % 10000
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform == "win32":
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # nobody else may take the port
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:  # allows a quick restart (old connections in TIME_WAIT); a live listener still blocks the bind
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        srv.bind(("127.0.0.1", port))
        srv.listen(4)
        return srv
    except OSError:
        srv.close()
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2) as c:
                c.sendall(f"show {app_name}\n".encode())
                if c.recv(16).startswith(b"ok"):
                    return None
        except OSError:
            pass
        return False  # port taken by something else: run without the check


def release_instance(srv):
    import socket
    try:
        srv.shutdown(socket.SHUT_RDWR)  # wakes up the accept() loop
    except OSError:
        pass
    srv.close()


def _listen_instances(app, srv):
    def loop():
        while True:
            try:
                conn, _addr = srv.accept()
            except OSError:
                return
            with conn:
                try:
                    if conn.recv(64).startswith(f"show {app.app_name}".encode()):
                        conn.sendall(b"ok")
                        app.ui_calls.put(app.show_window)
                except OSError:
                    pass
    threading.Thread(target=loop, daemon=True).start()


def run_app(single_instance=False, **kwargs):
    """Common start-up: --lang, --minimized, single instance, sharp text on Windows high-DPI screens."""
    import argparse
    ap = argparse.ArgumentParser(description=kwargs.get("app_name"))
    ap.add_argument("--lang", choices=i18n.LANGS)
    ap.add_argument("--minimized", action="store_true")
    ap.add_argument("--updated", action="store_true")  # started by the updater: the old copy is closing
    a, _rest = ap.parse_known_args()
    srv = None
    if single_instance:
        srv = claim_single_instance(kwargs["app_name"])
        deadline = time.time() + 20
        while srv is None and a.updated and time.time() < deadline:
            time.sleep(0.5)  # wait until the previous version has released its place
            srv = claim_single_instance(kwargs["app_name"])
        if srv is None:
            return  # already running: its window was brought to the front
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{kwargs.get('app_name')}.App")
        except Exception:
            pass
    app = ShellApp(lang=a.lang, minimized=a.minimized, **kwargs)
    try:  # Ctrl+C in the console window that started the app closes it properly
        import signal
        signal.signal(signal.SIGINT, lambda *args: app.ui_calls.put(lambda: app.quit_app(ask=False)))
    except (ValueError, OSError):
        pass
    if srv:
        _listen_instances(app, srv)
        app.quit_hooks.append(lambda: release_instance(srv))
    app.mainloop()
