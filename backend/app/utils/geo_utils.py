"""
地理坐标工具函数
"""

import math

# 地球半径（米）
EARTH_RADIUS_M = 6371000.0


def haversineDistance(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """
    使用 Haversine 公式计算两点之间的球面距离（单位：米）。

    为什么用 Haversine 而非欧氏距离：
    经纬度是球面坐标系，直接做差会在高纬度地区产生较大误差。
    Haversine 公式适合短-中距离计算，精度足够本项目使用。
    """
    lat1R, lat2R = math.radians(lat1), math.radians(lat2)
    dLat = math.radians(lat2 - lat1)
    dLng = math.radians(lng2 - lng1)

    a = (
        math.sin(dLat / 2) ** 2
        + math.cos(lat1R) * math.cos(lat2R) * math.sin(dLng / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_M * c


def calculateBearing(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """
    计算从点1到点2的方位角（0-360度，北为0，顺时针增加）。

    用于计算车辆行驶方向（heading），作为 LSTM 输入特征。
    """
    lat1R, lat2R = math.radians(lat1), math.radians(lat2)
    dLng = math.radians(lng2 - lng1)

    x = math.sin(dLng) * math.cos(lat2R)
    y = (
        math.cos(lat1R) * math.sin(lat2R)
        - math.sin(lat1R) * math.cos(lat2R) * math.cos(dLng)
    )
    bearing = math.degrees(math.atan2(x, y))
    return (bearing + 360) % 360


def offsetCoordinate(
    lat: float, lng: float, dNorthM: float, dEastM: float
) -> tuple[float, float]:
    """
    根据南北/东西偏移量（米）计算新坐标。

    用于在轨迹点上叠加差分隐私噪声后映射回经纬度。

    Args:
        lat: 原始纬度
        lng: 原始经度
        dNorthM: 向北偏移量（米，负值表示向南）
        dEastM: 向东偏移量（米，负值表示向西）

    Returns:
        (新纬度, 新经度)
    """
    dLat = dNorthM / EARTH_RADIUS_M
    dLng = dEastM / (EARTH_RADIUS_M * math.cos(math.radians(lat)))
    return lat + math.degrees(dLat), lng + math.degrees(dLng)
