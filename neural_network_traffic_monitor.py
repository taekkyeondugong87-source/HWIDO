"""
neural_network_traffic_monitor.py — v25.0 "Network Traffic Monitor"
루트 도구 자동 로드 - AgentToolBox에서 자동으로 import
"""
import logging
import psutil
from typing import Dict

logger = logging.getLogger("NetworkTrafficMonitor")


def monitor_network_traffic() -> Dict[str, int]:
    """
    네트워크 트래픽 모니터링 도구.
    
    Returns:
        {"bytes_sent": int, "bytes_recv": int}
    """
    try:
        net_io = psutil.net_io_counters()
        return {
            "bytes_sent": net_io.bytes_sent,
            "bytes_recv": net_io.bytes_recv,
            "packets_sent": net_io.packets_sent,
            "packets_recv": net_io.packets_recv,
        }
    except Exception as e:
        logger.error(f"[NetworkMonitor] 실패: {e}")
        return {"bytes_sent": 0, "bytes_recv": 0}


def get_active_connections(limit: int = 10) -> list:
    """
    현재 활성 네트워크 연결 조회.
    
    Args:
        limit: 최대 반환 개수
    
    Returns:
        연결 목록 [{"local": "IP:PORT", "remote": "IP:PORT", "status": "ESTABLISHED"}]
    """
    try:
        connections = psutil.net_connections(kind='inet')
        result = []
        
        for conn in connections[:limit]:
            if conn.status == "ESTABLISHED":
                result.append({
                    "local": f"{conn.laddr.ip}:{conn.laddr.port}",
                    "remote": f"{conn.raddr.ip}:{conn.raddr.port}" if conn.raddr else "N/A",
                    "status": conn.status,
                })
        
        return result
    except Exception as e:
        logger.error(f"[NetworkMonitor] 연결 조회 실패: {e}")
        return []


# 루트 도구로 등록 (AgentToolBox가 자동 import)
ROOT_TOOLS = {
    "monitor_network_traffic": monitor_network_traffic,
    "get_active_connections": get_active_connections,
}
