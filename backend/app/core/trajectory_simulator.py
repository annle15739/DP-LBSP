"""
车辆轨迹模拟器

策略：网格化 + 随机游走（即车俩的下一步随机选择相邻的点）
     再通过  速度、方向、GPS噪声  使得轨迹不像完全理想直线
"""

import random
import math
import uuid
from dataclasses import dataclass, field

import numpy as np

from app.utils.geo_utils import calculateBearing


@dataclass
class RoadNetwork:
    """
    网格化城市路网模型。

    使用经纬度网格表示交叉口（节点），相邻节点之间的连线表示道路（边）。
    每条道路有速度限制属性，用于约束车辆行驶速度。
    """
    # 路网中心坐标（默认以北京天安门附近为中心）
    centerLat: float = 39.9042
    centerLng: float = 116.4074
    # 网格行列数
    rows: int = 20
    cols: int = 20
    # 网格间距（经纬度增量，约 100-200 米）
    # 上下两个相邻节点，纬度差 0.001
    # 左右两个相邻节点，经度差 0.0012
    latStep: float = 0.001
    lngStep: float = 0.0012
    # 节点坐标与邻接关系（init 时构建）
    # 存所有节点
    nodes: list[tuple[float, float]] = field(default_factory=list)
    # 存每个节点的邻接表
    adjacency: dict[int, list[int]] = field(default_factory=dict)

    def __post_init__(self):
        self._buildGrid()

    def _buildGrid(self):
        """构建网格路网，节点为网格交叉口"""
        self.nodes = []
        self.adjacency = {}

        startLat = self.centerLat - (self.rows / 2) * self.latStep
        startLng = self.centerLng - (self.cols / 2) * self.lngStep

        # 生成每个节点
        for r in range(self.rows):
            for c in range(self.cols):
                lat = startLat + r * self.latStep
                lng = startLng + c * self.lngStep
                nodeId = r * self.cols + c
                self.nodes.append((lat, lng))
                # 四方向邻接（可以向四面八方走）
                neighbors = []
                if r > 0:
                    neighbors.append((r - 1) * self.cols + c)
                if r < self.rows - 1:
                    neighbors.append((r + 1) * self.cols + c)
                if c > 0:
                    neighbors.append(r * self.cols + (c - 1))
                if c < self.cols - 1:
                    neighbors.append(r * self.cols + (c + 1))
                self.adjacency[nodeId] = neighbors

    def getNodeCoord(self, nodeId: int) -> tuple[float, float]:
        """获取节点坐标"""
        return self.nodes[nodeId]

    @property
    def nodeCount(self) -> int:
        return len(self.nodes)


@dataclass
class TrajectoryConfig:
    """轨迹生成配置"""
    # 默认50辆车
    vehicleCount: int = 50
    # 每辆车生成100个轨迹点
    timeSteps: int = 100
    # 采样间隔
    samplingInterval: float = 5.0  # 秒
    # 速度范围
    speedRange: tuple[float, float] = (20.0, 80.0)  # km/h
    gridRows: int = 20
    gridCols: int = 20


@dataclass
class SimulatedPoint:
    """模拟轨迹点"""
    # 单个轨迹点的信息，可用于后期  存JSON、转DataFrame、做训练样本
    vehicleId: str
    timestamp: float
    latitude: float
    longitude: float
    speed: float
    # 当前朝向
    heading: float


def generateTrajectories(config: TrajectoryConfig) -> dict[str, list[SimulatedPoint]]:
    """
    生成多辆车的模拟轨迹。

    策略：每辆车从路网随机节点出发，按随机游走方式在路网上移动。
    在相邻节点之间做线性插值生成中间点，添加微小随机扰动模拟 GPS 抖动。

    Args:
        config: 轨迹生成配置

    Returns:
        字典 {车辆ID: [轨迹点列表]}
    """
    road = RoadNetwork(
        rows=config.gridRows,
        cols=config.gridCols,
    )

    allTrajectories: dict[str, list[SimulatedPoint]] = {}

    for _ in range(config.vehicleCount):
        vehicleId = f"V-{uuid.uuid4().hex[:8]}"
        points = _generateSingleTrajectory(vehicleId, road, config)
        allTrajectories[vehicleId] = points

    return allTrajectories


def _generateSingleTrajectory(
    vehicleId: str,
    road: RoadNetwork,
    config: TrajectoryConfig,
) -> list[SimulatedPoint]:
    """
    生成单辆车的轨迹。

    随机游走 + 节点间插值 + GPS 噪声，使轨迹看起来自然。
    """
    points: list[SimulatedPoint] = []
    currentNode = random.randint(0, road.nodeCount - 1)
    timestamp = 0.0

    for step in range(config.timeSteps):
        # 选择下一个节点（从邻居中随机选一个，带一定惯性偏好）
        neighbors = road.adjacency[currentNode]
        nextNode = random.choice(neighbors)

        currentCoord = road.getNodeCoord(currentNode)
        nextCoord = road.getNodeCoord(nextNode)

        # 随机速度（km/h → m/s）
        speedKmh = random.uniform(*config.speedRange)
        speedMs = speedKmh / 3.6

        # 在两个节点之间做插值（一步表示从 currentNode 到 nextNode）
        # 添加微小 GPS 噪声（标准差约 2-5 米 ≈ 0.00002-0.00005 度）
        # 并不直接使用节点信息，而是在当前节点周围加一点高斯噪声
        gpsNoise = 0.00003
        lat = currentCoord[0] + random.gauss(0, gpsNoise)
        lng = currentCoord[1] + random.gauss(0, gpsNoise)
        heading = calculateBearing(
            currentCoord[0], currentCoord[1],
            nextCoord[0], nextCoord[1]
        )

        points.append(SimulatedPoint(
            vehicleId=vehicleId,
            timestamp=timestamp,
            latitude=lat,
            longitude=lng,
            speed=speedKmh,
            heading=heading,
        ))

        currentNode = nextNode
        timestamp += config.samplingInterval

    return points


def trajectoriesToNumpyArrays(
    trajectories: dict[str, list[SimulatedPoint]],
    seqLength: int = 20,
) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """
    将轨迹数据转换为 LSTM 训练用的 NumPy 数组（滑动窗口切分）。

    Args:
        trajectories: {车辆ID: [轨迹点列表]}
        seqLength: 滑动窗口大小

    Returns:
        (X, Y, vehicleIds)
        X: shape (N, seqLength, 4) — lat, lng, speed, heading
        Y: shape (N, 2)            — 预测下一步的 lat, lng
        vehicleIds: 每条样本对应的车辆 ID
    """
    allX, allY, allVids = [], [], []

    for vid, points in trajectories.items():
        if len(points) <= seqLength:
            continue
        # 简单归一化
        features = np.array([
            [p.latitude, p.longitude, p.speed / 100.0, p.heading / 360.0]
            for p in points
        ], dtype=np.float32)

        for i in range(len(features) - seqLength):
            allX.append(features[i: i + seqLength])
            allY.append(features[i + seqLength, :2])  # 只取 lat, lng
            allVids.append(vid)

    return np.array(allX), np.array(allY), allVids
