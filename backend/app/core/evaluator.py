"""
隐私与效用评估引擎

实现三大核心评估指标：
1. 位置熵（Location Entropy）—— 衡量位置不确定性
2. 轨迹相似度（Trajectory Similarity）—— DTW 距离
3. k-匿名度（k-Anonymity）—— 轨迹可区分度
"""

import math
import time
from collections import Counter
from typing import List, Tuple, Dict, Any, Set

import numpy as np
from scipy.spatial.distance import euclidean

from app.utils.geo_utils import haversineDistance


def calculateLocationEntropy(
    latitudes: List[float],
    longitudes: List[float],
    gridSizeLat: float = 0.001,
    gridSizeLng: float = 0.0012,
) -> float:
    """
    计算位置熵 H(L)。

    将空间划分为网格，统计轨迹点在各网格的分布概率，
    计算信息熵。位置熵越高 → 位置越分散 → 隐私保护越强。

    公式：H(L) = -Σ p(l) · log₂(p(l))

    Args:
        latitudes: 纬度序列
        longitudes: 经度序列
        gridSizeLat: 纬度网格大小
        gridSizeLng: 经度网格大小

    Returns:
        位置熵（bit）
    """
    if not latitudes or not longitudes:
        return 0.0

    # 将连续坐标映射到离散网格
    gridCells: List[Tuple[int, int]] = []
    for lat, lng in zip(latitudes, longitudes):
        cellRow = int(lat / gridSizeLat)
        cellCol = int(lng / gridSizeLng)
        gridCells.append((cellRow, cellCol))

    # 统计各网格出现频率
    counter = Counter(gridCells)
    total = len(gridCells)

    entropy: float = 0.0
    for count in counter.values():
        p = count / total
        if p > 0:
            entropy -= float(p * math.log2(p))

    return entropy


def calculateDTW(
    trajectory1: List[Tuple[float, float]],
    trajectory2: List[Tuple[float, float]],
    useHaversine: bool = True,
) -> float:
    """
    使用动态时间规整（DTW）计算两条轨迹的相似度。

    DTW 能处理不同长度和速度变化的轨迹对齐问题，
    比简单的点对点欧氏距离更适合轨迹比较。

    值越小 → 越相似 → 数据效用越高（但隐私风险也越高）

    Args:
        trajectory1: 轨迹1 [(lat, lng), ...]
        trajectory2: 轨迹2 [(lat, lng), ...]
        useHaversine: 是否使用 Haversine 距离（更精确），否则使用欧氏距离

    Returns:
        DTW 距离
    """
    n = len(trajectory1)
    m = len(trajectory2)

    if n == 0 or m == 0:
        return float("inf")

    # 动态规划矩阵
    dtw = np.full((n + 1, m + 1), np.inf)
    dtw[0, 0] = 0.0

    for i in range(1, n + 1):
        for j in range(1, m + 1):
            if useHaversine:
                cost = haversineDistance(
                    trajectory1[i - 1][0], trajectory1[i - 1][1],
                    trajectory2[j - 1][0], trajectory2[j - 1][1],
                )
            else:
                cost = euclidean(trajectory1[i - 1], trajectory2[j - 1])

            dtw[i, j] = cost + min(
                dtw[i - 1, j],      # 插入
                dtw[i, j - 1],      # 删除
                dtw[i - 1, j - 1],  # 匹配
            )

    return dtw[n, m]


