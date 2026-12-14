"""Forward chaining positif sampai fixed point, dilanjutkan aturan R5.

Negasi R5 dievaluasi setelah inferensi bahaya selesai (stratified negation),
agar sisi yang belakangan ditutup tidak terlanjur diberi penalti kecepatan.
"""
from .knowledge_base import EDGES, FOG_PENALTY, NODES, POS_DATA

RULES = [
    ('R1', {'hujan_lebat', 'medan_curam'}, 'risiko_longsor'),
    ('R2', {'hujan_lebat', 'jalur_sungai'}, 'risiko_banjir_bandang'),
    ('R3', {'kabut_tebal', 'tepi_jurang'}, 'risiko_tersesat_jatuh'),
    ('R4', {'risiko_longsor'}, 'JALUR_DITUTUP'),
    ('R4', {'risiko_banjir_bandang'}, 'JALUR_DITUTUP'),
    ('R4', {'risiko_tersesat_jatuh'}, 'JALUR_DITUTUP'),
]


def infer(facts):
    """Menjalankan inferensi Forward Chaining (R1-R4 fixed point + R5 stratified negation)."""
    known, trace = set(facts), []
    changed = True
    while changed:
        changed = False
        for rule, premises, conclusion in RULES:
            if premises <= known and conclusion not in known:
                known.add(conclusion)
                trace.append(f'{rule}: {" AND ".join(sorted(premises))} → {conclusion}')
                changed = True
    penalty = 0.0
    if 'JALUR_DITUTUP' not in known and 'kabut_tebal' in known:
        penalty = float(FOG_PENALTY)
        known.add('PENALTI_KECEPATAN')
        trace.append(f'R5: kabut_tebal AND NOT JALUR_DITUTUP → penalti +{penalty:g}')
    return known, trace, penalty


def build_safe_graph(rain=False, fog=False, manual_closed=(), edges=None):
    """Membangun graf aman hasil penyaringan Forward Chaining beserta laporan tiap segmen."""
    graph = {n: [] for n in NODES}
    reports = []
    manual_set = {frozenset(pair) for pair in manual_closed}
    for edge in EDGES if edges is None else edges:
        facts = set(edge.facts)
        if rain:
            facts.add('hujan_lebat')
        if fog:
            facts.add('kabut_tebal')
        is_manual = frozenset((edge.u, edge.v)) in manual_set
        if is_manual:
            facts.add('JALUR_DITUTUP')

        inferred, trace, penalty = infer(facts)
        blocked = 'JALUR_DITUTUP' in inferred
        if is_manual:
            trace.insert(0, 'MANUAL: jalur ditutup oleh operator simulasi SAR')

        cost = round(edge.distance + edge.terrain_cost + penalty, 4)
        reports.append(
            dict(
                id=edge.edge_id,
                u=edge.u,
                v=edge.v,
                u_name=POS_DATA[edge.u].nama_pos if edge.u in POS_DATA else edge.u,
                v_name=POS_DATA[edge.v].nama_pos if edge.v in POS_DATA else edge.v,
                description=edge.description,
                distance=edge.distance,
                terrain=edge.terrain_cost,
                penalty=penalty,
                cost=cost,
                blocked=blocked,
                manual_closed=is_manual,
                facts=sorted(inferred),
                trace=trace,
            )
        )
        if not blocked:
            graph[edge.u].append((edge.v, cost))
            graph[edge.v].append((edge.u, cost))
    return graph, reports
