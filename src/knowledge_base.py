"""Basis pengetahuan Gunung Arjuno (Jawa Timur) berbasis dataset CSV & GeoJSON eksternal.

Memuat koordinat GPS pos pendakian dari ``data/dataset_pos_arjuno.csv``,
segmen jalur evakuasi dari ``data/dataset_jalur_arjuno.csv`` menggunakan pandas,
serta geometri polyline jalur dari ``data/geometri_jalur.geojson``.
Heuristic A* menggunakan jarak great-circle Haversine (km) yang admissible dan
konsisten karena setiap segmen jalur memiliki ``distance >= haversine_km(u, v)``.
"""
from dataclasses import dataclass
import json
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

import pandas as pd

EARTH_RADIUS_KM = 6371.0
DATA_DIR = Path(__file__).resolve().parent.parent / 'data'
POS_CSV_PATH = DATA_DIR / 'dataset_pos_arjuno.csv'
JALUR_CSV_PATH = DATA_DIR / 'dataset_jalur_arjuno.csv'
GEOMETRI_GEOJSON_PATH = DATA_DIR / 'geometri_jalur.geojson'

MOUNTAIN_NAME = 'Gunung Arjuno (Jawa Timur)'
DEFAULT_START = 'P01'
DEFAULT_GOAL = 'P08'


@dataclass(frozen=True)
class Pos:
    id_pos: str
    nama_pos: str
    latitude: float
    longitude: float
    elevasi_mdpl: int
    tipe_pos: str
    sumber_koordinat: str = ''
    status_verifikasi: str = 'belum_terverifikasi'


@dataclass(frozen=True)
class Edge:
    u: str
    v: str
    distance: float
    terrain_cost: float = 0.0
    facts: frozenset = frozenset()
    edge_id: str = ''
    description: str = ''


def _parse_facts(raw_value) -> frozenset:
    """Mengurai kolom fakta_medan (kosong atau dipisahkan ';' / ',') menjadi frozenset."""
    if pd.isna(raw_value):
        return frozenset()
    text = str(raw_value).strip()
    if not text:
        return frozenset()
    tokens = [part.strip() for chunk in text.split(';') for part in chunk.split(',')]
    return frozenset(tok for tok in tokens if tok)


def load_dataset(pos_csv: Path = POS_CSV_PATH, jalur_csv: Path = JALUR_CSV_PATH):
    """Membaca dataset pos dan jalur Gunung Arjuno dari file CSV menggunakan pandas."""
    pos_df = pd.read_csv(pos_csv)
    jalur_df = pd.read_csv(jalur_csv)

    required_pos_cols = {'id_pos', 'nama_pos', 'latitude', 'longitude', 'elevasi_mdpl', 'tipe_pos'}
    missing_pos = required_pos_cols - set(pos_df.columns)
    if missing_pos:
        raise ValueError(f'Kolom wajib tidak ditemukan pada {pos_csv.name}: {sorted(missing_pos)}')

    required_edge_cols = {'pos_asal', 'pos_tujuan', 'jarak_km', 'beban_medan', 'fakta_medan'}
    missing_edge = required_edge_cols - set(jalur_df.columns)
    if missing_edge:
        raise ValueError(f'Kolom wajib tidak ditemukan pada {jalur_csv.name}: {sorted(missing_edge)}')

    has_sumber = 'sumber_koordinat' in pos_df.columns
    has_status = 'status_verifikasi' in pos_df.columns
    pos_data: dict[str, Pos] = {}
    for row in pos_df.itertuples(index=False):
        pos_id = str(row.id_pos).strip()
        sumber = str(row.sumber_koordinat).strip() if has_sumber and not pd.isna(row.sumber_koordinat) else ''
        status = (
            str(row.status_verifikasi).strip()
            if has_status and not pd.isna(row.status_verifikasi)
            else 'belum_terverifikasi'
        )
        pos_data[pos_id] = Pos(
            id_pos=pos_id,
            nama_pos=str(row.nama_pos).strip(),
            latitude=float(row.latitude),
            longitude=float(row.longitude),
            elevasi_mdpl=int(row.elevasi_mdpl),
            tipe_pos=str(row.tipe_pos).strip(),
            sumber_koordinat=sumber,
            status_verifikasi=status,
        )

    edges: list[Edge] = []
    has_id = 'id_jalur' in jalur_df.columns
    has_desc = 'keterangan' in jalur_df.columns
    for idx, row in enumerate(jalur_df.itertuples(index=False), start=1):
        u = str(row.pos_asal).strip()
        v = str(row.pos_tujuan).strip()
        if u not in pos_data or v not in pos_data:
            raise ValueError(f'Segmen jalur ({u} <-> {v}) merujuk pos yang tidak terdaftar di {pos_csv.name}')
        edge_id = str(row.id_jalur).strip() if has_id and not pd.isna(row.id_jalur) else f'J{idx:02d}'
        description = str(row.keterangan).strip() if has_desc and not pd.isna(row.keterangan) else ''
        edges.append(
            Edge(
                u=u,
                v=v,
                distance=float(row.jarak_km),
                terrain_cost=float(row.beban_medan),
                facts=_parse_facts(row.fakta_medan),
                edge_id=edge_id,
                description=description,
            )
        )

    return pos_data, edges