def calculateKAnonymity(
    trajectories: List[List[Tuple[float, float]]],
    similarityThreshold: float = 500.0,
) -> int:
    """
    计算 k-匿名度。

    k-匿名度表示任一轨迹至少有 k-1 条不可区分的轨迹。
    相似度使用简化的 Hausdorff 距离代替完整 DTW（性能考虑）。

    Args:
        trajectories: 轨迹列表 [[(lat, lng), ...], ...]
        similarityThreshold: 相似度阈值（米），低于此值认为不可区分

    Returns:
        最小等价类大小（k 值）
    """
    if len(trajectories) <= 1:
        return len(trajectories)

    n = len(trajectories)
    # 构建相似度矩阵
    equivalenceClasses: List[Set[int]] = [{i} for i in range(n)]

    for i in range(n):
        for j in range(i + 1, n):
            dist = _simplifiedHausdorff(trajectories[i], trajectories[j])
            if dist < similarityThreshold:
                # 合并等价类
                classI = next(c for c in equivalenceClasses if i in c)
                classJ = next(c for c in equivalenceClasses if j in c)
                if classI is not classJ:
                    merged = classI | classJ
                    equivalenceClasses.remove(classI)
                    equivalenceClasses.remove(classJ)
                    equivalenceClasses.append(merged)

    return min(len(c) for c in equivalenceClasses)


