"""Dashboard Tkinter minimalis dengan peta POV Google Maps terkunci di area Gunung Arjuno."""
import io
import json
import os
import sqlite3
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageDraw, ImageTk, UnidentifiedImageError
from tkintermapview import TkinterMapView
from tkintermapview.utility_functions import decimal_to_osm

from .knowledge_base import (
    DEFAULT_GOAL,
    DEFAULT_START,
    MOUNTAIN_NAME,
    POS_DATA,
    get_edge_points,
)
from .pengujian import (
    evaluasi_kasus,
    format_nilai_kasus,
    format_waktu_proses,
    simpan_hasil_pengujian,
)
from .route_anim import blend_hex, ease_out_cubic, partial_segments
from .simulation import simulate

ROUTE_FRAMES = 24
FADE_FRAMES = 12
FRAME_MS = 28

# Palet netral gelap dan warna semantik rute/status
BG = '#0e1116'
PANEL = '#151a22'
CARD = '#1b222c'
HOVER = '#222b38'
BORDER = '#262f3d'
TEXT = '#e6edf3'
MUTED = '#8b949e'

GREEN = '#22c55e'
GREEN_TEXT = '#4ade80'
AMBER = '#f59e0b'
RED = '#ef4444'
RED_TEXT = '#f87171'
SLATE = '#7d8896'
TILE_PLACEHOLDER = '#1b2029'


