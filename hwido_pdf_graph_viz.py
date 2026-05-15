"""hwido_pdf_graph_viz.py — v32.2 PDF 지식 그래프·의식 흐름 시각화."""
from __future__ import annotations

import json
import logging
import os
import random
import sqlite3
import time
import webbrowser
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

logger = logging.getLogger("HwidoPdfGraphViz")

_AXIS_COLORS: Dict[str, str] = {
    "deep_work": "#2563eb",
    "habit_loop": "#16a34a",
    "sleep_science": "#7c3aed",
    "growth_mindset": "#ea580c",
}
_KOREAN_AXIS_PREFIX = "korean_"
_DEFAULT_AXIS_COLOR = "#6b7280"

_DEPS_OK: Optional[bool] = None
_DEPS_MSG = ""


def _viz_on() -> bool:
    return (os.getenv("HWIDO_PDF_GRAPH_VIZ", "1") or "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _max_nodes() -> int:
    try:
        return max(10, int(os.getenv("HWIDO_VIZ_MAX_NODES", "500") or "500"))
    except (TypeError, ValueError):
        return 500


def _min_similarity() -> float:
    try:
        floor = float(os.getenv("HWIDO_VIZ_MIN_SIMILARITY", "0.45") or "0.45")
    except (TypeError, ValueError):
        floor = 0.45
    try:
        from hwido_pdf_knowledge_router import _adaptive_sim_threshold

        return min(floor, _adaptive_sim_threshold("auto"))
    except Exception:
        return floor


def _temporal_days_default() -> int:
    try:
        return max(1, int(os.getenv("HWIDO_VIZ_TEMPORAL_DAYS", "7") or "7"))
    except (TypeError, ValueError):
        return 7


def _output_base_dir() -> str:
    custom = (os.getenv("HWIDO_VIZ_OUTPUT_DIR") or "").strip()
    if custom:
        return os.path.expandvars(custom)
    return os.path.join(os.path.expanduser("~"), "Desktop", "hwido_viz")


def _auto_open_browser() -> bool:
    return (os.getenv("HWIDO_VIZ_AUTO_OPEN", "1") or "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def check_viz_dependencies() -> Tuple[bool, str]:
    global _DEPS_OK, _DEPS_MSG
    if _DEPS_OK is not None:
        return _DEPS_OK, _DEPS_MSG
    missing: List[str] = []
    try:
        import networkx  # noqa: F401
    except ImportError:
        missing.append("networkx")
    try:
        import plotly  # noqa: F401
    except ImportError:
        missing.append("plotly")
    try:
        import pandas  # noqa: F401
    except ImportError:
        missing.append("pandas")
    if missing:
        _DEPS_OK = False
        _DEPS_MSG = "py -m pip install networkx plotly pandas"
        return False, _DEPS_MSG
    _DEPS_OK = True
    _DEPS_MSG = ""
    return True, ""


def axis_color(axis: str) -> str:
    ax = (axis or "general").strip().lower()
    if ax in _AXIS_COLORS:
        return _AXIS_COLORS[ax]
    if ax.startswith(_KOREAN_AXIS_PREFIX):
        return "#dc2626"
    return _DEFAULT_AXIS_COLOR


def _connect(db_path: str) -> sqlite3.Connection:
    return sqlite3.connect(db_path, timeout=15)


def _node_label(hash_id: str, axis: str, ref_count: int) -> str:
    h = (hash_id or "")[:8]
    return f"{h}… ({axis or 'general'}) r{ref_count}"


def _hover_preview(hash_id: str, axis: str, first_pdf: str, ref_count: int) -> str:
    pdf = (first_pdf or "")[:120]
    return (
        f"<b>{hash_id[:16]}…</b><br>"
        f"축: {axis or 'general'}<br>"
        f"ref: {ref_count}<br>"
        f"출처: {pdf or '(미상)'}<br>"
        f"<i>청크 본문은 해시만 저장됩니다.</i>"
    )


def pdf_viz_neural_network_line(memory_mgr: Any) -> str:
    """!본성 보고용 지식 신경망 한 줄."""
    if memory_mgr is None:
        return ""
    try:
        raw = memory_mgr.get_system_kv("viz_last_graph_stats", "") or ""
        if not raw:
            return ""
        st = json.loads(raw)
        n = int(st.get("nodes", 0) or 0)
        m = int(st.get("edges", 0) or 0)
        if n <= 0:
            return ""
        return f"내 지식 신경망은 노드 {n}개·엣지 {m}개로 자라났어요."
    except Exception:
        return ""


def persist_graph_stats(memory_mgr: Any, stats: Dict[str, Any]) -> None:
    if memory_mgr is None:
        return
    try:
        memory_mgr.set_system_kv(
            "viz_last_graph_stats",
            json.dumps(stats, ensure_ascii=False),
        )
    except Exception as e:
        logger.debug(f"[PdfViz] stats kv: {e}")


class PDFGraphVisualizer:
    def __init__(self, memory_mgr: Any) -> None:
        self.memory_mgr = memory_mgr
        self.db_path = str(getattr(memory_mgr, "db_path", "") or "")
        self._last_stats: Dict[str, Any] = {}
        self._last_warning = ""

    @property
    def last_warning(self) -> str:
        return self._last_warning

    def _ensure_tables(self) -> None:
        from hwido_pdf_knowledge_router import (
            ensure_pdf_graph_tables,
            migrate_chunk_hashes_created_ts,
        )

        ensure_pdf_graph_tables(self.db_path)
        migrate_chunk_hashes_created_ts(self.db_path, self.memory_mgr)

    def build_networkx_graph(
        self,
        min_similarity: Optional[float] = None,
        max_nodes: Optional[int] = None,
    ) -> Any:
        import networkx as nx

        ok, msg = check_viz_dependencies()
        if not ok:
            raise RuntimeError(msg)

        self._ensure_tables()
        min_sim = min_similarity if min_similarity is not None else _min_similarity()
        cap = max_nodes if max_nodes is not None else _max_nodes()

        conn = _connect(self.db_path)
        try:
            nodes_raw = conn.execute(
                "SELECT hash, first_pdf, axis, ref_count, created_ts FROM chunk_hashes"
            ).fetchall()
            edges_raw = conn.execute(
                "SELECT chunk_a, chunk_b, similarity, shared_axes FROM chunk_edges "
                "WHERE similarity >= ?",
                (min_sim,),
            ).fetchall()
        finally:
            conn.close()

        if not nodes_raw:
            raise RuntimeError("PDF 학습 데이터 부족, 자율 학습 1시간 후 재시도")

        G = nx.Graph()
        node_meta: Dict[str, Dict[str, Any]] = {}
        for h, pdf, axis, ref, ts in nodes_raw:
            node_meta[h] = {
                "axis": axis or "general",
                "first_pdf": pdf or "",
                "ref_count": int(ref or 1),
                "created_ts": float(ts) if ts is not None else None,
            }
            G.add_node(h)

        for ha, hb, sim, shared in edges_raw:
            if ha in node_meta and hb in node_meta:
                G.add_edge(ha, hb, weight=float(sim or 0), shared_axes=shared or "")

        if G.number_of_nodes() > cap:
            deg = sorted(G.degree(), key=lambda x: x[1], reverse=True)
            keep = {n for n, _ in deg[:cap]}
            G = G.subgraph(keep).copy()
            self._last_warning = (
                f"노드 {len(nodes_raw)}개 중 degree 상위 {cap}개만 표시했어요."
            )

        for n in G.nodes():
            meta = node_meta.get(n, {})
            G.nodes[n].update(meta)
        self._node_meta = node_meta
        return G

    def compute_node_metrics(self, G: Any) -> Dict[str, Dict[str, float]]:
        import networkx as nx

        if G.number_of_nodes() == 0:
            return {}
        deg = nx.degree_centrality(G)
        bet = nx.betweenness_centrality(G) if G.number_of_nodes() <= 400 else {}
        if not bet and G.number_of_nodes() > 0:
            bet = {n: 0.0 for n in G.nodes()}
        clust = nx.clustering(G)
        ranked = sorted(deg.items(), key=lambda x: x[1], reverse=True)[:10]
        top_labels = {n for n, _ in ranked}
        out: Dict[str, Dict[str, float]] = {}
        for n in G.nodes():
            out[n] = {
                "degree_centrality": float(deg.get(n, 0)),
                "betweenness_centrality": float(bet.get(n, 0)),
                "clustering_coefficient": float(clust.get(n, 0)),
                "show_label": 1.0 if n in top_labels else 0.0,
            }
        return out

    def layout_force_directed(self, G: Any, iterations: int = 120) -> Dict[str, Tuple[float, float]]:
        import networkx as nx

        if G.number_of_nodes() == 0:
            return {}
        seed = 42
        pos = nx.spring_layout(G, seed=seed, iterations=min(iterations, 80), k=0.65)
        axis_offsets: Dict[str, int] = {}
        for n in G.nodes():
            ax = (G.nodes[n].get("axis") or "general").lower()
            idx = axis_offsets.get(ax, 0)
            axis_offsets[ax] = idx + 1
            ox = (idx % 5) * 0.04 - 0.08
            oy = ((idx // 5) % 5) * 0.04 - 0.08
            x, y = pos[n]
            pos[n] = (float(x) + ox, float(y) + oy)
        return pos

    def _graph_summary(self, G: Any) -> Dict[str, Any]:
        import networkx as nx

        n = G.number_of_nodes()
        m = G.number_of_edges()
        avg_deg = (2.0 * m / n) if n else 0.0
        comps = list(nx.connected_components(G)) if n else []
        largest = max((len(c) for c in comps), default=0)
        axis_dist: Dict[str, int] = {}
        for node in G.nodes():
            ax = (G.nodes[node].get("axis") or "general").lower()
            axis_dist[ax] = axis_dist.get(ax, 0) + 1
        deg = sorted(G.degree(), key=lambda x: x[1], reverse=True)
        hubs = [
            {"hash": h[:12], "degree": d, "axis": G.nodes[h].get("axis", "")}
            for h, d in deg[:5]
        ]
        stats = {
            "nodes": n,
            "edges": m,
            "avg_degree": round(avg_deg, 3),
            "largest_component": largest,
            "axis_distribution": axis_dist,
            "top_hubs": hubs,
            "generated_at": time.time(),
        }
        self._last_stats = stats
        persist_graph_stats(self.memory_mgr, stats)
        return stats

    def render_plotly_html(
        self,
        G: Any,
        output_path: str,
        title: str = "휘도 지식 신경망",
    ) -> str:
        import plotly.graph_objects as go
        import networkx as nx

        metrics = self.compute_node_metrics(G)
        pos = self.layout_force_directed(G)
        stats = self._graph_summary(G)

        edge_x: List[float] = []
        edge_y: List[float] = []
        edge_w: List[float] = []
        for u, v, data in G.edges(data=True):
            if u not in pos or v not in pos:
                continue
            x0, y0 = pos[u]
            x1, y1 = pos[v]
            edge_x.extend([x0, x1, None])
            edge_y.extend([y0, y1, None])
            edge_w.append(float(data.get("weight", 0.5)))

        node_x = [pos[n][0] for n in G.nodes()]
        node_y = [pos[n][1] for n in G.nodes()]
        sizes = [
            12 + 40 * metrics.get(n, {}).get("degree_centrality", 0) for n in G.nodes()
        ]
        colors = [axis_color(G.nodes[n].get("axis", "general")) for n in G.nodes()]
        labels = [
            _node_label(n, G.nodes[n].get("axis", ""), int(G.nodes[n].get("ref_count", 1)))
            if metrics.get(n, {}).get("show_label")
            else ""
            for n in G.nodes()
        ]
        hovers = [
            _hover_preview(
                n,
                G.nodes[n].get("axis", ""),
                G.nodes[n].get("first_pdf", ""),
                int(G.nodes[n].get("ref_count", 1)),
            )
            for n in G.nodes()
        ]

        edge_trace = go.Scatter(
            x=edge_x,
            y=edge_y,
            line=dict(width=0.6, color="#94a3b8"),
            hoverinfo="none",
            mode="lines",
            name="유사도 연결",
        )
        node_trace = go.Scatter(
            x=node_x,
            y=node_y,
            mode="markers+text",
            text=labels,
            textposition="top center",
            textfont=dict(size=9),
            hovertext=hovers,
            hoverinfo="text",
            marker=dict(
                size=sizes,
                color=colors,
                line=dict(width=1, color="#1e293b"),
            ),
            name="청크 노드",
        )

        header = (
            f"{title}<br>"
            f"<sup>노드 {stats['nodes']} · 엣지 {stats['edges']} · "
            f"평균 degree {stats['avg_degree']:.2f} · "
            f"최대 연결요소 {stats['largest_component']}</sup>"
        )
        if self._last_warning:
            header += f"<br><sup>{self._last_warning}</sup>"

        fig = go.Figure(data=[edge_trace, node_trace])
        fig.update_layout(
            title=header,
            showlegend=True,
            hovermode="closest",
            margin=dict(b=20, l=10, r=10, t=80),
            xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
            yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
            plot_bgcolor="#f8fafc",
            height=720,
        )

        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        fig.write_html(output_path, include_plotlyjs="cdn")
        return output_path

    def build_temporal_animation(
        self,
        output_path: str,
        windows: Optional[List[int]] = None,
    ) -> str:
        import plotly.graph_objects as go
        from plotly.subplots import make_subplots

        self._ensure_tables()
        conn = _connect(self.db_path)
        try:
            rows = conn.execute(
                "SELECT hash, axis, created_ts FROM chunk_hashes WHERE created_ts IS NOT NULL"
            ).fetchall()
        finally:
            conn.close()

        if len(rows) < 2:
            raise RuntimeError(
                "시간축 데이터 부족 — created_ts 백필 후 재시도하거나 "
                "novelty 데이터를 더 쌓아 주세요."
            )

        wins = windows or [7, 30, 0]
        now = time.time()
        tz = ZoneInfo(os.getenv("HWIDO_PRIMARY_TZ", "Asia/Seoul") or "Asia/Seoul")

        frames_data: List[Tuple[str, List[Tuple[str, str, float]]]] = []
        for days in wins:
            if days <= 0:
                label = "전체"
                filtered = list(rows)
            else:
                label = f"{days}일"
                cutoff = now - days * 86400
                filtered = [r for r in rows if float(r[2] or 0) >= cutoff]
            frames_data.append((label, filtered))

        fig = go.Figure()
        steps = []
        for i, (label, filtered) in enumerate(frames_data):
            axis_counts: Dict[str, int] = {}
            for _, axis, _ in filtered:
                ax = (axis or "general").lower()
                axis_counts[ax] = axis_counts.get(ax, 0) + 1
            xs = list(axis_counts.keys()) or ["(없음)"]
            ys = [axis_counts[x] for x in xs]
            bar_colors = [axis_color(x) for x in xs]
            visible = i == 0
            fig.add_trace(
                go.Bar(
                    x=xs,
                    y=ys,
                    marker_color=bar_colors,
                    name=label,
                    visible=visible,
                    hovertemplate="%{x}: %{y}청크<extra></extra>",
                )
            )
            steps.append(
                dict(
                    method="update",
                    args=[{"visible": [j == i for j in range(len(frames_data))]}],
                    label=label,
                )
            )

        fig.update_layout(
            title="휘도 지식 축적 — 시간 창별 청크 분포",
            sliders=[
                dict(
                    active=0,
                    steps=steps,
                    currentvalue=dict(prefix="기간: "),
                )
            ],
            height=520,
            xaxis_title="학습 축",
            yaxis_title="청크 수",
        )
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        fig.write_html(output_path, include_plotlyjs="cdn")
        return output_path

    def build_consciousness_dashboard(self, output_path: str) -> str:
        from plotly.subplots import make_subplots
        import plotly.graph_objects as go

        mm = self.memory_mgr
        phi_raw = mm.get_system_kv("hwido_phi_recent", "[]") or "[]"
        try:
            parsed = json.loads(phi_raw)
            phi_series = [float(x) for x in parsed] if isinstance(parsed, list) else []
        except Exception:
            phi_series = []
        if not phi_series:
            phi_series = [0.45]
        phi_series = phi_series[-1000:]
        n_phi = len(phi_series)
        t_phi = [
            datetime.now(ZoneInfo("Asia/Seoul")) - timedelta(hours=(n_phi - i))
            for i in range(n_phi)
        ]

        try:
            from hwido_novelty_archive import _MEM_NOVELTY_HISTORY, ensure_novelty_schema

            ensure_novelty_schema(self.db_path)
            nov_mem = list(_MEM_NOVELTY_HISTORY[-500:])
        except Exception:
            nov_mem = []

        nov_db: List[Tuple[float, float]] = []
        conn = _connect(self.db_path)
        try:
            nov_db = [
                (float(r[0]), float(r[1]))
                for r in conn.execute(
                    "SELECT ts, novelty FROM novelty_archive ORDER BY ts ASC LIMIT 500"
                ).fetchall()
            ]
        except Exception:
            pass
        finally:
            conn.close()

        if nov_db:
            nov_t = [datetime.fromtimestamp(ts, tz=ZoneInfo("Asia/Seoul")) for ts, _ in nov_db]
            nov_y = [v for _, v in nov_db]
        elif nov_mem:
            nov_t = [
                datetime.now(ZoneInfo("Asia/Seoul")) - timedelta(minutes=(len(nov_mem) - i))
                for i in range(len(nov_mem))
            ]
            nov_y = nov_mem
        else:
            nov_t, nov_y = [], []

        ir_scores: List[float] = []
        conn = _connect(self.db_path)
        try:
            ir_scores = [
                float(r[0])
                for r in conn.execute(
                    "SELECT intrinsic_reward FROM novelty_archive ORDER BY id DESC LIMIT 300"
                ).fetchall()
            ]
        except Exception:
            pass
        finally:
            conn.close()

        module_series = _load_module_activity_series(mm)
        if not module_series:
            module_series = _synthetic_module_series_from_phi(phi_series)

        fig = make_subplots(
            rows=2,
            cols=2,
            subplot_titles=(
                "φ 시계열",
                "novelty 시계열",
                "intrinsic_reward 분포",
                "모듈 활성화 (7일)",
            ),
            specs=[[{}, {}], [{}, {}]],
            vertical_spacing=0.12,
            horizontal_spacing=0.08,
        )

        fig.add_trace(
            go.Scatter(x=t_phi, y=phi_series, mode="lines", name="φ", line=dict(color="#0ea5e9")),
            row=1,
            col=1,
        )
        if phi_series:
            y_avg7 = sum(phi_series[-min(168, len(phi_series)):]) / min(168, len(phi_series))
            y_yesterday = phi_series[-1]
            fig.add_annotation(
                xref="paper",
                yref="paper",
                x=0.02,
                y=0.98,
                showarrow=False,
                text=f"7일 평균 {y_avg7:.3f} · 어제(최근) {y_yesterday:.3f}",
                font=dict(size=10),
                row=1,
                col=1,
            )
            low_mask = [p < 0.35 for p in phi_series]
            if any(low_mask):
                fig.add_hrect(y0=0, y1=0.35, fillcolor="rgba(239,68,68,0.15)", line_width=0, row=1, col=1)

        if nov_t:
            fig.add_trace(
                go.Scatter(x=nov_t, y=nov_y, mode="lines", name="novelty", line=dict(color="#a855f7")),
                row=1,
                col=2,
            )
        else:
            fig.add_annotation(
                text="novelty 데이터 부족 — 대화 50턴 누적 후 다시 호출",
                xref="x domain",
                yref="y domain",
                x=0.5,
                y=0.5,
                showarrow=False,
                row=1,
                col=2,
            )

        if ir_scores:
            fig.add_trace(go.Histogram(x=ir_scores, nbinsx=20, name="IR"), row=2, col=1)
        else:
            fig.add_annotation(
                text="intrinsic_reward 데이터 없음",
                xref="x domain",
                yref="y domain",
                x=0.5,
                y=0.5,
                showarrow=False,
                row=2,
                col=1,
            )

        if module_series:
            days = sorted(module_series.keys())
            try:
                from hwido_global_workspace import MODULE_KEYS
            except ImportError:
                MODULE_KEYS = ("brain", "persona", "pdf_graph")
            for mod in MODULE_KEYS:
                ys = [module_series[d].get(mod, 0) for d in days]
                fig.add_trace(
                    go.Scatter(x=days, y=ys, mode="lines", stackgroup="one", name=mod),
                    row=2,
                    col=2,
                )

        fig.update_layout(
            title="휘도 의식 흐름 대시보드 (7일)",
            height=780,
            showlegend=True,
            legend=dict(font=dict(size=8)),
        )
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        fig.write_html(output_path, include_plotlyjs="cdn")
        return output_path


def _load_module_activity_series(memory_mgr: Any) -> Dict[str, Dict[str, int]]:
    try:
        raw = memory_mgr.get_system_kv("hwido_gw_module_history", "[]") or "[]"
        hist = json.loads(raw)
    except Exception:
        return {}
    if not isinstance(hist, list):
        return {}
    out: Dict[str, Dict[str, int]] = {}
    cutoff = time.time() - 7 * 86400
    for item in hist:
        if not isinstance(item, dict):
            continue
        ts = float(item.get("ts", 0) or 0)
        if ts < cutoff:
            continue
        day = datetime.fromtimestamp(ts, tz=ZoneInfo("Asia/Seoul")).strftime("%m-%d")
        mods = item.get("modules") or {}
        if day not in out:
            out[day] = {}
        for k, v in mods.items():
            if v:
                out[day][k] = out[day].get(k, 0) + 1
    return out


def _synthetic_module_series_from_phi(phi_series: List[float]) -> Dict[str, Dict[str, int]]:
    try:
        from hwido_global_workspace import MODULE_KEYS
    except ImportError:
        MODULE_KEYS = ("brain", "pdf_graph", "vdb")
    out: Dict[str, Dict[str, int]] = {}
    tz = ZoneInfo("Asia/Seoul")
    for i, p in enumerate(phi_series[-168:]):
        day = (datetime.now(tz) - timedelta(days=(168 - i) // 24)).strftime("%m-%d")
        if day not in out:
            out[day] = {k: 0 for k in MODULE_KEYS}
        out[day]["brain"] = out[day].get("brain", 0) + 1
        if p >= 0.5:
            out[day]["pdf_graph"] = out[day].get("pdf_graph", 0) + 1
        if p >= 0.6:
            out[day]["vdb"] = out[day].get("vdb", 0) + 1
        if p < 0.35:
            out[day]["sovereign_self"] = out[day].get("sovereign_self", 0) + 1
    return out


def append_module_activity_snapshot(memory_mgr: Any, active_map: Dict[str, bool]) -> None:
    try:
        raw = memory_mgr.get_system_kv("hwido_gw_module_history", "[]") or "[]"
        hist = json.loads(raw)
        if not isinstance(hist, list):
            hist = []
        hist.append({"ts": time.time(), "modules": dict(active_map)})
        if len(hist) > 3000:
            hist = hist[-3000:]
        memory_mgr.set_system_kv("hwido_gw_module_history", json.dumps(hist))
    except Exception as e:
        logger.debug(f"[PdfViz] module history: {e}")


def make_output_session_dir() -> str:
    base = _output_base_dir()
    try:
        os.makedirs(base, exist_ok=True)
    except OSError:
        base = os.path.join(os.path.expanduser("~"), "Desktop", "hwido_viz")
        os.makedirs(base, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(base, stamp)
    os.makedirs(path, exist_ok=True)
    return path


def open_html_in_browser(path: str) -> bool:
    if not _auto_open_browser():
        return False
    try:
        webbrowser.open(f"file:///{os.path.abspath(path).replace(os.sep, '/')}")
        return True
    except Exception as e:
        logger.warning(f"[PdfViz] browser open: {e}")
        return False


def build_viz_index_html(session_dir: str, files: Dict[str, str]) -> str:
    index_path = os.path.join(session_dir, "index.html")
    items = "\n".join(
        f'<li><a href="{os.path.basename(p)}">{label}</a></li>'
        for label, p in files.items()
        if p and os.path.isfile(p)
    )
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>휘도 시각화</title></head>
<body style="font-family:sans-serif;padding:24px">
<h1>휘도 v32.2 시각화</h1>
<ul>{items}</ul>
</body></html>"""
    with open(index_path, "w", encoding="utf-8") as f:
        f.write(html)
    return index_path


def run_graph_viz_command(
    memory_mgr: Any,
    mode: str = "default",
    hud_log: Optional[Callable[[str], None]] = None,
) -> str:
    """
    mode: default | consciousness | temporal | all
    """
    if not _viz_on():
        return "HWIDO_PDF_GRAPH_VIZ=0 — 시각화 비활성"

    ok, msg = check_viz_dependencies()
    if not ok:
        if hud_log:
            hud_log(f"[그래프] {msg}")
        return f"패키지 필요: {msg}"

    viz = PDFGraphVisualizer(memory_mgr)
    session = make_output_session_dir()
    opened: List[str] = []
    paths: Dict[str, str] = {}

    try:
        if mode in ("default", "all"):
            G = viz.build_networkx_graph()
            if G.number_of_edges() == 0 and hud_log:
                hud_log("[그래프] 엣지 0건 — 유사도 임계값을 낮추거나 PDF 학습을 더 진행하세요.")
            p = os.path.join(session, "knowledge_graph.html")
            viz.render_plotly_html(G, p)
            paths["지식 신경망"] = p
            if hud_log and viz.last_warning:
                hud_log(f"[그래프] {viz.last_warning}")

        if mode in ("consciousness", "all"):
            p = os.path.join(session, "consciousness_dashboard.html")
            viz.build_consciousness_dashboard(p)
            paths["의식 흐름"] = p

        if mode in ("temporal", "all"):
            p = os.path.join(session, "temporal_animation.html")
            viz.build_temporal_animation(p)
            paths["시간 진화"] = p

        if mode == "all":
            idx = build_viz_index_html(session, paths)
            main_open = idx
        else:
            main_open = next(iter(paths.values()), "")

        if main_open and open_html_in_browser(main_open):
            opened.append(main_open)
        elif hud_log and main_open:
            hud_log(f"[그래프] 브라우저 자동 오픈 실패 — 수동: {main_open}")

        stats = viz._last_stats or {}
        summary = (
            f"시각화 완료 — 노드 {stats.get('nodes', '?')} · 엣지 {stats.get('edges', '?')} · "
            f"경로: {session}"
        )
        if hud_log:
            hud_log(f"[그래프] {summary}")
        return summary
    except Exception as e:
        err = str(e)
        if hud_log:
            hud_log(f"[그래프] {err}")
        return err