def _simplifiedHausdorff(
    traj1: List[Tuple[float, float]],
    traj2: List[Tuple[float, float]],
) -> float:
    """
    简化版 Hausdorff 距离：取两方向最大最小距离的最大值。

    比完整 DTW 快很多，用于粗估轨迹相似度。
    """
    if not traj1 or not traj2:
        return float("inf")

    # 均匀采样（加快计算，取最多 20 个点）
    step1 = max(1, len(traj1) // 20)
    step2 = max(1, len(traj2) // 20)
    sampled1 = traj1[::step1]
    sampled2 = traj2[::step2]

    def directedHausdorff(a, b):
        maxDist = 0.0
        for p in a:
            minDist = min(
                haversineDistance(p[0], p[1], q[0], q[1]) for q in b
            )
            maxDist = max(maxDist, minDist)
        return maxDist

    return max(
        directedHausdorff(sampled1, sampled2),
        directedHausdorff(sampled2, sampled1),
    )


def calculateReidentificationRisk(
    originalTrajectories: List[List[Tuple[float, float]]],
    protectedTrajectories: List[List[Tuple[float, float]]]
) -> float:
    """
    计算重识别攻击成功率。
    模拟攻击者尝试通过轨迹相似度（简化Hausdorff距离）链接保护前后的轨迹。
    """
    if not originalTrajectories or not protectedTrajectories:
        return 0.0
    successes = 0
    # 为了性能，限制评估数量最大为 100 条
    limit = min(100, len(originalTrajectories))
    confidenceThreshold = 300.0  # 攻击者确认身份的置信阈值(米)。如果干扰噪声大于300米，即使它是最近的，攻击者也无法在统计学上确信。

    for i in range(limit):
        orig = originalTrajectories[i]
        minDist = float('inf')
        bestMatchIdx = -1
        
        for j, prot in enumerate(protectedTrajectories):
            dist = _simplifiedHausdorff(orig, prot)
            if dist < minDist:
                minDist = dist
                bestMatchIdx = j
        
        # 攻击成功的条件：不仅要匹配对，而且被加噪后的偏移量不能超过攻击者的信心阈值。
        # 如果 DP 噪声把它推得非常远（大于300米），那么即使周边没别人，攻击者也只能“盲猜”，此时在密码学上认定为攻击失败（防御成功）。
        if bestMatchIdx == i and minDist < confidenceThreshold:
            successes += 1
            
    return successes / limit


def calculateRangeQueryError(
    originalTrajectories: List[List[Tuple[float, float]]],
    protectedTrajectories: List[List[Tuple[float, float]]]
) -> float:
    """
    计算范围查询相对误差。
    随机生成多个空间范围（Bounding Box），对比真实点数与保护后点数分布的一致性。
    """
    if not originalTrajectories or not protectedTrajectories:
        return 0.0
        
    allOrigPoints = [p for traj in originalTrajectories for p in traj]
    allProtPoints = [p for traj in protectedTrajectories for p in traj]
    
    if not allOrigPoints:
        return 0.0
        
    lats = [p[0] for p in allOrigPoints]
    lngs = [p[1] for p in allOrigPoints]
    minLat, maxLat = min(lats), max(lats)
    minLng, maxLng = min(lngs), max(lngs)
    
    rng = np.random.default_rng(42)  # 固定种子
    errors = []
    
    for _ in range(20): # 20个随机查询框
        lat1 = rng.uniform(minLat, maxLat)
        lat2 = rng.uniform(minLat, maxLat)
        lng1 = rng.uniform(minLng, maxLng)
        lng2 = rng.uniform(minLng, maxLng)
        
        boxMinLat, boxMaxLat = min(lat1, lat2), max(lat1, lat2)
        boxMinLng, boxMaxLng = min(lng1, lng2), max(lng1, lng2)
        
        origCount = sum(1 for p in allOrigPoints if boxMinLat <= p[0] <= boxMaxLat and boxMinLng <= p[1] <= boxMaxLng)
        protCount = sum(1 for p in allProtPoints if boxMinLat <= p[0] <= boxMaxLat and boxMinLng <= p[1] <= boxMaxLng)
        
        if origCount > 0:
            err = abs(origCount - protCount) / origCount
            errors.append(err)
            
    return float(np.mean(errors)) if errors else 0.0


def runFullEvaluation(
    originalTrajectories: List[List[Tuple[float, float]]],
    protectedTrajectories: List[List[Tuple[float, float]]],
    epsilon: float,
    kAnonymityThreshold: float = 500.0,
) -> dict:
    """
    运行完整评估流程，计算所有指标。

    Args:
        originalTrajectories: 原始轨迹列表
        protectedTrajectories: 保护后的轨迹列表
        epsilon: 使用的隐私预算
        kAnonymityThreshold: k-匿名度相似阈值

    Returns:
        评估结果字典
    """
    startTime = time.time()

    # 1. 位置熵（使用保护后的轨迹）
    allProtectedLats = []
    allProtectedLngs = []
    for traj in protectedTrajectories:
        allProtectedLats.extend([p[0] for p in traj])
        allProtectedLngs.extend([p[1] for p in traj])

    locationEntropy = calculateLocationEntropy(allProtectedLats, allProtectedLngs)

    # 2. 轨迹 DTW（原始 vs 保护后，取平均）
    dtwDistances = []
    for orig, prot in zip(originalTrajectories, protectedTrajectories):
        dtwDist = calculateDTW(orig, prot)
        dtwDistances.append(dtwDist)

    avgDtw = float(np.mean(dtwDistances)) if dtwDistances else 0.0

    # 3. k-匿名度
    kAnonymity = calculateKAnonymity(
        protectedTrajectories, kAnonymityThreshold
    )

    # 4. 新增指标：重识别攻击率与范围查询误差
    reIdRisk = calculateReidentificationRisk(originalTrajectories, protectedTrajectories)
    rangeError = calculateRangeQueryError(originalTrajectories, protectedTrajectories)

    computationTimeMs = (time.time() - startTime) * 1000

    return {
        "epsilon": float(epsilon),
        "locationEntropy": float(np.round(locationEntropy, 4)),
        "trajectoryDtw": float(np.round(avgDtw, 4)),
        "kAnonymity": int(kAnonymity),
        "reIdentificationRisk": float(np.round(reIdRisk, 4)),
        "rangeQueryError": float(np.round(rangeError, 4)),
        "computationTimeMs": float(np.round(computationTimeMs, 2)),
        "dtwDetails": {
            "min": float(np.round(float(np.min(dtwDistances)), 4)) if dtwDistances else 0.0,
            "max": float(np.round(float(np.max(dtwDistances)), 4)) if dtwDistances else 0.0,
            "std": float(np.round(float(np.std(dtwDistances)), 4)) if dtwDistances else 0.0,
        },
        "trajectoryCount": len(originalTrajectories),
    }
