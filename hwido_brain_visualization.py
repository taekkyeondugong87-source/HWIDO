"""hwido_brain_visualization.py — v34 5뇌 영역 SVG 시각화."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any


def generate_brain_activity_svg(memory_mgr: Any, arch: Any) -> str:
    """5뇌 영역 활동을 SVG로 반환."""
    regions = arch.regions
    positions = {
        "cerebrum": (512, 150),
        "cerebellum": (350, 450),
        "brainstem": (512, 500),
        "limbic": (674, 300),
        "hippocampus": (350, 300),
    }
    svg: list[str] = [
        '<svg width="1024" height="600" xmlns="http://www.w3.org/2000/svg">',
        '<rect width="1024" height="600" fill="#060810"/>',
    ]
    synapse = getattr(arch, "synapse", None)
    if synapse is not None:
        for src, dst, _, _ in synapse.SYNAPSE_RULES:
            p1 = positions.get(src)
            p2 = positions.get(dst)
            if p1 and p2:
                svg.append(
                    f'<line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" '
                    f'stroke="#4D8BFF" stroke-width="1" opacity="0.3"/>'
                )
    max_fires = max((r.activity_count for r in regions), default=1)
    for region in regions:
        latin_low = region.latin.lower()
        pos = positions.get(latin_low, (512, 300))
        size = 30 + int(50 * region.activity_count / max(1, max_fires))
        opacity = 0.4 + 0.6 * (region.activity_count / max(1, max_fires))
        svg.append(
            f'<circle cx="{pos[0]}" cy="{pos[1]}" r="{size}" '
            f'fill="#4D8BFF" opacity="{opacity:.2f}"/>'
        )
        svg.append(
            f'<text x="{pos[0]}" y="{pos[1] + 5}" fill="#EDF1F5" '
            f'text-anchor="middle" font-size="14">{region.name}</text>'
        )
        svg.append(
            f'<text x="{pos[0]}" y="{pos[1] + 22}" fill="#9CA3AF" '
            f'text-anchor="middle" font-size="10">{region.activity_count}회</text>'
        )
    svg.append("</svg>")
    del memory_mgr
    return "".join(svg)


def save_brain_svg_to_logs(memory_mgr: Any) -> str:
    from hwido_brain_architecture import get_brain_architecture

    arch = get_brain_architecture()
    svg = generate_brain_activity_svg(memory_mgr, arch)
    log_dir = Path(__file__).resolve().parent / "logs"
    log_dir.mkdir(exist_ok=True)
    fname = f"brain_{time.strftime('%Y%m%d')}.svg"
    path = log_dir / fname
    path.write_text(svg, encoding="utf-8")
    return str(path)
