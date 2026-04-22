"""
隐私保护 API

提供差分隐私保护应用、配置查询、效果对比等接口。
"""

from flask import Blueprint, request, jsonify

from app import db
from app.models.schemas import Trajectory, TrajectoryPoint
from app.core.differential_privacy import (
    protectTrajectory,
    estimateNoiseImpact,
    calculatePrivacyBudgetAllocation,
    SpatialRiskMap
)

privacyBp = Blueprint("privacy", __name__)


def _successResponse(data, statusCode=200):
    return jsonify({"ok": True, "data": data}), statusCode


def _errorResponse(message, code="UNKNOWN_ERROR", statusCode=400):
    return jsonify({
        "ok": False,
        "error": {"code": code, "message": message},
    }), statusCode


@privacyBp.route("/apply", methods=["POST"])
def applyPrivacyProtection():
    """
    对指定轨迹施加差分隐私保护。

    请求体：
    {
        "trajectoryIds": [1, 2, 3],
        "epsilon": 1.0,
        "sensitivityMeters": 100.0,
        "budgetStrategy": "adaptive"  # 或 "uniform"
    }

    保护后的轨迹以新记录存入数据库，关联原始轨迹 ID。
    """
    try:
        body = request.get_json(force=True)
        trajectoryIds = body.get("trajectoryIds", [])
        epsilon = body.get("epsilon", 1.0)
        sensitivityMeters = body.get("sensitivityMeters", 100.0)
        budgetStrategy = body.get("budgetStrategy", "uniform")

        if not trajectoryIds:
            return _errorResponse("请提供要保护的轨迹 ID 列表", "INVALID_PARAM")

        if epsilon <= 0:
            return _errorResponse("隐私预算 ε 必须为正数", "INVALID_PARAM")
            
        # 如果是自适应策略，初始化时空语义风险地图（此处可用单例模式优化，演示每次实例化）
        riskMap = None
        if budgetStrategy == "adaptive":
            riskMap = SpatialRiskMap()

        protectedIds = []
        for trajId in trajectoryIds:
            traj = Trajectory.query.get(trajId)
            if not traj:
                continue

            points = (
                TrajectoryPoint.query
                .filter_by(trajectoryId=trajId)
                .order_by(TrajectoryPoint.seqIndex)
                .all()
            )

            if not points:
                continue

            latitudes = [p.latitude for p in points]
            longitudes = [p.longitude for p in points]

            # 施加空间自适应差分隐私保护
            protectedLats, protectedLngs = protectTrajectory(
                latitudes, longitudes,
                totalEpsilon=epsilon,
                sensitivityMeters=sensitivityMeters,
                allocationStrategy=budgetStrategy,
                riskMap=riskMap
            )

            # 保存保护后的轨迹
            protectedTraj = Trajectory(
                vehicleId=traj.vehicleId + "-DP",
                isProtected=True,
                epsilon=epsilon,
                originalTrajectoryId=trajId,
            )
            db.session.add(protectedTraj)
            db.session.flush()

            for idx, pt in enumerate(points):
                newPoint = TrajectoryPoint(
                    trajectoryId=protectedTraj.id,
                    seqIndex=idx,
                    latitude=protectedLats[idx],
                    longitude=protectedLngs[idx],
                    speed=pt.speed,
                    heading=pt.heading,
                    timestamp=pt.timestamp,
                )
                db.session.add(newPoint)

            protectedIds.append(protectedTraj.id)

        db.session.commit()

        return _successResponse({
            "protectedCount": len(protectedIds),
            "protectedTrajectoryIds": protectedIds,
            "epsilon": epsilon,
            "sensitivityMeters": sensitivityMeters,
        }, 201)

    except Exception as e:
        db.session.rollback()
        return _errorResponse(
            f"隐私保护应用失败: {str(e)}", "PRIVACY_ERROR", 500
        )


@privacyBp.route("/config", methods=["GET"])
def getPrivacyConfig():
    """获取当前隐私配置与噪声影响估算"""
    epsilon = request.args.get("epsilon", 1.0, type=float)
    sensitivityMeters = request.args.get("sensitivityMeters", 100.0, type=float)

    impact = estimateNoiseImpact(epsilon, sensitivityMeters)

    return _successResponse({
        "epsilon": epsilon,
        "sensitivityMeters": sensitivityMeters,
        "impact": impact,
    })


@privacyBp.route("/compare", methods=["POST"])
def comparePrivacyEffects():
    """
    对比不同 ε 值下的噪声影响。

    请求体：
    {
        "epsilonValues": [0.1, 0.5, 1.0, 5.0, 10.0],
        "sensitivityMeters": 100.0
    }
    """
    try:
        body = request.get_json(force=True)
        epsilonValues = body.get("epsilonValues", [0.1, 0.5, 1.0, 5.0, 10.0])
        sensitivityMeters = body.get("sensitivityMeters", 100.0)

        results = []
        for eps in epsilonValues:
            impact = estimateNoiseImpact(eps, sensitivityMeters)
            results.append({
                "epsilon": eps,
                **impact,
            })

        return _successResponse({"comparisons": results})

    except Exception as e:
        return _errorResponse(
            f"对比分析失败: {str(e)}", "COMPARE_ERROR", 500
        )
