"""散件与目录件的标准化距离匹配。

散件只有三到四道卡尺读数（净重缺失），所以不直接复用投影模块：
在同向目录件上按共同量到的尺寸做总体 z-score 标准化，再取欧氏距离。
"""
import math

from castfit.geometry import DIMENSIONS
from infra.config import LOOSE_DISTANCE_LIMIT, LOOSE_LEAD_MARGIN

LOOSE_COLUMNS = ("code", "site", "jaw", "span_mm", "depth_mm", "crown_mm",
                 "heel_mm", "state", "claimed_cast", "nearest_cast",
                 "nearest_distance", "lead_gap", "pending_reason")
STATES = ("pending", "claimed", "confirmed", "withdrawn")
REASON = {
    "no-cohort": "同向目录件不足，无法建立标准化基准",
    "no-variance": "同向目录件的共用尺寸没有离散度，无法标准化",
    "distance": "最近距离超过认领上限",
    "margin": "领先分差未达到认领门槛",
    "collision": "最近目录件在同场已被其他散件认领，待负责人核认",
}


def measured_dimensions(find):
    return [name for name in DIMENSIONS if find.get(name) is not None]


def standard_distances(find, cohort):
    """返回每个目录件在共用尺寸空间中的标准化欧氏距离。"""
    dims = measured_dimensions(find)
    if len(cohort) < 2 or len(dims) < 3:
        return None, REASON["no-cohort"]
    means, scales = {}, {}
    for name in dims:
        values = [float(row[name]) for row in cohort]
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / len(values)
        scale = math.sqrt(variance)
        if scale <= 1e-12:
            return None, REASON["no-variance"]
        means[name], scales[name] = mean, scale
    scored = []
    for row in cohort:
        total = sum(((float(row[name]) - means[name]) / scales[name]
                     - (float(find[name]) - means[name]) / scales[name]) ** 2
                    for name in dims)
        scored.append({"cast": row["code"], "distance": round(math.sqrt(total), 4)})
    scored.sort(key=lambda item: (item["distance"], item["cast"]))
    return scored, None


def evaluate(find, cohort, owned_casts):
    """按规则判定散件能否自动认领。

    owned_casts: 同场已被（其他有效）散件认领的目录件编号集合。
    返回 (候选列表, 判定字典)。
    """
    scored, reason = standard_distances(find, cohort)
    if reason:
        return [], {"eligible": False, "reason": reason}
    nearest = scored[0]
    runner_up = scored[1]["distance"] if len(scored) > 1 else float("inf")
    lead_gap = round(runner_up - nearest["distance"], 4)
    in_limit = nearest["distance"] <= LOOSE_DISTANCE_LIMIT + 1e-9
    clear_margin = lead_gap >= LOOSE_LEAD_MARGIN - 1e-9
    blocked = nearest["cast"] in owned_casts
    if not in_limit:
        reason = REASON["distance"]
    elif not clear_margin:
        reason = REASON["margin"]
    elif blocked:
        reason = REASON["collision"]
    decision = {
        "eligible": in_limit and clear_margin and not blocked,
        "nearest_cast": nearest["cast"],
        "nearest_distance": nearest["distance"],
        "lead_gap": lead_gap if math.isfinite(lead_gap) else None,
        "reason": None if (in_limit and clear_margin and not blocked) else reason,
        "limit": LOOSE_DISTANCE_LIMIT,
        "margin_threshold": LOOSE_LEAD_MARGIN,
    }
    return scored, decision
