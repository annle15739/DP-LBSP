"""
轨迹数据 API

提供轨迹生成、查询、删除等接口。
"""

from flask import Blueprint, request, jsonify, current_app
import os
import tempfile
import json
from werkzeug.utils import secure_filename


from app import db
from app.models.schemas import Trajectory, TrajectoryPoint
from app.core.real_data_importer import RealDataImporter
from app.core.trajectory_simulator import (
    TrajectoryConfig,
    generateTrajectories,
)

trajectoriesBp = Blueprint("trajectories", __name__)


def _successResponse(data, statusCode=200):
    """统一成功响应格式"""
    return jsonify({"ok": True, "data": data}), statusCode


def _errorResponse(message, code="UNKNOWN_ERROR", statusCode=400):
    """统一错误响应格式"""
    return jsonify({
        "ok": False,
        "error": {"code": code, "message": message},
    }), statusCode


@trajectoriesBp.route("/generate", methods=["POST"])
def generateTrajectoryData():
    """
    生成模拟轨迹数据并存入数据库。

    请求体：
    {
        "vehicleCount": 50,
        "timeSteps": 100,
        "samplingInterval": 5,
        "gridRows": 20,
        "gridCols": 20,
        "speedRange": [20, 80]
    }
    """
    try:
        body = request.get_json(force=True)

        speedRange = body.get("speedRange", [20, 80])
        config = TrajectoryConfig(
            vehicleCount=body.get("vehicleCount", 50),
            timeSteps=body.get("timeSteps", 100),
            samplingInterval=body.get("samplingInterval", 5.0),
            gridRows=body.get("gridRows", 20),
            gridCols=body.get("gridCols", 20),
            speedRange=tuple(speedRange),
        )

        trajectories = generateTrajectories(config)

        savedIds = []
        for vehicleId, points in trajectories.items():
            traj = Trajectory(vehicleId=vehicleId)
            db.session.add(traj)
            db.session.flush()  # 获取自增 ID

            for idx, pt in enumerate(points):
                trajPoint = TrajectoryPoint(
                    trajectoryId=traj.id,
                    seqIndex=idx,
                    latitude=pt.latitude,
                    longitude=pt.longitude,
                    speed=pt.speed,
                    heading=pt.heading,
                    timestamp=pt.timestamp,
                )
                db.session.add(trajPoint)

            savedIds.append(traj.id)

        db.session.commit()

        return _successResponse({
            "generatedCount": len(savedIds),
            "trajectoryIds": savedIds,
            "config": {
                "vehicleCount": config.vehicleCount,
                "timeSteps": config.timeSteps,
                "samplingInterval": config.samplingInterval,
            },
        }, 201)

    except Exception as e:
        db.session.rollback()
        return _errorResponse(f"生成轨迹数据失败: {str(e)}", "GENERATE_ERROR", 500)