def _init_tile_cache_path() -> str | None:
    """Menyiapkan folder & database SQLite cache tile di ~/.arjuno_sar/tile_cache.db."""
    cache_dir = os.path.join(os.path.expanduser('~'), '.arjuno_sar')
    try:
        os.makedirs(cache_dir, exist_ok=True)
        db_path = os.path.join(cache_dir, 'tile_cache.db')
        with sqlite3.connect(db_path, timeout=5) as conn:
            conn.execute('PRAGMA journal_mode=WAL;')
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tiles (
                    zoom INTEGER NOT NULL,
                    x INTEGER NOT NULL,
                    y INTEGER NOT NULL,
                    server VARCHAR(300) NOT NULL,
                    tile_image BLOB NOT NULL,
                    CONSTRAINT pk_tiles PRIMARY KEY (zoom, x, y, server)
                );
                """
            )
            conn.commit()
        return db_path
    except (OSError, sqlite3.Error):
        return None


TILE_CACHE_PATH = _init_tile_cache_path()

# Batas kawasan Gunung Arjuno (Tretes - Puncak - Purwosari)
ARJUNO_CENTER = (-7.7365, 112.6200)
ARJUNO_MIN_ZOOM = 13
ARJUNO_MAX_ZOOM = 17
ARJUNO_LAT_MIN = -7.7850
ARJUNO_LAT_MAX = -7.6900
ARJUNO_LON_MIN = 112.5700
ARJUNO_LON_MAX = 112.6750

TILE_SERVERS = {
    'Hybrid': (
        'https://mt0.google.com/vt/lyrs=y&hl=id&x={x}&y={y}&z={z}',
        ARJUNO_MAX_ZOOM,
        '#ffffff',
    ),
    'Satelit': (
        'https://mt0.google.com/vt/lyrs=s&hl=id&x={x}&y={y}&z={z}',
        ARJUNO_MAX_ZOOM,
        '#ffffff',
    ),
    'Terrain': (
        'https://mt0.google.com/vt/lyrs=p&hl=id&x={x}&y={y}&z={z}',
        ARJUNO_MAX_ZOOM,
        '#111827',
    ),
}

SHORT_NAMES = {
    'P01': 'Puncak Arjuno',
    'P02': 'Lembah Kidang',
    'P03': 'Pondokan',
    'P04': 'Batu Besar',
    'P05': 'Kop-Kopan',
    'P06': 'Sungai Welirang',
    'P07': 'Pet Bocor',
    'P08': 'BC Tretes',
    'P09': 'Lali Jiwo',
    'P10': 'Mahapena',
    'P11': 'BC Purwosari',
}

HAZARD_LABELS = {
    'risiko_longsor': 'Longsor',
    'risiko_banjir_bandang': 'Banjir',
    'risiko_tersesat_jatuh': 'Jurang',
}


def _truncate_text(text: str, limit: int) -> str:
    """Memotong teks panjang dengan elipsis tunggal agar muat di kolom tabel."""
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + '…'


def _make_node_icon(fill_hex: str, ring_hex: str, size: int = 14) -> ImageTk.PhotoImage:
    """Membuat ikon titik node bulat halus (4x supersampling) untuk marker peta."""
    scale = 4
    dim = size * scale
    img = Image.new('RGBA', (dim, dim), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = scale
    draw.ellipse((pad, pad, dim - pad - 1, dim - pad - 1), fill=ring_hex)
    inner_pad = pad + int(2 * scale)
    draw.ellipse((inner_pad, inner_pad, dim - inner_pad - 1, dim - inner_pad - 1), fill=fill_hex)
    img = img.resize((size, size), getattr(Image, 'Resampling', Image).LANCZOS)
    return ImageTk.PhotoImage(img)


class BoundedArjunoMapView(TkinterMapView):
    """TkinterMapView dengan zoom bulat, placeholder gelap, cache disk, dan batas area Gunung Arjuno."""

    def __init__(self, *args, **kwargs):
        self._db_lock = threading.Lock()
        super().__init__(*args, **kwargs)
        placeholder = ImageTk.PhotoImage(Image.new('RGB', (self.tile_size, self.tile_size), TILE_PLACEHOLDER))
        self._placeholder_image = placeholder
        self.empty_tile_image = placeholder
        self.not_loaded_tile_image = placeholder
        self.canvas.configure(bg=TILE_PLACEHOLDER)
        self.draw_zoom()
        self.min_zoom = ARJUNO_MIN_ZOOM
        self.max_zoom = ARJUNO_MAX_ZOOM

    def request_image(self, zoom: int, x: int, y: int, db_cursor=None) -> ImageTk.PhotoImage:
        if db_cursor is not None:
            try:
                db_cursor.execute(
                    'SELECT t.tile_image FROM tiles t WHERE t.zoom=? AND t.x=? AND t.y=? AND t.server=?;',
                    (zoom, x, y, self.tile_server),
                )
                result = db_cursor.fetchone()
                if result is not None:
                    image = Image.open(io.BytesIO(result[0]))
                    image_tk = ImageTk.PhotoImage(image) if self.running else self.empty_tile_image
                    self.tile_image_cache[f'{zoom}{x}{y}'] = image_tk
                    return image_tk
                if self.use_database_only:
                    return self.empty_tile_image
            except sqlite3.OperationalError:
                if self.use_database_only:
                    return self.empty_tile_image
            except Exception:
                return self.empty_tile_image

        if self.overlay_tile_server is not None:
            return super().request_image(zoom, x, y, db_cursor=None)

        try:
            raw_bytes = self.request_image_from_server(self.tile_server, zoom, x, y).read()
            image = Image.open(io.BytesIO(raw_bytes))
            image.load()
            if not self.running:
                return self.empty_tile_image
            image_tk = ImageTk.PhotoImage(image)
            self.tile_image_cache[f'{zoom}{x}{y}'] = image_tk

            if db_cursor is not None and raw_bytes:
                with self._db_lock:
                    try:
                        db_cursor.execute(
                            'INSERT OR IGNORE INTO tiles (zoom, x, y, server, tile_image) VALUES (?, ?, ?, ?, ?);',
                            (zoom, x, y, self.tile_server, raw_bytes),
                        )
                        db_cursor.connection.commit()
                    except sqlite3.Error:
                        pass

            return image_tk
        except UnidentifiedImageError:
            self.tile_image_cache[f'{zoom}{x}{y}'] = self.empty_tile_image
            return self.empty_tile_image
        except Exception:
            return self.empty_tile_image

    def set_tile_server(self, tile_server: str, tile_size: int = 256, max_zoom: int = ARJUNO_MAX_ZOOM):
        super().set_tile_server(tile_server, tile_size=tile_size, max_zoom=min(max_zoom, ARJUNO_MAX_ZOOM))
        self.min_zoom = max(self.min_zoom, ARJUNO_MIN_ZOOM)
        self.max_zoom = min(self.max_zoom, ARJUNO_MAX_ZOOM)
        if self.zoom < self.min_zoom:
            self.set_zoom(self.min_zoom)

    def update_dimensions(self, event):
        super().update_dimensions(event)
        self.min_zoom = max(self.min_zoom, ARJUNO_MIN_ZOOM)
        if self.zoom < self.min_zoom:
            self.set_zoom(self.min_zoom)

    def set_zoom(self, zoom: float, relative_pointer_x: float = 0.5, relative_pointer_y: float = 0.5):
        clamped = max(ARJUNO_MIN_ZOOM, min(self.max_zoom, round(float(zoom))))
        self.min_zoom = max(self.min_zoom, ARJUNO_MIN_ZOOM)
        super().set_zoom(clamped, relative_pointer_x=relative_pointer_x, relative_pointer_y=relative_pointer_y)

    def check_map_border_crossing(self):
        super().check_map_border_crossing()
        z = round(self.zoom)
        min_tx, min_ty = decimal_to_osm(ARJUNO_LAT_MAX, ARJUNO_LON_MIN, z)
        max_tx, max_ty = decimal_to_osm(ARJUNO_LAT_MIN, ARJUNO_LON_MAX, z)

        center_x = (self.upper_left_tile_pos[0] + self.lower_right_tile_pos[0]) / 2.0
        center_y = (self.upper_left_tile_pos[1] + self.lower_right_tile_pos[1]) / 2.0

        dx = 0.0
        if center_x < min_tx:
            dx = min_tx - center_x
        elif center_x > max_tx:
            dx = max_tx - center_x

        dy = 0.0
        if center_y < min_ty:
            dy = min_ty - center_y
        elif center_y > max_ty:
            dy = max_ty - center_y

        if dx != 0.0 or dy != 0.0:
            self.upper_left_tile_pos = (self.upper_left_tile_pos[0] + dx, self.upper_left_tile_pos[1] + dy)
            self.lower_right_tile_pos = (self.lower_right_tile_pos[0] + dx, self.lower_right_tile_pos[1] + dy)
            self.move_velocity = (0, 0)


class _CleanTable(tk.Frame):
    """Tabel tanpa garis grid dan tanpa warna latar baris, mendukung klik dan double-click."""

    def __init__(self, parent, columns, on_double_click=None):
        super().__init__(parent, bg=PANEL)
        self.columns = columns
        self.on_double_click = on_double_click
        self.row_widgets: list[tuple[tk.Frame, list[tk.Label]]] = []
        self.row_data: list = []
        self.selected_index: int | None = None

        # Header kolom
        header = tk.Frame(self, bg=PANEL, padx=8, pady=6)
        header.pack(fill='x')
        for col_idx, (_key, title, width, anchor, expand) in enumerate(columns):
            header.columnconfigure(col_idx, weight=1 if expand else 0)
            tk.Label(
                header,
                text=title,
                fg=MUTED,
                bg=PANEL,
                font=('Segoe UI', 9),
                anchor=anchor,
                width=0 if expand else width,
            ).grid(row=0, column=col_idx, sticky='ew', padx=(0, 6 if col_idx < len(columns) - 1 else 0))

        tk.Frame(self, bg=BORDER, height=1).pack(fill='x')

        # Area scroll
        body = tk.Frame(self, bg=PANEL)
        body.pack(fill='both', expand=True)

        self.canvas = tk.Canvas(body, bg=PANEL, highlightthickness=0, bd=0)
        self.scrollbar = ttk.Scrollbar(
            body,
            orient='vertical',
            command=self.canvas.yview,
            style='Minimal.Vertical.TScrollbar',
        )
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.scrollbar.pack(side='right', fill='y')
        self.canvas.pack(side='left', fill='both', expand=True)

        self.inner = tk.Frame(self.canvas, bg=PANEL)
        self.window_id = self.canvas.create_window((0, 0), window=self.inner, anchor='nw')

        self.inner.bind('<Configure>', self._sync_scroll_region)
        self.canvas.bind('<Configure>', self._sync_width)
        self.canvas.bind('<Enter>', self._bind_wheel)
        self.canvas.bind('<Leave>', self._unbind_wheel)

    def _sync_scroll_region(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox('all'))

    def _sync_width(self, event):
        self.canvas.itemconfigure(self.window_id, width=event.width)

    def _on_mousewheel(self, event):
        if event.num == 4:
            self.canvas.yview_scroll(-1, 'units')
        elif event.num == 5:
            self.canvas.yview_scroll(1, 'units')
        elif event.delta:
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), 'units')

    def _bind_wheel(self, _event=None):
        self.canvas.bind_all('<MouseWheel>', self._on_mousewheel)
        self.canvas.bind_all('<Button-4>', self._on_mousewheel)
        self.canvas.bind_all('<Button-5>', self._on_mousewheel)

    def _unbind_wheel(self, _event=None):
        self.canvas.unbind_all('<MouseWheel>')
        self.canvas.unbind_all('<Button-4>')
        self.canvas.unbind_all('<Button-5>')

    def _ensure_row_count(self, count: int):
        while len(self.row_widgets) < count:
            idx = len(self.row_widgets)
            row_frame = tk.Frame(self.inner, bg=PANEL, padx=8, pady=5, cursor='hand2' if self.on_double_click else 'arrow')
            row_frame.pack(fill='x')
            labels: list[tk.Label] = []
            for col_idx, (_key, _title, width, anchor, expand) in enumerate(self.columns):
                row_frame.columnconfigure(col_idx, weight=1 if expand else 0)
                lbl = tk.Label(
                    row_frame,
                    text='',
                    fg=TEXT,
                    bg=PANEL,
                    font=('Segoe UI', 9),
                    anchor=anchor,
                    width=0 if expand else width,
                )
                lbl.grid(row=0, column=col_idx, sticky='ew', padx=(0, 6 if col_idx < len(self.columns) - 1 else 0))
                lbl.bind('<Button-1>', lambda _e, i=idx: self._select_row(i))
                if self.on_double_click:
                    lbl.bind('<Double-1>', lambda _e, i=idx: self._trigger_double_click(i))
                labels.append(lbl)
            row_frame.bind('<Button-1>', lambda _e, i=idx: self._select_row(i))
            if self.on_double_click:
                row_frame.bind('<Double-1>', lambda _e, i=idx: self._trigger_double_click(i))
            self.row_widgets.append((row_frame, labels))

        while len(self.row_widgets) > count:
            row_frame, _labels = self.row_widgets.pop()
            row_frame.destroy()

    def _select_row(self, idx: int):
        prev = self.selected_index
        self.selected_index = idx
        if prev is not None and prev < len(self.row_widgets):
            self._paint_row_bg(prev, PANEL)
        if idx < len(self.row_widgets):
            self._paint_row_bg(idx, HOVER)

    def _paint_row_bg(self, idx: int, bg_color: str):
        row_frame, labels = self.row_widgets[idx]
        row_frame.configure(bg=bg_color)
        for lbl in labels:
            lbl.configure(bg=bg_color)

    def _trigger_double_click(self, idx: int):
        if self.on_double_click and 0 <= idx < len(self.row_data):
            self.on_double_click(self.row_data[idx])

    def set_rows(self, rows: list[tuple[list[tuple[str, str]], object]]):
        """Memperbarui isi baris tabel: tiap item = ([(teks, warna_fg), ...], payload)."""
        self.selected_index = None
        self.row_data = [payload for _cells, payload in rows]
        self._ensure_row_count(len(rows))
        for idx, (cells, _payload) in enumerate(rows):
            row_frame, labels = self.row_widgets[idx]
            row_frame.configure(bg=PANEL)
            for lbl, (txt, fg_color) in zip(labels, cells):
                lbl.configure(text=txt, fg=fg_color, bg=PANEL)


class Dashboard(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f'Arjuno SAR AI - {MOUNTAIN_NAME}')
        self.geometry('1280x800')
        self.minsize(1020, 680)
        self.configure(bg=BG)

        self.closed: set[frozenset[str]] = set()
        self.result = None
        self._marker_icons: list[ImageTk.PhotoImage] = []
        self._base_paths: list = []
        self._route_paths: list = []
        self._fading: list[dict] = []
        self._anim_specs: list[dict] = []
        self._anim_gen: int = 0
        self._anim_after_id: str | None = None

        self.pos_labels = [f"{pid} {SHORT_NAMES.get(pid, POS_DATA[pid].nama_pos)}" for pid in POS_DATA]
        self.label_to_id = {lbl: pid for lbl, pid in zip(self.pos_labels, POS_DATA)}
        self.id_to_label = {pid: lbl for pid, lbl in zip(POS_DATA, self.pos_labels)}

        self.scenario = tk.StringVar(value='ekstrem')
        self.start_label = tk.StringVar(value=self.id_to_label[DEFAULT_START])
        self.goal_label = tk.StringVar(value=self.id_to_label[DEFAULT_GOAL])
        self.mode = tk.StringVar(value='both')
        self.map_style = tk.StringVar(value='Hybrid')

        self.weather_buttons: dict[str, tk.Button] = {}
        self.mode_buttons: dict[str, tk.Button] = {}
        self._test_records: dict[str, dict] = {}

        self._configure_styles()
        self._build_topbar()
        self._build_main()

        self._apply_tile_server(redraw=False)
        self.recenter_map()
        self.run()

    def _configure_styles(self):
        style = ttk.Style(self)
        style.theme_use('clam')
        style.configure(
            'TCombobox',
            fieldbackground=CARD,
            background=CARD,
            foreground=TEXT,
            arrowcolor=MUTED,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            borderwidth=1,
            padding=4,
        )
        style.map(
            'TCombobox',
            fieldbackground=[('readonly', CARD)],
            foreground=[('readonly', TEXT)],
            selectbackground=[('readonly', CARD)],
            selectforeground=[('readonly', TEXT)],
        )
        self.option_add('*TCombobox*Listbox.background', CARD)
        self.option_add('*TCombobox*Listbox.foreground', TEXT)
        self.option_add('*TCombobox*Listbox.selectBackground', HOVER)
        self.option_add('*TCombobox*Listbox.selectForeground', TEXT)

        style.layout(
            'Minimal.Vertical.TScrollbar',
            [
                (
                    'Vertical.Scrollbar.trough',
                    {
                        'sticky': 'ns',
                        'children': [
                            ('Vertical.Scrollbar.thumb', {'expand': '1', 'sticky': 'nswe'}),
                        ],
                    },
                )
            ],
        )
        style.configure(
            'Minimal.Vertical.TScrollbar',
            background='#2a3342',
            troughcolor=PANEL,
            bordercolor=PANEL,
            lightcolor='#2a3342',
            darkcolor='#2a3342',
            gripcount=0,
            width=8,
            borderwidth=0,
            relief='flat',
        )
        style.map(
            'Minimal.Vertical.TScrollbar',
            background=[('active', '#3b475c')],
        )
        style.layout(
            'Minimal.Horizontal.TScrollbar',
            [
                (
                    'Horizontal.Scrollbar.trough',
                    {
                        'sticky': 'ew',
                        'children': [
                            ('Horizontal.Scrollbar.thumb', {'expand': '1', 'sticky': 'nswe'}),
                        ],
                    },
                )
            ],
        )
        style.configure(
            'Minimal.Horizontal.TScrollbar',
            background='#2a3342',
            troughcolor=PANEL,
            bordercolor=PANEL,
            lightcolor='#2a3342',
            darkcolor='#2a3342',
            gripcount=0,
            width=8,
            borderwidth=0,
            relief='flat',
        )
        style.map(
            'Minimal.Horizontal.TScrollbar',
            background=[('active', '#3b475c')],
        )

        # Gaya ttk.Notebook minimalis datar tanpa garis fokus
        style.layout(
            'Minimal.TNotebook.Tab',
            [
                (
                    'Notebook.tab',
                    {
                        'sticky': 'nswe',
                        'children': [
                            (
                                'Notebook.padding',
                                {
                                    'side': 'top',
                                    'sticky': 'nswe',
                                    'children': [('Notebook.label', {'side': 'top', 'sticky': ''})],
                                },
                            )
                        ],
                    },
                )
            ],
        )
        style.configure(
            'Minimal.TNotebook',
            background=PANEL,
            bordercolor=BORDER,
            lightcolor=PANEL,
            darkcolor=PANEL,
            borderwidth=0,
            tabmargins=(0, 0, 0, 0),
        )
        style.configure(
            'Minimal.TNotebook.Tab',
            background=PANEL,
            foreground=MUTED,
            bordercolor=PANEL,
            lightcolor=PANEL,
            darkcolor=PANEL,
            borderwidth=0,
            padding=(10, 4),
            font=('Segoe UI', 9, 'bold'),
        )
        style.map(
            'Minimal.TNotebook.Tab',
            background=[('selected', CARD), ('active', CARD)],
            foreground=[('selected', TEXT), ('active', TEXT)],
        )

        # Gaya ttk.Treeview gelap netral dengan perbaikan tag warna tema clam
        style.configure(
            'Pengujian.Treeview',
            background=PANEL,
            fieldbackground=PANEL,
            foreground=TEXT,
            bordercolor=BORDER,
            lightcolor=PANEL,
            darkcolor=PANEL,
            borderwidth=0,
            rowheight=22,
            font=('Segoe UI', 8),
        )
        style.configure(
            'Pengujian.Treeview.Heading',
            background=CARD,
            foreground=MUTED,
            bordercolor=BORDER,
            lightcolor=CARD,
            darkcolor=CARD,
            borderwidth=0,
            relief='flat',
            padding=(4, 4),
            font=('Segoe UI', 8, 'bold'),
        )
        style.map(
            'Pengujian.Treeview.Heading',
            background=[('active', HOVER)],
            foreground=[('active', TEXT)],
        )
        fixed_fg = [
            elm
            for elm in style.map('Treeview', query_opt='foreground')
            if elm[0] != 'selected' and elm[:2] != ('!disabled', '!selected')
        ]
        style.map(
            'Pengujian.Treeview',
            background=[('selected', HOVER)],
            foreground=fixed_fg,
        )

    def _build_topbar(self):
        bar = tk.Frame(self, bg=PANEL, padx=14, pady=9, highlightbackground=BORDER, highlightthickness=1)
        bar.pack(fill='x', padx=12, pady=(12, 10))

        tk.Label(
            bar,
            text='Arjuno SAR',
            fg=TEXT,
            bg=PANEL,
            font=('Segoe UI', 11, 'bold'),
        ).pack(side='left', padx=(2, 14))

        # Pemilih cuaca
        weather_box = tk.Frame(bar, bg=BG, padx=3, pady=3)
        weather_box.pack(side='left', padx=(0, 14))
        for key, label in [('cerah', 'Cerah'), ('hujan', 'Hujan'), ('kabut', 'Kabut'), ('ekstrem', 'Ekstrem')]:
            btn = tk.Button(
                weather_box,
                text=label,
                command=lambda k=key: self._set_weather(k),
                relief='flat',
                font=('Segoe UI', 9, 'bold'),
                padx=10,
                pady=3,
                cursor='hand2',
                bd=0,
            )
            btn.pack(side='left', padx=1)
            self.weather_buttons[key] = btn

        # Pos awal dan tujuan
        start_box = ttk.Combobox(
            bar, textvariable=self.start_label, values=self.pos_labels, state='readonly', width=17
        )
        start_box.pack(side='left')
        start_box.bind('<<ComboboxSelected>>', lambda _e: self.run())

        tk.Label(bar, text='ke', fg=MUTED, bg=PANEL, font=('Segoe UI', 9)).pack(side='left', padx=6)

        goal_box = ttk.Combobox(
            bar, textvariable=self.goal_label, values=self.pos_labels, state='readonly', width=17
        )
        goal_box.pack(side='left', padx=(0, 10))
        goal_box.bind('<<ComboboxSelected>>', lambda _e: self.run())

        # Gaya peta dan tombol Jalankan tepat di kanannya
        pov_box = ttk.Combobox(
            bar, textvariable=self.map_style, values=list(TILE_SERVERS.keys()), state='readonly', width=8
        )
        pov_box.pack(side='left', padx=(0, 6))
        pov_box.bind('<<ComboboxSelected>>', lambda _e: self._apply_tile_server())
        self._flat_btn(bar, 'Jalankan', self._run_manual_test)

        # Tombol aksi kanan (gaya konsisten)
        actions = tk.Frame(bar, bg=PANEL)
        actions.pack(side='right')
        self._flat_btn(actions, 'Pusatkan', self.recenter_map)
        self._flat_btn(actions, 'Reset', self.reset)
        self._flat_btn(actions, 'Ekspor', self.export)

    def _flat_btn(self, parent, text, command, pady=4, padx=11):
        btn = tk.Button(
            parent,
            text=text,
            command=command,
            bg=CARD,
            fg=TEXT,
            activebackground=HOVER,
            activeforeground=TEXT,
            relief='flat',
            font=('Segoe UI', 9),
            padx=padx,
            pady=pady,
            cursor='hand2',
            bd=0,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        btn.pack(side='left', padx=3)
        return btn

    def _build_main(self):
        main = tk.Frame(self, bg=BG)
        main.pack(fill='both', expand=True, padx=12, pady=(0, 12))

        # Area peta dominan di kiri
        map_frame = tk.Frame(main, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        map_frame.pack(side='left', fill='both', expand=True, padx=(0, 10))

        self.map_widget = BoundedArjunoMapView(map_frame, corner_radius=0, database_path=TILE_CACHE_PATH)
        self.map_widget.pack(fill='both', expand=True)

        # Strip legenda dan status bar di bawah peta
        bottom_bar = tk.Frame(map_frame, bg=PANEL, padx=12, pady=8)
        bottom_bar.pack(fill='x')

        self._add_legend_bar(bottom_bar, 'A*', GREEN, dashed=False)
        self._add_legend_bar(bottom_bar, 'BFS', AMBER, dashed=False)
        self._add_legend_bar(bottom_bar, 'Ditutup', RED, dashed=True)
        self._add_legend_bar(bottom_bar, 'Terbuka', SLATE, dashed=False)

        self.map_status = tk.Label(
            bottom_bar,
            text='Klik jalur untuk tutup atau buka',
            fg=MUTED,
            bg=PANEL,
            font=('Segoe UI', 9),
            anchor='e',
        )
        self.map_status.pack(side='right')

        # Panel kanan seimbang di 1280x800 maupun 1920x1080
        side = tk.Frame(main, bg=PANEL, width=540, highlightbackground=BORDER, highlightthickness=1)
        side.pack(side='right', fill='y')
        side.pack_propagate(False)

        # Dua kartu metrik netral dengan garis aksen 2px di atas
        cards = tk.Frame(side, bg=PANEL, padx=12, pady=10)
        cards.pack(fill='x')
        cards.columnconfigure(0, weight=1)
        cards.columnconfigure(1, weight=1)

        self.astar_cost_lbl, self.astar_meta_lbl = self._make_card(
            cards, col=0, title='Rute A*', accent=GREEN, pad=(0, 5)
        )
        self.bfs_cost_lbl, self.bfs_meta_lbl = self._make_card(
            cards, col=1, title='Rute BFS', accent=AMBER, pad=(5, 0)
        )

        # Baris mode tampilan rute dan status penutupan
        mode_row = tk.Frame(side, bg=PANEL, padx=12)
        mode_row.pack(fill='x', pady=(0, 6))

        mode_box = tk.Frame(mode_row, bg=BG, padx=2, pady=2)
        mode_box.pack(side='left')
        for key, label in [('both', 'Keduanya'), ('astar', 'A*'), ('bfs', 'BFS')]:
            btn = tk.Button(
                mode_box,
                text=label,
                command=lambda k=key: self._set_mode(k),
                relief='flat',
                font=('Segoe UI', 8),
                padx=8,
                pady=3,
                cursor='hand2',
                bd=0,
            )
            btn.pack(side='left', padx=1)
            self.mode_buttons[key] = btn

        self.blocked_badge = tk.Label(
            mode_row,
            text='',
            fg=MUTED,
            bg=PANEL,
            font=('Segoe UI', 8),
        )
        self.blocked_badge.pack(side='right')

        # Bar penutupan manual (hanya muncul bila ada jalur ditutup manual)
        self.manual_bar = tk.Frame(side, bg=CARD, padx=10, pady=6, highlightbackground=BORDER, highlightthickness=1)
        self.manual_lbl = tk.Label(self.manual_bar, text='', fg=RED_TEXT, bg=CARD, font=('Segoe UI', 8))
        self.manual_lbl.pack(side='left')
        buka_btn = tk.Button(
            self.manual_bar,
            text='Buka semua',
            command=self.clear_manual_closures,
            bg=PANEL,
            fg=TEXT,
            activebackground=HOVER,
            activeforeground=TEXT,
            relief='flat',
            font=('Segoe UI', 8),
            padx=8,
            pady=2,
            cursor='hand2',
            bd=0,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        buka_btn.pack(side='right')

        # Notebook ttk dengan 3 tab: Jalur, Detail A*, dan Pengujian
        self.notebook = ttk.Notebook(side, style='Minimal.TNotebook')
        self.notebook.pack(fill='both', expand=True, padx=12, pady=(0, 10))

        self.edge_table = _CleanTable(
            self.notebook,
            columns=[
                ('jalur', 'Jalur', 9, 'w', False),
                ('status', 'Status', 14, 'w', True),
                ('biaya', 'Biaya', 6, 'e', False),
            ],
            on_double_click=self._on_edge_double_click,
        )
        self.trace_table = _CleanTable(
            self.notebook,
            columns=[
                ('pos', 'Pos', 15, 'w', True),
                ('g', 'g', 6, 'e', False),
                ('h', 'h', 6, 'e', False),
                ('f', 'f', 6, 'e', False),
            ],
        )
        self.test_frame = tk.Frame(self.notebook, bg=PANEL)
        self._build_test_tab(self.test_frame)

        self.notebook.add(self.edge_table, text='Jalur')
        self.notebook.add(self.trace_table, text='Detail A*')
        self.notebook.add(self.test_frame, text='Pengujian')

        self._refresh_pill_styles()

    def _build_test_tab(self, parent: tk.Frame):
        # Bar ringkasan dan tombol Kosongkan tabel (tanpa tombol template)
        summary_bar = tk.Frame(parent, bg=PANEL, pady=6)
        summary_bar.pack(fill='x')

        self.test_summary_lbl = tk.Label(
            summary_bar,
            text='Sesuai: 0 · Tidak sesuai: 0 · Waktu proses rata-rata: -',
            fg=MUTED,
            bg=PANEL,
            font=('Segoe UI', 8),
            anchor='w',
        )
        self.test_summary_lbl.pack(side='left', fill='x', expand=True)

        clear_btn = tk.Button(
            summary_bar,
            text='Kosongkan tabel',
            command=self._clear_test_history,
            bg=CARD,
            fg=TEXT,
            activebackground=HOVER,
            activeforeground=TEXT,
            relief='flat',
            font=('Segoe UI', 8),
            padx=8,
            pady=3,
            cursor='hand2',
            bd=0,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        clear_btn.pack(side='right')

        # Tabel ttk.Treeview pencatat pengujian manual (kosong saat awal)
        tree_wrap = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        tree_wrap.pack(fill='both', expand=True)

        cols = (
            'no',
            'jam',
            'cuaca',
            'dari_ke',
            'diblokir',
            'beban_astar',
            'beban_bfs',
            'lebih_ringan',
            'hasil',
            'catatan',
            'waktu_proses',
        )
        self.test_tree = ttk.Treeview(
            tree_wrap,
            columns=cols,
            show='headings',
            style='Pengujian.Treeview',
            selectmode='browse',
        )

        col_specs = [
            ('no', 'No', 30, 'center', False),
            ('jam', 'Jam', 60, 'center', False),
            ('cuaca', 'Cuaca', 84, 'w', False),
            ('dari_ke', 'Dari → Ke', 195, 'w', False),
            ('diblokir', 'Jalur diblokir', 82, 'center', False),
            ('beban_astar', 'Beban rute A*', 88, 'e', False),
            ('beban_bfs', 'Beban rute BFS', 92, 'e', False),
            ('lebih_ringan', 'Lebih ringan', 82, 'e', False),
            ('hasil', 'Hasil', 82, 'center', False),
            ('catatan', 'Catatan', 140, 'w', True),
            ('waktu_proses', 'Waktu proses', 84, 'e', False),
        ]
        for key, title, width, anchor, stretch in col_specs:
            self.test_tree.heading(key, text=title, anchor=anchor)
            self.test_tree.column(key, width=width, minwidth=28, anchor=anchor, stretch=stretch)

        self.test_tree.tag_configure('sesuai', foreground=GREEN_TEXT)
        self.test_tree.tag_configure('tidak_sesuai', foreground=RED_TEXT)

        yscroll = ttk.Scrollbar(
            tree_wrap,
            orient='vertical',
            command=self.test_tree.yview,
            style='Minimal.Vertical.TScrollbar',
        )
        xscroll = ttk.Scrollbar(
            tree_wrap,
            orient='horizontal',
            command=self.test_tree.xview,
            style='Minimal.Horizontal.TScrollbar',
        )
        self.test_tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)

        self.test_tree.grid(row=0, column=0, sticky='nsew')
        yscroll.grid(row=0, column=1, sticky='ns')
        xscroll.grid(row=1, column=0, sticky='ew')
        tree_wrap.rowconfigure(0, weight=1)
        tree_wrap.columnconfigure(0, weight=1)

        self.test_tree.bind('<<TreeviewSelect>>', self._on_test_select)

        # Label status detail di bawah tabel saat baris diklik
        detail_box = tk.Frame(parent, bg=CARD, padx=8, pady=6, highlightbackground=BORDER, highlightthickness=1)
        detail_box.pack(fill='x', pady=(6, 0))
        self.test_detail_lbl = tk.Label(
            detail_box,
            text='Belum ada pengujian. Atur input lalu klik Jalankan.',
            fg=MUTED,
            bg=CARD,
            font=('Segoe UI', 8),
            justify='left',
            anchor='w',
            wraplength=494,
        )
        self.test_detail_lbl.pack(fill='x')

    def _refresh_test_summary(self):
        recs = list(self._test_records.values())
        sesuai = sum(1 for r in recs if r['hasil'] == 'Sesuai')
        tidak_sesuai = len(recs) - sesuai
        if recs:
            avg_ms = sum(r['waktu_proses_ms'] for r in recs) / len(recs)
            avg_txt = format_waktu_proses(avg_ms)
            fg = TEXT
        else:
            avg_txt = '-'
            fg = MUTED
        self.test_summary_lbl.config(
            text=f'Sesuai: {sesuai} · Tidak sesuai: {tidak_sesuai} · Waktu proses rata-rata: {avg_txt}',
            fg=fg,
        )

    def _on_test_select(self, _event=None):
        sel = self.test_tree.selection()
        if not sel:
            return
        rec = self._test_records.get(sel[0])
        if not rec:
            return
        cek_txt = ' · '.join(f"{c['nama']}: {c['status']}" for c in rec['cek'])
        if rec['catatan']:
            cek_txt += f" · Catatan: {rec['catatan']}"
        fg = GREEN_TEXT if rec['hasil'] == 'Sesuai' else RED_TEXT
        self.test_detail_lbl.config(text=cek_txt, fg=fg)

    def _run_manual_test(self):
        if self.result is None:
            self.run()
        skenario = self.scenario.get()
        start_id = self.label_to_id[self.start_label.get()]
        goal_id = self.label_to_id[self.goal_label.get()]
        mode_key = self.mode.get()

        res = evaluasi_kasus(start_id, goal_id, skenario, self.closed, mode=mode_key)
        no, file_path = simpan_hasil_pengujian(res)
        fmt = format_nilai_kasus(res)
        iid = f'run_{no}'
        catatan_txt = _truncate_text(fmt['catatan'], 30) if fmt['catatan'] else ''

        rec = dict(res, no=no, dari_ke=fmt['dari_ke'], file_path=str(file_path))
        self._test_records[iid] = rec
        tag = 'sesuai' if res['hasil'] == 'Sesuai' else 'tidak_sesuai'
        self.test_tree.insert(
            '',
            'end',
            iid=iid,
            values=(
                no,
                fmt['jam'],
                fmt['cuaca'],
                fmt['dari_ke'],
                fmt['jalur_diblokir'],
                fmt['beban_astar'],
                fmt['beban_bfs'],
                fmt['lebih_ringan'],
                fmt['hasil'],
                catatan_txt,
                fmt['waktu_proses'],
            ),
            tags=(tag,),
        )
        self.test_tree.selection_set(iid)
        self.test_tree.see(iid)
        self._on_test_select()
        self._refresh_test_summary()
        self.map_status.config(
            text=f"Pengujian {no}: {res['hasil']} ({fmt['waktu_proses']}) -> pengujian/{file_path.name}"
        )

    def _clear_test_history(self):
        for iid in self.test_tree.get_children():
            self.test_tree.delete(iid)
        self._test_records.clear()
        self._refresh_test_summary()
        self.test_detail_lbl.config(text='Belum ada pengujian. Atur input lalu klik Jalankan.', fg=MUTED)
        self.map_status.config(text='Tabel pengujian dikosongkan (file tetap tersimpan)')

    def _add_legend_bar(self, parent, label: str, color: str, dashed: bool):
        item = tk.Frame(parent, bg=PANEL)
        item.pack(side='left', padx=(0, 14))
        if dashed:
            tk.Frame(item, bg=color, width=6, height=3).pack(side='left')
            tk.Frame(item, bg=PANEL, width=2, height=3).pack(side='left')
            tk.Frame(item, bg=color, width=6, height=3).pack(side='left', padx=(0, 6))
        else:
            tk.Frame(item, bg=color, width=14, height=3).pack(side='left', padx=(0, 6))
        tk.Label(item, text=label, fg=MUTED, bg=PANEL, font=('Segoe UI', 9)).pack(side='left')

    def _make_card(self, parent, col: int, title: str, accent: str, pad: tuple[int, int]):
        frame = tk.Frame(parent, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        frame.grid(row=0, column=col, sticky='nsew', padx=pad)

        # Garis aksen tipis 2px di atas kartu
        tk.Frame(frame, bg=accent, height=2).pack(fill='x')

        body = tk.Frame(frame, bg=CARD, padx=12, pady=8)
        body.pack(fill='both', expand=True)

        tk.Label(body, text=title, fg=MUTED, bg=CARD, font=('Segoe UI', 9)).pack(anchor='w')
        cost_lbl = tk.Label(body, text='-', fg=TEXT, bg=CARD, font=('Segoe UI', 19, 'bold'))
        cost_lbl.pack(anchor='w', pady=(2, 2))
        meta_lbl = tk.Label(body, text='', fg=MUTED, bg=CARD, font=('Segoe UI', 8))
        meta_lbl.pack(anchor='w')
        return cost_lbl, meta_lbl

    def _set_tab(self, key: str):
        mapping = {'edges': self.edge_table, 'trace': self.trace_table, 'tests': self.test_frame}
        frame = mapping.get(key)
        if frame is not None:
            self.notebook.select(frame)

    def _refresh_pill_styles(self):
        cur_w = self.scenario.get()
        weather_active_bg = {
            'cerah': '#2d3748',
            'hujan': '#2d3748',
            'kabut': '#2d3748',
            'ekstrem': '#991b1b',
        }
        for k, btn in self.weather_buttons.items():
            active = k == cur_w
            bg_c = weather_active_bg[k] if active else BG
            fg_c = '#ffffff' if active else MUTED
            btn.config(bg=bg_c, fg=fg_c, activebackground=bg_c, activeforeground=fg_c)

        cur_m = self.mode.get()
        for k, btn in self.mode_buttons.items():
            active = k == cur_m
            bg_c = CARD if active else BG
            fg_c = TEXT if active else MUTED
            btn.config(bg=bg_c, fg=fg_c, activebackground=bg_c, activeforeground=fg_c)

    def _set_weather(self, key: str):
        self.scenario.set(key)
        self._refresh_pill_styles()
        self.run()

    def _set_mode(self, key: str):
        self.mode.set(key)
        self._refresh_pill_styles()
        self.draw_map()

    def _apply_tile_server(self, redraw=True):
        url, max_zoom, _ = TILE_SERVERS[self.map_style.get()]
        self.map_widget.set_tile_server(url, max_zoom=max_zoom)
        if redraw and self.result:
            self.draw_map()

    def recenter_map(self):
        self.map_widget.set_zoom(ARJUNO_MIN_ZOOM)
        self.map_widget.set_position(*ARJUNO_CENTER)

    def reset(self):
        self.closed.clear()
        self.scenario.set('ekstrem')
        self.start_label.set(self.id_to_label[DEFAULT_START])
        self.goal_label.set(self.id_to_label[DEFAULT_GOAL])
        self.mode.set('both')
        self.map_style.set('Hybrid')
        self._refresh_pill_styles()
        self._apply_tile_server(redraw=False)
        self.recenter_map()
        self.map_status.config(text='Simulasi direset ke skenario awal')
        self.run()

    def run(self):
        start_id = self.label_to_id[self.start_label.get()]
        goal_id = self.label_to_id[self.goal_label.get()]
        self.result = simulate(self.scenario.get(), start_id, goal_id, self.closed)
        r = self.result
        a, b = r['astar'], r['bfs']

        if a['found']:
            self.astar_cost_lbl.config(text=f"{a['cost']:g}")
            meta = f"{a['steps']} langkah"
            if b['found'] and b['cost']:
                pct = (b['cost'] - a['cost']) / b['cost'] * 100.0
                if pct > 0:
                    meta = f"{a['steps']} langkah, hemat {pct:.0f}%"
            self.astar_meta_lbl.config(text=meta)
        else:
            self.astar_cost_lbl.config(text='-')
            self.astar_meta_lbl.config(text='Tidak ada rute')

        if b['found']:
            self.bfs_cost_lbl.config(text=f"{b['cost']:g}")
            self.bfs_meta_lbl.config(text=f"{b['steps']} langkah")
        else:
            self.bfs_cost_lbl.config(text='-')
            self.bfs_meta_lbl.config(text='Tidak ada rute')

        blocked_n = sum(1 for e in r['edges'] if e['blocked'])
        self.blocked_badge.config(text=f"{blocked_n} dari {len(r['edges'])} jalur ditutup")

        if self.closed:
            self.manual_lbl.config(text=f'{len(self.closed)} jalur ditutup manual')
            self.manual_bar.pack(fill='x', padx=12, pady=(0, 8), before=self.notebook)
        else:
            self.manual_bar.pack_forget()

        self._fill_edge_table(r)
        self._fill_trace_table(r)
        self.draw_map()

    def _edge_status_info(self, edge) -> tuple[str, str]:
        if edge['manual_closed']:
            return 'Manual', RED_TEXT
        if edge['blocked']:
            reasons = [HAZARD_LABELS[f] for f in edge['facts'] if f in HAZARD_LABELS]
            label = ', '.join(reasons) if reasons else 'Ditutup'
            return label, RED_TEXT
        if edge['penalty'] > 0:
            return 'Aman, waspada', AMBER
        return 'Aman', GREEN_TEXT

    def _fill_edge_table(self, r):
        a_pairs = (
            {frozenset((u, v)) for u, v in zip(r['astar']['path'], r['astar']['path'][1:])}
            if r['astar']['found']
            else set()
        )
        ordered = sorted(
            r['edges'],
            key=lambda e: (not e['blocked'], frozenset((e['u'], e['v'])) not in a_pairs, e['id']),
        )
        rows = []
        for e in ordered:
            status_txt, status_fg = self._edge_status_info(e)
            cost_txt = '-' if e['blocked'] else f"{e['cost']:g}"
            rows.append(
                (
                    [
                        (f"{e['u']} – {e['v']}", TEXT),
                        (status_txt, status_fg),
                        (cost_txt, MUTED),
                    ],
                    (e['u'], e['v']),
                )
            )
        self.edge_table.set_rows(rows)

    def _fill_trace_table(self, r):
        rows = []
        for step in r['astar']['trace']:
            pid = step['node']
            label = f"{pid} {SHORT_NAMES.get(pid, '')}".strip()
            rows.append(
                (
                    [
                        (label, TEXT),
                        (f"{step['g']:.1f}", MUTED),
                        (f"{step['h']:.2f}", MUTED),
                        (f"{step['f']:.2f}", TEXT),
                    ],
                    pid,
                )
            )
        self.trace_table.set_rows(rows)

    def _on_edge_double_click(self, payload):
        u, v = payload
        self.toggle(u, v)

    def toggle(self, u: str, v: str):
        pair = frozenset((u, v))
        if pair in self.closed:
            self.closed.remove(pair)
            msg = f'{u} – {v} dibuka'
        else:
            self.closed.add(pair)
            msg = f'{u} – {v} ditutup manual'
        self.run()
        edge = next(e for e in self.result['edges'] if {e['u'], e['v']} == {u, v})
        if pair not in self.closed and edge['blocked']:
            msg = f'{u} – {v} tetap ditutup oleh cuaca'
        self.map_status.config(text=msg)

    def clear_manual_closures(self):
        self.closed.clear()
        self.map_status.config(text='Penutupan manual dibersihkan')
        self.run()

    def _on_marker_click(self, marker):
        pos = POS_DATA[marker.data]
        self.map_status.config(text=f"{pos.id_pos} {pos.nama_pos}, {pos.elevasi_mdpl} mdpl")

    def _on_path_click(self, path_obj):
        if path_obj.data:
            u, v = path_obj.data
            self.toggle(u, v)

    def _set_dashed(self, path_obj):
        canvas_line = getattr(path_obj, 'canvas_line', None)
        if canvas_line is not None:
            try:
                self.map_widget.canvas.itemconfigure(canvas_line, dash=(8, 6))
            except tk.TclError:
                return

    def destroy(self):
        if self._anim_after_id is not None:
            try:
                self.after_cancel(self._anim_after_id)
            except tk.TclError:
                pass
            self._anim_after_id = None
        self._anim_gen += 1
        super().destroy()

    def _raise_markers(self):
        canvas = self.map_widget.canvas
        for item in self._fading:
            p = item['path']
            if not p.deleted and getattr(p, 'canvas_line', None) is not None:
                try:
                    canvas.lift(p.canvas_line)
                except tk.TclError:
                    return
        for p in self._route_paths:
            if not p.deleted and getattr(p, 'canvas_line', None) is not None:
                try:
                    canvas.lift(p.canvas_line)
                except tk.TclError:
                    return
        self.map_widget.manage_z_order()

    def _start_route_anim(self, specs: list[dict]):
        if self._anim_after_id is not None:
            try:
                self.after_cancel(self._anim_after_id)
            except tk.TclError:
                pass
            self._anim_after_id = None

        self._anim_gen += 1
        gen = self._anim_gen

        if self._route_paths:
            for p in self._route_paths:
                p.command = None
                self._fading.append(dict(path=p, color=p.path_color, frame=0))
            self._route_paths.clear()

        self._anim_specs = specs
        self._anim_frame(gen, 1)

    def _anim_frame(self, gen: int, frame: int):
        if gen != self._anim_gen:
            return
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return

        for p in self._route_paths:
            p.delete()
        self._route_paths.clear()

        if self._anim_specs:
            progress = ease_out_cubic(min(1.0, frame / ROUTE_FRAMES))
            for spec in self._anim_specs:
                for seg_idx, seg_pts in partial_segments(spec['segments'], progress):
                    u = spec['path'][seg_idx]
                    v = spec['path'][seg_idx + 1]
                    p = self.map_widget.set_path(
                        seg_pts,
                        color=spec['color'],
                        width=spec['width'],
                        command=self._on_path_click,
                        data=(u, v),
                    )
                    self._route_paths.append(p)

        still_fading = []
        for item in self._fading:
            item['frame'] += 1
            p = item['path']
            if p.deleted:
                continue
            if item['frame'] >= FADE_FRAMES:
                p.delete()
                continue
            alpha = 1.0 - (item['frame'] / FADE_FRAMES)
            faded = blend_hex(item['color'], BG, alpha)
            p.path_color = faded
            if getattr(p, 'canvas_line', None) is not None:
                try:
                    self.map_widget.canvas.itemconfigure(p.canvas_line, fill=faded)
                except tk.TclError:
                    p.delete()
                    continue
            still_fading.append(item)
        self._fading = still_fading

        self._raise_markers()

        growing = bool(self._anim_specs) and frame < ROUTE_FRAMES
        if growing or self._fading:
            next_frame = frame + 1 if growing else ROUTE_FRAMES
            self._anim_after_id = self.after(FRAME_MS, lambda g=gen, f=next_frame: self._anim_frame(g, f))
        else:
            self._anim_after_id = None

    def draw_map(self):
        if not self.result:
            return
        for p in self._base_paths:
            p.delete()
        self._base_paths.clear()
        self.map_widget.delete_all_marker()
        self._marker_icons.clear()

        _, _, text_color = TILE_SERVERS[self.map_style.get()]
        mode = self.mode.get()
        a_path = self.result['astar']['path'] if self.result['astar']['found'] else []
        b_path = self.result['bfs']['path'] if self.result['bfs']['found'] else []

        show_astar = mode in ('astar', 'both')
        show_bfs = mode in ('bfs', 'both')

        # Layer 1: Jalur terbuka dasar (polyline geometri, tanpa animasi)
        for e in self.result['edges']:
            if e['blocked']:
                continue
            p = self.map_widget.set_path(
                get_edge_points(e['u'], e['v']),
                color=SLATE,
                width=2,
                command=self._on_path_click,
                data=(e['u'], e['v']),
            )
            self._base_paths.append(p)

        # Layer 2: Jalur ditutup (merah putus-putus polyline geometri, tanpa animasi)
        for e in self.result['edges']:
            if not e['blocked']:
                continue
            p = self.map_widget.set_path(
                get_edge_points(e['u'], e['v']),
                color=RED,
                width=3,
                command=self._on_path_click,
                data=(e['u'], e['v']),
            )
            self._set_dashed(p)
            self._base_paths.append(p)

        # Layer 3: Titik pos ringkas (tetap di atas garis selama animasi)
        start_id, goal_id = self.result['start'], self.result['goal']
        a_nodes = set(a_path) if show_astar else set()
        b_nodes = set(b_path) if show_bfs else set()

        for pid in POS_DATA:
            pos = POS_DATA[pid]
            if pid in a_nodes:
                fill_c = GREEN
            elif pid in b_nodes:
                fill_c = AMBER
            else:
                fill_c = SLATE

            is_endpoint = pid in (start_id, goal_id)
            ring_c = TEXT if is_endpoint else BG
            icon = _make_node_icon(fill_c, ring_c, size=18 if is_endpoint else 13)
            self._marker_icons.append(icon)

            self.map_widget.set_marker(
                pos.latitude,
                pos.longitude,
                text=pid,
                text_color=text_color,
                font=('Segoe UI', 9, 'bold'),
                icon=icon,
                icon_anchor='center',
                command=self._on_marker_click,
                data=pid,
            )

        # Layer 4: Animasi rute BFS & A* tumbuh mengikuti polyline geometri dari awal ke tujuan
        specs = []
        if show_bfs and len(b_path) >= 2:
            specs.append(
                dict(
                    path=list(b_path),
                    segments=[get_edge_points(u, v) for u, v in zip(b_path, b_path[1:])],
                    color=AMBER,
                    width=7 if show_astar else 5,
                )
            )
        if show_astar and len(a_path) >= 2:
            specs.append(
                dict(
                    path=list(a_path),
                    segments=[get_edge_points(u, v) for u, v in zip(a_path, a_path[1:])],
                    color=GREEN,
                    width=4 if show_bfs else 5,
                )
            )
        self._start_route_anim(specs)

    def export(self):
        path = filedialog.asksaveasfilename(
            defaultextension='.json',
            filetypes=[('JSON', '*.json')],
            initialfile=f"evakuasi_arjuno_{self.scenario.get()}.json",
        )
        if path:
            try:
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump(self.result, f, ensure_ascii=False, indent=2)
                self.map_status.config(text='Hasil simulasi disimpan')
            except OSError as e:
                messagebox.showerror('Gagal', str(e))


def launch():
    Dashboard().mainloop()
