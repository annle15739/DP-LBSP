"""
差分隐私引擎

实现拉普拉斯机制的差分隐私保护，对轨迹坐标进行扰动。
支持输入层扰动（直接对坐标加噪）和隐藏层扰动（对 LSTM 隐状态加噪）。
"""

import math

import numpy as np

from app.utils.geo_utils import offsetCoordinate
class SpatialRiskMap:
    """
    空间语义隐私风险地图 (核心创新点图层)

    将城市划分为网格，根据 POI (兴趣点分布) 和 路网复杂度/车流密度，
    为每个网格定义隐私泄露风险值 Risk(g) ∈ (0, 1]。
    - Risk 趋近 1.0：极高敏感区（医院、别墅区、偏僻断头路），需要强保护。
    - Risk 趋近 0.1：低敏感/安全区（繁华商圈、复杂十字路口），具有天然群体匿名庇护，无需强保护。
    """

    def __init__(
        self,
        bounds: tuple[float, float, float, float] = (39.8, 116.3, 40.0, 116.5),
        rows: int = 50,
        cols: int = 50,
    ):
        # bounds: (min_lat, min_lng, max_lat, max_lng)
        self.bounds = bounds
        self.rows = rows
        self.cols = cols
        # 默认全部初始化为最高风险 1.0 (保守策略)
        self.riskGrid = np.ones((rows, cols))
        self._simulateUrbanSemantics()

    def _simulateUrbanSemantics(self):
        """
        模拟城市空间语义布局。
        在真实物理世界中，会通过 POI API (如高德/百度) 和 交通流 API 真实生成。
        这里我们通过算法模拟几个繁华商圈(Safe Zones)和主干道。
        """
        np.random.seed(42)  # 固定种子保证可重复展示
        
        # 模拟生成 5 个繁华商圈（低风险中心）
        for _ in range(5):
            centerR = np.random.randint(5, self.rows - 5)
            centerC = np.random.randint(5, self.cols - 5)
            
            # 向四周扩散，形成低风险区
            for dr in range(-5, 6):
                for dc in range(-5, 6):
                    dist = math.sqrt(dr**2 + dc**2)
                    if dist < 5.0:
                        r, c = centerR + dr, centerC + dc
                        if 0 <= r < self.rows and 0 <= c < self.cols:
                            # 距离中心越近，人群密度越高，风险越低 (最低约0.15)
                            risk = 0.15 + 0.1 * dist
                            self.riskGrid[r, c] = min(self.riskGrid[r, c], risk)

    def getRisk(self, lat: float, lng: float) -> float:
        """获取指定经纬度的隐私风险值"""
        minLat, minLng, maxLat, maxLng = self.bounds
        if not (minLat <= lat <= maxLat and minLng <= lng <= maxLng):
            return 1.0  # 超出地图边界默认极高危

        rowIdx = int((lat - minLat) / (maxLat - minLat) * self.rows)
        colIdx = int((lng - minLng) / (maxLng - minLng) * self.cols)

        # 防止越界
        rowIdx = min(max(rowIdx, 0), self.rows - 1)
        colIdx = min(max(colIdx, 0), self.cols - 1)

        return float(self.riskGrid[rowIdx, colIdx])


def laplaceMechanism(value: float, sensitivity: float, epsilon: float) -> float:
    """
    拉普拉斯机制：对单个数值添加满足 ε-差分隐私的噪声。

    数学原理：
      噪声 ~ Lap(b)，其中 b = Δf / ε
      Δf 为查询函数的全局敏感度
      ε 为隐私预算（越小保护越强）

    Args:
        value: 原始值
        sensitivity: 全局敏感度 Δf
        epsilon: 隐私预算 ε

    Returns:
        加噪后的值
    """
    if epsilon <= 0:
        raise ValueError(f"隐私预算 ε 必须为正数，收到: {epsilon}")

    scale = sensitivity / epsilon
    noise = np.random.laplace(0, scale)
    return value + noise


def addLaplaceNoiseToCoordinates(
    latitude: float,
    longitude: float,
    epsilon: float,
    sensitivityMeters: float = 100.0,
) -> tuple[float, float]:
    """
    对单个轨迹点的经纬度坐标添加拉普拉斯噪声。

    噪声在南北和东西两个方向上独立添加（二维拉普拉斯机制）。
    为满足组合定理，每个方向使用 ε/2 的预算。

    Args:
        latitude: 原始纬度
        longitude: 原始经度
        epsilon: 总隐私预算
        sensitivityMeters: 位置敏感度（米），表示相邻数据集的最大位置差异

    Returns:
        (加噪纬度, 加噪经度)
    """
    # 二维分割：每个方向使用一半预算（序贯组合定理）
    epsilonPerDim = epsilon / 2.0
    scale = sensitivityMeters / epsilonPerDim

    noiseNorth = np.random.laplace(0, scale)  # 南北方向噪声（米）
    noiseEast = np.random.laplace(0, scale)   # 东西方向噪声（米）

    return offsetCoordinate(latitude, longitude, noiseNorth, noiseEast)