def load_geometries(geojson_path: Path = GEOMETRI_GEOJSON_PATH) -> dict[tuple[str, str], list[tuple[float, float]]]:
    """Memuat geometri polyline tiap segmen dari GeoJSON menjadi pasangan (lat, lon)."""
    if not geojson_path.exists():
        return {}
    raw = json.loads(geojson_path.read_text(encoding='utf-8'))
    geometries: dict[tuple[str, str], list[tuple[float, float]]] = {}
    for feat in raw.get('features', []):
        props = feat.get('properties', {})
        geom = feat.get('geometry', {})
        u = str(props.get('pos_asal', '')).strip()
        v = str(props.get('pos_tujuan', '')).strip()
        coords = geom.get('coordinates', [])
        if u and v and geom.get('type') == 'LineString' and len(coords) >= 2:
            # Konversi GeoJSON [lon, lat] -> (lat, lon) untuk peta
            geometries[(u, v)] = [(float(pt[1]), float(pt[0])) for pt in coords]
    return geometries


POS_DATA, EDGES = load_dataset()
EDGE_GEOMETRIES = load_geometries()

# Kompatibilitas struktur ringkas: id_pos -> (nama_pos, latitude, longitude, elevasi_mdpl, tipe_pos)
NODES = {
    pid: (p.nama_pos, p.latitude, p.longitude, p.elevasi_mdpl, p.tipe_pos)
    for pid, p in POS_DATA.items()
}

BASECAMPS = [pid for pid, p in POS_DATA.items() if p.tipe_pos == 'basecamp']

SCENARIOS = {
    'cerah': (False, False),
    'hujan': (True, False),
    'kabut': (False, True),
    'ekstrem': (True, True),
}

FOG_PENALTY = 1.0


def get_edge_points(u: str, v: str) -> list[tuple[float, float]]:
    """Mengembalikan polyline (lat, lon) terarah dari ``u`` ke ``v``."""
    if (u, v) in EDGE_GEOMETRIES:
        return list(EDGE_GEOMETRIES[(u, v)])
    if (v, u) in EDGE_GEOMETRIES:
        return list(reversed(EDGE_GEOMETRIES[(v, u)]))
    pu, pv = POS_DATA[u], POS_DATA[v]
    return [(pu.latitude, pu.longitude), (pv.latitude, pv.longitude)]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Menghitung jarak garis lurus permukaan bumi (great-circle) dalam kilometer."""
    rlat1, rlon1, rlat2, rlon2 = map(radians, (lat1, lon1, lat2, lon2))
    dlat = rlat2 - rlat1
    dlon = rlon2 - rlon1
    a = sin(dlat / 2) ** 2 + cos(rlat1) * cos(rlat2) * sin(dlon / 2) ** 2
    return 2.0 * EARTH_RADIUS_KM * asin(sqrt(a))


def heuristic(node: str, goal: str = DEFAULT_GOAL) -> float:
    """Heuristic Haversine (km) antar koordinat GPS pos Gunung Arjuno.

    Setiap sisi memiliki jarak aktual (km) >= jarak Haversine garis lurus, dengan
    beban medan >= 0 dan penalti kabut >= 0. Berdasarkan ketaksamaan segitiga
    pada permukaan bola, h(node, goal) bersifat admissible dan konsisten untuk
    semua pasangan pos, skenario cuaca, serta penutupan jalur manual.
    """
    src = POS_DATA[node]
    dst = POS_DATA[goal]
    return haversine_km(src.latitude, src.longitude, dst.latitude, dst.longitude)


def format_pos_label(pos_id: str) -> str:
    """Format label tampilan pos, mis. 'P01 - Puncak Arjuno (Ogal-Agil)'."""
    pos = POS_DATA[pos_id]
    return f'{pos.id_pos} - {pos.nama_pos}'