@trajectoriesBp.route("/upload", methods=["POST"])
def uploadRealData():
    """
    上传真实轨迹数据文件（CSV 或 JSON）

    请求体（multipart/form-data）：
    - file: 轨迹数据文件
    - format: 文件格式 ('csv' 或 'json')
    - config: JSON 字符串，包含列名映射配置（仅 CSV 需要）
    """
    try:
        if 'file' not in request.files:
            return _errorResponse("未找到上传文件", "NO_FILE", 400)

        file = request.files['file']
        if file.filename == '':
            return _errorResponse("文件名为空", "EMPTY_FILENAME", 400)

        format_type = request.form.get('format', 'csv').lower()
        config_str = request.form.get('config', '{}')

        if format_type not in ['csv', 'json']:
            return _errorResponse("不支持的文件格式", "UNSUPPORTED_FORMAT", 400)

        filename = secure_filename(file.filename)
        ext = os.path.splitext(filename)[1].lower()

        if format_type == 'csv' and ext not in ['.csv']:
            return _errorResponse("CSV 格式需要 .csv 文件", "INVALID_EXTENSION", 400)
        if format_type == 'json' and ext not in ['.json', '.geojson']:
            return _errorResponse("JSON 格式需要 .json 文件", "INVALID_EXTENSION", 400)

        temp_dir = tempfile.mkdtemp()
        temp_path = os.path.join(temp_dir, filename)
        file.save(temp_path)

        try:
            if format_type == 'csv':
                col_config = json.loads(config_str) if config_str else {}
                trajectories = RealDataImporter.import_from_csv(
                    temp_path,
                    vehicle_id_col=col_config.get('vehicle_id_col', 'vehicle_id'),
                    lat_col=col_config.get('lat_col', 'latitude'),
                    lng_col=col_config.get('lng_col', 'longitude'),
                    speed_col=col_config.get('speed_col'),
                    heading_col=col_config.get('heading_col'),
                    timestamp_col=col_config.get('timestamp_col'),
                )
            else:
                geojson_format = 'geojson' if ext == '.geojson' else 'custom'
                trajectories = RealDataImporter.import_from_json(temp_path, geojson_format)
        finally:
            os.remove(temp_path)
            os.rmdir(temp_dir)

        if not trajectories:
            return _errorResponse("文件中未找到有效轨迹数据", "NO_DATA", 400)

        savedIds = []
        totalPoints = 0
        for vehicleId, points in trajectories.items():
            traj = Trajectory(vehicleId=vehicleId)
            db.session.add(traj)
            db.session.flush()

            for idx, pt in enumerate(points):
                trajPoint = TrajectoryPoint(
                    trajectoryId=traj.id,
                    seqIndex=idx,
                    latitude=pt.latitude,
                    longitude=pt.longitude,
                    speed=pt.speed,
                    heading=pt.heading,
                    timestamp=pt.timestamp,
                )
                db.session.add(trajPoint)
                totalPoints += 1

            savedIds.append(traj.id)

        db.session.commit()

        return _successResponse({
            "uploadedCount": len(savedIds),
            "totalPoints": totalPoints,
            "trajectoryIds": savedIds,
            "message": f"成功导入 {len(savedIds)} 条轨迹，共 {totalPoints} 个轨迹点"
        }, 201)

    except Exception as e:
        db.session.rollback()
        return _errorResponse(f"上传失败: {str(e)}", "UPLOAD_ERROR", 500)


@trajectoriesBp.route("", methods=["GET"])
def listTrajectories():
    """
    获取轨迹列表。

    查询参数：
    - page: 页码（默认 1）
    - pageSize: 每页大小（默认 20）
    - isProtected: 是否已保护（可选）
    """
    try:
        page = request.args.get("page", 1, type=int)
        pageSize = request.args.get("pageSize", 20, type=int)
        isProtected = request.args.get("isProtected", type=str)

        query = Trajectory.query

        if isProtected is not None:
            query = query.filter_by(
                isProtected=isProtected.lower() == "true"
            )

        query = query.order_by(Trajectory.id.desc())
        pagination = query.paginate(
            page=page, per_page=pageSize, error_out=False
        )

        return _successResponse({
            "items": [t.toDict() for t in pagination.items],
            "total": pagination.total,
            "page": page,
            "pageSize": pageSize,
        })

    except Exception as e:
        return _errorResponse(f"查询轨迹失败: {str(e)}", "QUERY_ERROR", 500)


@trajectoriesBp.route("/<int:trajectoryId>", methods=["GET"])
def getTrajectoryDetail(trajectoryId: int):
    """获取单条轨迹详情（含所有轨迹点）"""
    try:
        traj = Trajectory.query.get(trajectoryId)
        if not traj:
            return _errorResponse("轨迹不存在", "NOT_FOUND", 404)

        points = (
            TrajectoryPoint.query
            .filter_by(trajectoryId=trajectoryId)
            .order_by(TrajectoryPoint.seqIndex)
            .all()
        )

        data = traj.toDict()
        data["points"] = [p.toDict() for p in points]

        return _successResponse(data)

    except Exception as e:
        return _errorResponse(f"查询轨迹详情失败: {str(e)}", "QUERY_ERROR", 500)


@trajectoriesBp.route("", methods=["DELETE"])
def clearTrajectories():
    """清空所有轨迹数据"""
    try:
        TrajectoryPoint.query.delete()
        Trajectory.query.delete()
        db.session.commit()
        return _successResponse({"message": "所有轨迹数据已清除"})
    except Exception as e:
        db.session.rollback()
        return _errorResponse(f"清除数据失败: {str(e)}", "DELETE_ERROR", 500)