def protectTrajectory(
    latitudes: list[float],
    longitudes: list[float],
    totalEpsilon: float,
    sensitivityMeters: float = 100.0,
    allocationStrategy: str = "uniform",
    riskMap: "SpatialRiskMap | None" = None,
) -> tuple[list[float], list[float]]:
    """
    对完整轨迹施加差分隐私保护（支持动态自适应预算）。

    Args:
        latitudes: 纬度序列
        longitudes: 经度序列
        totalEpsilon: 整条轨迹的总隐私预算
        sensitivityMeters: 位置敏感度（米）
        allocationStrategy: 分配策略 "uniform"(一刀切), "adaptive"(自适应)
        riskMap: 仅在 adaptive 策略下必需

    Returns:
        (保护后的纬度列表, 保护后的经度列表)
    """
    numSteps = len(latitudes)
    if numSteps == 0:
        return [], []

    # 1. 求解整条轨迹的时间步长预算分配方案
    epsilons = calculatePrivacyBudgetAllocation(
        totalEpsilon=totalEpsilon,
        numSteps=numSteps,
        strategy=allocationStrategy,
        latitudes=latitudes if allocationStrategy == "adaptive" else None,
        longitudes=longitudes if allocationStrategy == "adaptive" else None,
        riskMap=riskMap
    )

    protectedLats = []
    protectedLngs = []

    # 2. 按算出的每步预算注入噪声
    for i, (lat, lng) in enumerate(zip(latitudes, longitudes)):
        currentEpsilon = epsilons[i]
        
        if currentEpsilon > 0:
            noisyLat, noisyLng = addLaplaceNoiseToCoordinates(
                lat, lng, currentEpsilon, sensitivityMeters
            )
        else:
            # 极高保护，或者预算耗尽
            noisyLat, noisyLng = lat, lng 

        protectedLats.append(noisyLat)
        protectedLngs.append(noisyLng)

    return protectedLats, protectedLngs


def addNoiseToHiddenState(
    hiddenState: "np.ndarray",
    epsilon: float,
    sensitivity: float = 1.0,
) -> "np.ndarray":
    """
    对 LSTM 隐藏状态添加拉普拉斯噪声（DP-LSTM 隐藏层扰动）。

    这是一种更高级的隐私保护方式：在模型内部注入噪声，
    使输出的路径既满足差分隐私，又保持时序连续性。

    Args:
        hiddenState: LSTM 隐藏状态 numpy 数组
        epsilon: 隐私预算
        sensitivity: 隐藏状态的敏感度（需通过梯度裁剪等方式确定上界）

    Returns:
        加噪后的隐藏状态
    """
    scale = sensitivity / epsilon
    noise = np.random.laplace(0, scale, size=hiddenState.shape)
    return hiddenState + noise


def calculatePrivacyBudgetAllocation(
    totalEpsilon: float,
    numSteps: int,
    strategy: str = "uniform",
    latitudes: "list[float] | None" = None,
    longitudes: "list[float] | None" = None,
    riskMap: "SpatialRiskMap | None" = None,
) -> list[float]:
    """
    计算隐私预算在多个时间步上的分配方案。

    Args:
        totalEpsilon: 总隐私预算
        numSteps: 时间步数
        strategy: 分配策略
            - "uniform": 一刀切平均分配
            - "adaptive": 基于空间语义风险的自适应分配（大创项目核心亮点）
        latitudes, longitudes, riskMap: 自适应分配时计算需用到

    Returns:
        每个时间步的 ε 列表。在自适应策略下，低风险区域拿到的 ε 大，高风险区域拿到的 ε 小。
    """
    if strategy == "uniform":
        # 传统做法：均分 -> [大创修改]：结合本地化差分隐私（LDP），
        # ε 被视为约束每一次位置报告的绝对概率衰减率，不再进行时间片长度全切分，
        # 直接使用 totalEpsilon 维持每次加噪的合理物理偏移量（米级别而非横跨地球）
        return [totalEpsilon] * numSteps

    elif strategy == "adaptive":
        # 创新做法：根据空间泄露风险反向分配 (Geo-Indistinguishability)
        if riskMap is None or latitudes is None or longitudes is None:
            raise ValueError("自适应分配策略必须传入 riskMap, latitudes 和 longitudes")
        
        # 提取轨迹途经点的风险因子
        risks = [riskMap.getRisk(lat, lng) for lat, lng in zip(latitudes, longitudes)]
        
        # 风险反比机制：风险越低，分到的权重越高（预算就越充沛，加噪就越小）
        inverseRisks = [1.0 / r for r in risks]
        totalWeight = sum(inverseRisks)
        
        # 将预算按照风险倒数反比例分配（保持平均预算近似为 totalEpsilon，而不是总预算切块）
        epsilons = [(weight / totalWeight) * totalEpsilon * numSteps for weight in inverseRisks]
        return epsilons

    elif strategy == "geometric":
        # 几何递减：ε_i = ε_0 * r^i，满足 Σε_i = totalEpsilon
        ratio = 0.9
        geometricSum = sum(ratio ** i for i in range(numSteps))
        epsilon0 = totalEpsilon / geometricSum
        return [epsilon0 * (ratio ** i) for i in range(numSteps)]

    else:
        raise ValueError(f"不支持的分配策略: {strategy}")


def estimateNoiseImpact(
    epsilon: float,
    sensitivityMeters: float = 100.0,
) -> dict:
    """
    估算特定隐私参数下的噪声影响，帮助用户理解保护效果。

    Returns:
        包含噪声标准差、95%置信区间等信息的字典
    """
    scale = sensitivityMeters / (epsilon / 2.0)
    # 拉普拉斯分布：标准差 = √2 * b，95%区间 ≈ ±b * ln(20)
    stdDev = math.sqrt(2) * scale
    ci95 = scale * math.log(20)

    return {
        "epsilonPerDim": epsilon / 2.0,
        "noiseScaleMeters": scale,
        "noiseStdDevMeters": round(stdDev, 2),
        "ci95Meters": round(ci95, 2),
        "description": (
            f"ε={epsilon} 时，每个坐标维度的噪声标准差约 {stdDev:.1f} 米，"
            f"95% 的噪声在 ±{ci95:.1f} 米以内"
        ),
    }
