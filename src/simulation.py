"""Orkestrasi simulasi Forward Chaining + A* Search vs BFS pada Gunung Arjuno."""
from .knowledge_base import (
    DEFAULT_GOAL,
    DEFAULT_START,
    MOUNTAIN_NAME,
    POS_DATA,
    SCENARIOS,
)
from .reasoning_engine import build_safe_graph
from .search_agent import astar, bfs


def simulate(scenario='ekstrem', start=DEFAULT_START, goal=DEFAULT_GOAL, manual_closed=()):
    """Menjalankan simulasi lengkap untuk skenario cuaca dan pasangan pos tertentu."""
    if scenario not in SCENARIOS:
        raise ValueError(f'Skenario tidak dikenal: {scenario}')
    rain, fog = SCENARIOS[scenario]
    graph, reports = build_safe_graph(rain, fog, manual_closed)
    start_pos = POS_DATA.get(start)
    goal_pos = POS_DATA.get(goal)
    return dict(
        mountain=MOUNTAIN_NAME,
        scenario=scenario,
        weather=dict(hujan_lebat=rain, kabut_tebal=fog),
        start=start,
        start_name=start_pos.nama_pos if start_pos else start,
        goal=goal,
        goal_name=goal_pos.nama_pos if goal_pos else goal,
        heuristic='Haversine (km)',
        edges=reports,
        astar=astar(graph, start, goal),
        bfs=bfs(graph, start, goal),
    )
