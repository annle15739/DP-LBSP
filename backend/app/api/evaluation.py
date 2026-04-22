"""
评估 API

提供隐私与数据效用的综合评估接口。
"""

from flask import Blueprint, request, jsonify

from app import db
from app.models.schemas import Trajectory, TrajectoryPoint, EvaluationResult
from app.core.evaluator import runFullEvaluation

evaluationBp = Blueprint("evaluation", __name__)


def _successResponse(data, statusCode=200):
    return jsonify({"ok": True, "data": data}), statusCode


def _errorResponse(message, code="UNKNOWN_ERROR", statusCode=400):
    return jsonify({
        "ok": False,
        "error": {"code": code, "message": message},
    }), statusCode


@evaluationBp.route("/run", methods=["POST"])
def runEvaluation():
    """
    运行隐私与效用评估。

    请求体：
    {
        "originalTrajectoryIds": [1, 2, 3],
        "protectedTrajectoryIds": [4, 5, 6],
        "kAnonymityThreshold": 500.0
    }

    或自动匹配模式：
    {
        "epsilon": 1.0,
        "kAnonymityThreshold": 500.0
    }
    """
    try:
        body = request.get_json(force=True)
        kThreshold = body.get("kAnonymityThreshold", 500.0)

        originalIds = body.get("originalTrajectoryIds")
        protectedIds = body.get("protectedTrajectoryIds")

        # 自动匹配模式：根据 epsilon 查找对应的原始/保护轨迹对
        if not originalIds or not protectedIds:
            epsilon = body.get("epsilon")

            # 查找所有保护后的轨迹
            protectedQuery = Trajectory.query.filter_by(isProtected=True)
            if epsilon:
                protectedQuery = protectedQuery.filter_by(epsilon=epsilon)

            protectedTrajs = protectedQuery.all()

            if not protectedTrajs:
                return _errorResponse(
                    "没有找到保护后的轨迹数据，请先施加隐私保护",
                    "NO_DATA",
                )

            # 建立原始-保护对应关系
            originalIds = []
            protectedIds = []
            for pt in protectedTrajs:
                if pt.originalTrajectoryId:
                    originalIds.append(pt.originalTrajectoryId)
                    protectedIds.append(pt.id)
            epsilon = protectedTrajs[0].epsilon or 1.0
        else:
            epsilon = body.get("epsilon", 1.0)

        if not originalIds or not protectedIds:
            return _errorResponse(
                "无法匹配原始与保护后的轨迹对",
                "NO_MATCHING_DATA",
            )

        # 从数据库加载轨迹点
        def loadTrajectoryPoints(trajId):
            points = (
                TrajectoryPoint.query
                .filter_by(trajectoryId=trajId)
                .order_by(TrajectoryPoint.seqIndex)
                .all()
            )
            return [(p.latitude, p.longitude) for p in points]

        originalTrajectories = [
            loadTrajectoryPoints(tid) for tid in originalIds
        ]
        protectedTrajectories = [
            loadTrajectoryPoints(tid) for tid in protectedIds
        ]

        # 过滤掉空轨迹
        validPairs = [
            (orig, prot) for orig, prot in
            zip(originalTrajectories, protectedTrajectories)
            if orig and prot
        ]

        if not validPairs:
            return _errorResponse("没有有效的轨迹数据可评估", "EMPTY_DATA")

        originalTrajectories = [p[0] for p in validPairs]
        protectedTrajectories = [p[1] for p in validPairs]

        # 运行评估
        result = runFullEvaluation(
            originalTrajectories,
            protectedTrajectories,
            epsilon=epsilon,
            kAnonymityThreshold=kThreshold,
        )

        # 保存评估结果
        evalRecord = EvaluationResult(
            epsilon=epsilon,
            locationEntropy=result["locationEntropy"],
            trajectoryDtw=result["trajectoryDtw"],
            kAnonymity=result["kAnonymity"],
            computationTimeMs=result["computationTimeMs"],
        )
        db.session.add(evalRecord)
        db.session.commit()

        result["evaluationId"] = evalRecord.id

        return _successResponse(result)

    except Exception as e:
        db.session.rollback()
        return _errorResponse(f"评估失败: {str(e)}", "EVAL_ERROR", 500)


@evaluationBp.route("/results", methods=["GET"])
def getEvaluationResults():
    """
    获取评估结果列表。

    查询参数：
    - limit: 返回数量（默认 20）
    """
    try:
        limit = request.args.get("limit", 20, type=int)

        results = (
            EvaluationResult.query
            .order_by(EvaluationResult.id.desc())
            .limit(limit)
            .all()
        )

        return _successResponse({
            "items": [r.toDict() for r in results],
        })

    except Exception as e:
        return _errorResponse(f"查询结果失败: {str(e)}", "QUERY_ERROR", 500)


@evaluationBp.route("/batch-compare", methods=["POST"])
def batchCompare():
    """
    批量对比不同 ε 值下的评估结果。

    请求体：
    {
        "epsilonValues": [0.1, 0.5, 1.0, 5.0, 10.0]
    }

    从数据库中查找对应 ε 值的评估结果。
    """
    try:
        body = request.get_json(force=True)
        epsilonValues = body.get("epsilonValues", [0.1, 0.5, 1.0, 5.0, 10.0])

        comparisons = []
        for eps in epsilonValues:
            result = (
                EvaluationResult.query
                .filter_by(epsilon=eps)
                .order_by(EvaluationResult.id.desc())
                .first()
            )
            if result:
                comparisons.append(result.toDict())
            else:
                comparisons.append({
                    "epsilon": eps,
                    "status": "no_data",
                    "message": f"ε={eps} 无评估数据",
                })

        return _successResponse({"comparisons": comparisons})

    except Exception as e:
        return _errorResponse(f"批量对比失败: {str(e)}", "COMPARE_ERROR", 500)
