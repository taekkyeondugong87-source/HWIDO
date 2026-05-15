"""
hwido_dashboard.py — v25.0 "Quantum Sovereign Dashboard"
Streamlit 기반 실시간 자율 ACT 시각화 대시보드
"""
import os
import sqlite3
from datetime import datetime, timedelta
from typing import Dict, List

try:
    import streamlit as st
    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go
    _STREAMLIT_OK = True
except ImportError:
    _STREAMLIT_OK = False

DB_PATH = os.path.join(os.path.dirname(__file__), "hwido_agi_memory.db")


class DashboardDataLoader:
    """SQLite DB에서 시각화 데이터 추출"""
    
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
    
    def _query(self, sql: str, params: tuple = ()) -> List[tuple]:
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            rows = conn.execute(sql, params).fetchall()
            conn.close()
            return rows
        except Exception:
            return []
    
    def get_autonomous_actions(self, hours: int = 24) -> pd.DataFrame:
        """최근 N시간 자율 액션"""
        cutoff = (datetime.now() - timedelta(hours=hours)).isoformat()
        
        # 테이블 존재 확인
        if not self._table_exists("autonomous_actions"):
            return pd.DataFrame()
        
        rows = self._query(
            """SELECT domain, decision, priority, reason, ts
               FROM autonomous_actions
               WHERE ts >= ?
               ORDER BY ts DESC LIMIT 1000""",
            (cutoff,)
        )
        
        if not rows:
            return pd.DataFrame()
        
        df = pd.DataFrame(rows, columns=["domain", "decision", "priority", "reason", "ts"])
        df["ts"] = pd.to_datetime(df["ts"])
        return df
    
    def _table_exists(self, table_name: str) -> bool:
        """테이블 존재 확인"""
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            result = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (table_name,)
            ).fetchone()
            conn.close()
            return result is not None
        except Exception:
            return False
    
    def get_vdb_count(self) -> int:
        """VDB 총 문서 수"""
        rows = self._query("SELECT COUNT(*) FROM quantum_vector_docs")
        return rows[0][0] if rows else 0
    
    def get_system_stats(self) -> Dict:
        """시스템 통계"""
        return {
            "vdb_count": self.get_vdb_count(),
            "total_actions": len(self.get_autonomous_actions(hours=24*7)),
        }


def render_dashboard():
    """메인 대시보드 렌더링"""
    if not _STREAMLIT_OK:
        print("⚠️ pip install streamlit pandas plotly 후 재실행")
        return
    
    st.set_page_config(
        page_title="HWIDO v25.0 Dashboard",
        page_icon="🧬",
        layout="wide",
    )
    
    # 다크 테마 CSS
    st.markdown("""
        <style>
        .stApp { background: #060810; color: #EDF1F5; }
        h1, h2, h3 { color: #4D8BFF; }
        </style>
    """, unsafe_allow_html=True)
    
    st.title("🧬 HWIDO v25.0 — Quantum Sovereign Dashboard")
    st.markdown("> Master Ethan의 디지털 분신 — 실시간 자율 진화 모니터링")
    
    loader = DashboardDataLoader()
    
    # KPI 카드
    stats = loader.get_system_stats()
    
    col1, col2, col3 = st.columns(3)
    col1.metric("Vector DB", f"{stats['vdb_count']:,}")
    col2.metric("총 자율 액션 (7일)", f"{stats['total_actions']:,}")
    col3.metric("시스템 상태", "✅ 정상")
    
    st.divider()
    
    # 자율 액션 데이터
    df_actions = loader.get_autonomous_actions(hours=24)
    
    if df_actions.empty:
        st.info("최근 자율 액션 데이터 없음. 시스템 가동 후 다시 확인하세요.")
    else:
        st.subheader("📈 자율 의사결정 시계열 (24시간)")
        
        df_actions["hour"] = df_actions["ts"].dt.floor("H")
        trend = df_actions.groupby(["hour", "decision"]).size().reset_index(name="count")
        
        fig = px.area(
            trend, x="hour", y="count", color="decision",
            color_discrete_map={
                "ACT": "#FF4560", "ALERT": "#FF8C42",
                "REPORT": "#4D8BFF", "SILENT": "#3D4A63"
            }
        )
        fig.update_layout(
            plot_bgcolor="#060810", paper_bgcolor="#060810",
            font_color="#EDF1F5"
        )
        st.plotly_chart(fig, use_container_width=True)
        
        # 통계
        colA, colB, colC, colD = st.columns(4)
        counts = df_actions["decision"].value_counts().to_dict()
        colA.metric("🚨 ACT", counts.get("ACT", 0))
        colB.metric("🔔 ALERT", counts.get("ALERT", 0))
        colC.metric("📊 REPORT", counts.get("REPORT", 0))
        colD.metric("⚪ SILENT", counts.get("SILENT", 0))


if __name__ == "__main__":
    if _STREAMLIT_OK:
        render_dashboard()
    else:
        print("⚠️ Streamlit 미설치. 다음 명령으로 설치하세요:")
        print("   pip install streamlit pandas plotly")
