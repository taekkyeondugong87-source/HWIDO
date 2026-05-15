"""v32.2 PDF graph visualization verification (8 steps)."""
from __future__ import annotations

import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

RESULTS = []


def step(n: int, name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((n, name, ok, detail))
    tag = "OK" if ok else "FAIL"
    d = (detail or "").encode("ascii", "replace").decode("ascii")
    print(f"[{tag}] {n:02d} {name}" + (f" - {d}" if d else ""))


def main() -> int:
    t0 = time.time()
    db = os.path.join(ROOT, "hwido_agi_memory.db")
    if not os.path.isfile(db):
        db = os.path.join(tempfile.gettempdir(), "hwido_v322_verify.db")

    class MM:
        def __init__(self, path: str):
            self.db_path = path
            self._kv = {}

        def get_system_kv(self, k, d=""):
            return self._kv.get(k, d)

        def set_system_kv(self, k, v):
            self._kv[k] = v

    mm = MM(db)

    try:
        import hwido_pdf_graph_viz as viz

        step(1, "import hwido_pdf_graph_viz", True, "v32.2 ok")
    except Exception as e:
        step(1, "import hwido_pdf_graph_viz", False, str(e))
        return 1

    ok_deps, dep_msg = viz.check_viz_dependencies()
    if not ok_deps:
        for i in range(2, 9):
            step(i, f"skip (deps)", False, dep_msg)
        print(f"\nSUMMARY OK=1 FAIL=7 — install: {dep_msg}")
        return 1

    from hwido_pdf_knowledge_router import ensure_pdf_graph_tables, migrate_chunk_hashes_created_ts

    ensure_pdf_graph_tables(db)
    migrate_chunk_hashes_created_ts(db, mm)

    v = viz.PDFGraphVisualizer(mm)
    try:
        G = v.build_networkx_graph(max_nodes=200)
        import networkx as nx

        step(2, "build_networkx_graph", isinstance(G, nx.Graph), f"nodes={G.number_of_nodes()}")
        n_nodes = G.number_of_nodes()
    except Exception as e:
        step(2, "build_networkx_graph", False, str(e))
        n_nodes = 0
        G = None

    if G is not None and G.number_of_nodes() > 0:
        metrics = v.compute_node_metrics(G)
        sample = next(iter(metrics.values()), {})
        m_ok = all(
            k in sample
            for k in (
                "degree_centrality",
                "betweenness_centrality",
                "clustering_coefficient",
            )
        )
        step(3, "compute_node_metrics", m_ok)
    else:
        step(3, "compute_node_metrics", False, "no graph")

    out_dir = os.path.join(tempfile.gettempdir(), "hwido_v322_test")
    os.makedirs(out_dir, exist_ok=True)
    html_path = os.path.join(out_dir, "test_graph.html")
    html_ok = False
    html_size = 0
    stats = {}
    if G is not None and G.number_of_nodes() > 0:
        try:
            v.render_plotly_html(G, html_path)
            html_size = os.path.getsize(html_path) if os.path.isfile(html_path) else 0
            html_ok = html_size > 10_000
            stats = v._last_stats or {}
        except Exception as e:
            step(4, "render_plotly_html", False, str(e))
    else:
        step(4, "render_plotly_html", False, "no graph")
    if G is not None and G.number_of_nodes() > 0:
        step(4, "render_plotly_html", html_ok, f"{html_size} bytes")

    step(5, "HUD !그래프 path", callable(viz.run_graph_viz_command))

    from hwido_natural_intent import detect_natural_intent, natural_intent_to_command

    nat = detect_natural_intent("지식 그래프 보여줘")
    step(
        6,
        "natural graph_viz",
        nat == "graph_viz" and natural_intent_to_command(nat) == "!그래프",
        nat or "",
    )

    dash_path = os.path.join(out_dir, "consciousness.html")
    dash_ok = False
    dash_detail = ""
    try:
        v.build_consciousness_dashboard(dash_path)
        dsize = os.path.getsize(dash_path) if os.path.isfile(dash_path) else 0
        dash_ok = dsize > 5000
        dash_detail = f"{dsize} bytes"
    except Exception as e:
        dash_detail = str(e)
    step(7, "consciousness dashboard", dash_ok, dash_detail)

    temporal_path = os.path.join(out_dir, "temporal.html")
    temporal_ok = False
    temporal_detail = ""
    try:
        migrate_chunk_hashes_created_ts(db, mm)
        v.build_temporal_animation(temporal_path)
        tsize = os.path.getsize(temporal_path) if os.path.isfile(temporal_path) else 0
        temporal_ok = tsize > 5000
        temporal_detail = f"{tsize} bytes"
    except Exception as e:
        temporal_detail = str(e)
    step(8, "temporal animation", temporal_ok, temporal_detail)

    fails = sum(1 for _, _, ok, _ in RESULTS if not ok)
    ok_n = len(RESULTS) - fails
    print(f"\nSUMMARY OK={ok_n} FAIL={fails} min={(time.time()-t0)/60:.2f}")
    if stats:
        print(
            f"GRAPH_STATS nodes={stats.get('nodes')} edges={stats.get('edges')} "
            f"lcc={stats.get('largest_component')}"
        )
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
