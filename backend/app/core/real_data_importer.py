"""
真实轨迹数据导入器
支持 CSV 和 JSON 格式的轨迹数据
"""

import json
import uuid
from typing import Optional

import pandas as pd
from app.core.trajectory_simulator import SimulatedPoint


class RealDataImporter:
    """真实轨迹数据导入器"""

    @staticmethod
    def import_from_csv(
            file_path: str,
            vehicle_id_col: str = "vehicle_id",
            lat_col: str = "latitude",
            lng_col: str = "longitude",
            speed_col: Optional[str] = "speed",
            heading_col: Optional[str] = "heading",
            timestamp_col: Optional[str] = "timestamp",
    ) -> dict[str, list[SimulatedPoint]]:
        """
        从 CSV 文件导入轨迹数据

        Args:
            file_path: CSV 文件路径
            vehicle_id_col: 车辆ID列名
            lat_col: 纬度列名
            lng_col: 经度列名
            speed_col: 速度列名（可选）
            heading_col: 方向角列名（可选）
            timestamp_col: 时间戳列名（可选）

        Returns:
            {车辆ID: [轨迹点列表]}
        """
        df = pd.read_csv(file_path)
        trajectories = {}

        for vehicle_id, group in df.groupby(vehicle_id_col):
            points = []
            for idx, row in group.iterrows():
                point = SimulatedPoint(
                    vehicleId=str(vehicle_id),
                    timestamp=float(row.get(timestamp_col, idx * 5.0)) if timestamp_col else float(idx * 5.0),
                    latitude=float(row[lat_col]),
                    longitude=float(row[lng_col]),
                    speed=float(row.get(speed_col, 40.0)) if speed_col and speed_col in row else 40.0,
                    heading=float(row.get(heading_col, 0.0)) if heading_col and heading_col in row else 0.0,
                )
                points.append(point)

            if points:
                trajectories[str(vehicle_id)] = points

        return trajectories

    @staticmethod
    def import_from_json(
            file_path: str,
            format_type: str = "custom"
    ) -> dict[str, list[SimulatedPoint]]:
        """
        从 JSON 文件导入轨迹数据

        Args:
            file_path: JSON 文件路径
            format_type: 格式类型 ('geojson' 或 'custom')

        Returns:
            {车辆ID: [轨迹点列表]}
        """
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        trajectories = {}

        if format_type == "geojson":
            trajectories = RealDataImporter._parse_geojson(data)
        else:
            trajectories = RealDataImporter._parse_custom_json(data)

        return trajectories

    @staticmethod
    def _parse_geojson(data: dict) -> dict[str, list[SimulatedPoint]]:
        """解析 GeoJSON 格式"""
        trajectories = {}

        features = data.get("features", [])
        for feature in features:
            properties = feature.get("properties", {})
            geometry = feature.get("geometry", {})

            vehicle_id = properties.get("vehicle_id", f"V-{uuid.uuid4().hex[:8]}")
            coords = geometry.get("coordinates", [])

            points = []
            for idx, coord in enumerate(coords):
                if len(coord) >= 2:
                    point = SimulatedPoint(
                        vehicleId=str(vehicle_id),
                        timestamp=properties.get("timestamp", idx * 5.0),
                        latitude=float(coord[1]),
                        longitude=float(coord[0]),
                        speed=properties.get("speed", 40.0),
                        heading=properties.get("heading", 0.0),
                    )
                    points.append(point)

            if points:
                trajectories[str(vehicle_id)] = points

        return trajectories

    @staticmethod
    def _parse_custom_json(data: dict) -> dict[str, list[SimulatedPoint]]:
        """解析自定义 JSON 格式"""
        trajectories = {}

        if isinstance(data, list):
            for item in data:
                vehicle_id = item.get("vehicle_id", f"V-{uuid.uuid4().hex[:8]}")
                points_data = item.get("points", item.get("trajectory", []))

                points = []
                for idx, pt in enumerate(points_data):
                    point = SimulatedPoint(
                        vehicleId=str(vehicle_id),
                        timestamp=float(pt.get("timestamp", idx * 5.0)),
                        latitude=float(pt.get("latitude", pt.get("lat", 0))),
                        longitude=float(pt.get("longitude", pt.get("lng", 0))),
                        speed=float(pt.get("speed", 40.0)),
                        heading=float(pt.get("heading", 0.0)),
                    )
                    points.append(point)

                if points:
                    trajectories[str(vehicle_id)] = points
        elif isinstance(data, dict):
            for vehicle_id, points_data in data.items():
                points = []
                for idx, pt in enumerate(points_data):
                    point = SimulatedPoint(
                        vehicleId=str(vehicle_id),
                        timestamp=float(pt.get("timestamp", idx * 5.0)),
                        latitude=float(pt.get("latitude", pt.get("lat", 0))),
                        longitude=float(pt.get("longitude", pt.get("lng", 0))),
                        speed=float(pt.get("speed", 40.0)),
                        heading=float(pt.get("heading", 0.0)),
                    )
                    points.append(point)

                if points:
                    trajectories[str(vehicle_id)] = points

        return trajectories
