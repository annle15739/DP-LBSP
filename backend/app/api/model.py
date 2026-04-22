"""
LSTM 模型 API

提供模型训练、状态查询、路径预测、虚假路径生成等接口。
"""

import os
import threading
import time

from flask import Blueprint, request, jsonify, current_app

import numpy as np

from app import db
from app.models.schemas import Trajectory, TrajectoryPoint, ModelRecord
from app.core.trajectory_simulator import trajectoriesToNumpyArrays, SimulatedPoint
from app.core.lstm_model import TrajectoryLSTM, LSTMTrainer
from app.core.path_generator import generateFakePath, generateMultipleFakePaths

modelBp = Blueprint("model", __name__)

# 全局训练状态管理（简单实现，适合单机场景）
_trainingState = {
    "isTraining": False,
    "recordId": None,
    "currentEpoch": 0,
    "totalEpochs": 0,
    "currentLoss": None,
    "message": "",
}

# 全局缓存（已训练的模型实例）
_trainedModel: TrajectoryLSTM | None = None
_modelTrainer: LSTMTrainer | None = None


def _successResponse(data, statusCode=200):
    return jsonify({"ok": True, "data": data}), statusCode


def _errorResponse(message, code="UNKNOWN_ERROR", statusCode=400):
    return jsonify({
        "ok": False,
        "error": {"code": code, "message": message},
    }), statusCode


@modelBp.route("/train", methods=["POST"])
def startTraining():
    """
    启动 LSTM 模型训练。

    训练在后台线程执行，通过 /status 接口查询进度。

    请求体：
    {
        "epochs": 50,
        "batchSize": 32,
        "learningRate": 0.001,
        "hiddenSize": 128,
        "numLayers": 2,
        "seqLength": 20,
        "trainRatio": 0.8
    }
    """
    global _trainingState

    if _trainingState["isTraining"]:
        return _errorResponse("已有训练任务在执行中", "TRAINING_IN_PROGRESS")

    try:
        body = request.get_json(force=True)
        epochs = body.get("epochs", 50)
        batchSize = body.get("batchSize", 32)
        learningRate = body.get("learningRate", 0.001)
        hiddenSize = body.get("hiddenSize", 128)
        numLayers = body.get("numLayers", 2)
        seqLength = body.get("seqLength", 20)
        trainRatio = body.get("trainRatio", 0.8)

        # 从数据库加载原始（未保护的）轨迹数据
        trajectories = Trajectory.query.filter_by(isProtected=False).all()
        if not trajectories:
            return _errorResponse(
                "没有可用的训练数据，请先生成轨迹数据",
                "NO_DATA",
            )

        # 创建训练记录
        record = ModelRecord(
            modelName=f"lstm-h{hiddenSize}-l{numLayers}",
            epochs=epochs,
            learningRate=learningRate,
            hiddenSize=hiddenSize,
            numLayers=numLayers,
            status="training",
        )
        db.session.add(record)
        db.session.commit()
        
        recordId = record.id

        # 准备将数据库轨迹转为 SimulatedPoint 格式
        allTrajectories = {}
        for traj in trajectories:
            points = (
                TrajectoryPoint.query
                .filter_by(trajectoryId=traj.id)
                .order_by(TrajectoryPoint.seqIndex)
                .all()
            )
            simPoints = [
                SimulatedPoint(
                    vehicleId=traj.vehicleId,
                    timestamp=p.timestamp,
                    latitude=p.latitude,
                    longitude=p.longitude,
                    speed=p.speed or 0.0,
                    heading=p.heading or 0.0,
                )
                for p in points
            ]
            allTrajectories[traj.vehicleId] = simPoints

        # 转为训练数据
        X, Y, _ = trajectoriesToNumpyArrays(allTrajectories, seqLength)

        if len(X) == 0:
            record.status = "failed"
            db.session.commit()
            return _errorResponse(
                "数据量不足，无法构建训练样本",
                "INSUFFICIENT_DATA",
            )

        # 划分训练/验证集
        splitIdx = int(len(X) * trainRatio)
        trainX, valX = X[:splitIdx], X[splitIdx:]
        trainY, valY = Y[:splitIdx], Y[splitIdx:]

        modelSaveDir = current_app.config.get("MODEL_SAVE_DIR", "./saved_models")
        modelPath = os.path.join(modelSaveDir, f"model_{recordId}.pt")
        record.modelPath = modelPath
        db.session.commit()

        # 在后台线程中执行训练
        appContext = current_app._get_current_object()

        def _trainInBackground():
            global _trainingState, _trainedModel, _modelTrainer

            _trainingState.update({
                "isTraining": True,
                "recordId": recordId,
                "totalEpochs": epochs,
                "currentEpoch": 0,
                "currentLoss": None,
                "message": "训练开始",
            })

            try:
                model = TrajectoryLSTM(
                    inputSize=trainX.shape[2],
                    hiddenSize=hiddenSize,
                    numLayers=numLayers,
                )
                trainer = LSTMTrainer(model, learningRate=learningRate)

                def onEpochEnd(epoch, trainLoss, valLoss):
                    _trainingState.update({
                        "currentEpoch": epoch + 1,
                        "currentLoss": trainLoss,
                        "message": (
                            f"Epoch {epoch + 1}/{epochs}, "
                            f"训练损失: {trainLoss:.6f}"
                            + (f", 验证损失: {valLoss:.6f}" if valLoss else "")
                        ),
                    })

                result = trainer.train(
                    trainX, trainY,
                    valX if len(valX) > 0 else None,
                    valY if len(valY) > 0 else None,
                    epochs=epochs,
                    batchSize=batchSize,
                    onEpochEnd=onEpochEnd,
                )

                trainer.saveModel(modelPath)

                # 更新数据库记录
                with appContext.app_context():
                    rec = db.session.get(ModelRecord, recordId)
                    if rec:
                        rec.status = "completed"
                        rec.trainLoss = result["finalTrainLoss"]
                        rec.valLoss = result["finalValLoss"]
                        db.session.commit()

                # 缓存训练好的模型
                _trainedModel = model
                _modelTrainer = trainer

                _trainingState.update({
                    "isTraining": False,
                    "message": "训练完成",
                })

            except Exception as e:
                with appContext.app_context():
                    rec = db.session.get(ModelRecord, recordId)
                    if rec:
                        rec.status = "failed"
                        db.session.commit()

                _trainingState.update({
                    "isTraining": False,
                    "message": f"训练失败: {str(e)}",
                })

        thread = threading.Thread(target=_trainInBackground, daemon=True)
        thread.start()

        return _successResponse({
            "recordId": recordId,
            "message": "训练任务已启动",
            "dataSize": len(X),
            "trainSize": len(trainX),
            "valSize": len(valX),
        }, 202)

    except Exception as e:
        return _errorResponse(f"启动训练失败: {str(e)}", "TRAIN_ERROR", 500)


@modelBp.route("/status", methods=["GET"])
def getTrainingStatus():
    """获取当前训练状态与进度"""
    return _successResponse(_trainingState)


@modelBp.route("/predict", methods=["POST"])
def predictPath():
    """
    使用已训练的 LSTM 模型进行路径预测。

    请求体：
    {
        "trajectoryId": 1,
        "predictSteps": 10
    }
    """
    global _modelTrainer

    if _modelTrainer is None:
        return _errorResponse("没有可用的训练模型", "NO_MODEL")

    try:
        body = request.get_json(force=True)
        trajectoryId = body.get("trajectoryId")
        predictSteps = body.get("predictSteps", 10)

        if not trajectoryId:
            return _errorResponse("请提供轨迹 ID", "INVALID_PARAM")

        points = (
            TrajectoryPoint.query
            .filter_by(trajectoryId=trajectoryId)
            .order_by(TrajectoryPoint.seqIndex)
            .all()
        )

        if len(points) < 20:
            return _errorResponse(
                "轨迹点数不足（至少需要 20 个点）", "INSUFFICIENT_DATA"
            )

        # 取最后 20 个点构建输入序列
        seqPoints = points[-20:]
        inputSeq = np.array([[
            p.latitude, p.longitude,
            (p.speed or 0.0) / 100.0,
            (p.heading or 0.0) / 360.0,
        ] for p in seqPoints], dtype=np.float32)

        # 逐步预测
        predictions = []
        currentInput = inputSeq.copy()

        for step in range(predictSteps):
            pred = _modelTrainer.predict(
                currentInput.reshape(1, -1, currentInput.shape[1])
            )
            predLat, predLng = pred[0, 0], pred[0, 1]
            predictions.append({
                "step": step,
                "latitude": float(predLat),
                "longitude": float(predLng),
            })
            # 滑窗更新
            newRow = np.array([
                predLat, predLng,
                currentInput[-1, 2],
                currentInput[-1, 3],
            ], dtype=np.float32)
            currentInput = np.vstack([currentInput[1:], newRow])

        return _successResponse({
            "trajectoryId": trajectoryId,
            "predictions": predictions,
        })

    except Exception as e:
        return _errorResponse(f"预测失败: {str(e)}", "PREDICT_ERROR", 500)


@modelBp.route("/generate", methods=["POST"])
def generateFakePathApi():
    """
    使用 LSTM + 差分隐私生成虚假路径。

    请求体：
    {
        "trajectoryId": 1,
        "generateSteps": 50,
        "epsilon": 1.0,
        "sensitivityMeters": 100.0,
        "noiseTarget": "input",
        "numPaths": 5
    }
    """
    global _trainedModel

    if _trainedModel is None:
        return _errorResponse("没有可用的训练模型", "NO_MODEL")

    try:
        body = request.get_json(force=True)
        trajectoryId = body.get("trajectoryId")
        generateSteps = body.get("generateSteps", 50)
        epsilon = body.get("epsilon", 1.0)
        sensitivityMeters = body.get("sensitivityMeters", 100.0)
        noiseTarget = body.get("noiseTarget", "input")
        numPaths = body.get("numPaths", 5)

        if not trajectoryId:
            return _errorResponse("请提供轨迹 ID", "INVALID_PARAM")

        points = (
            TrajectoryPoint.query
            .filter_by(trajectoryId=trajectoryId)
            .order_by(TrajectoryPoint.seqIndex)
            .all()
        )

        if len(points) < 20:
            return _errorResponse(
                "轨迹点数不足（至少需要 20 个点）", "INSUFFICIENT_DATA"
            )

        # 准备种子序列
        seqPoints = points[-20:]
        seedSequence = np.array([[
            p.latitude, p.longitude,
            (p.speed or 0.0) / 100.0,
            (p.heading or 0.0) / 360.0,
        ] for p in seqPoints], dtype=np.float32)

        fakePaths = generateMultipleFakePaths(
            model=_trainedModel,
            seedSequence=seedSequence,
            generateSteps=generateSteps,
            epsilon=epsilon,
            numPaths=numPaths,
            sensitivityMeters=sensitivityMeters,
            noiseTarget=noiseTarget,
        )

        return _successResponse({
            "trajectoryId": trajectoryId,
            "epsilon": epsilon,
            "noiseTarget": noiseTarget,
            "numPaths": numPaths,
            "paths": fakePaths,
        })

    except Exception as e:
        return _errorResponse(
            f"生成虚假路径失败: {str(e)}", "GENERATE_ERROR", 500
        )


@modelBp.route("/records", methods=["GET"])
def listModelRecords():
    """获取模型训练记录列表"""
    try:
        records = (
            ModelRecord.query
            .filter_by(status="completed")
            .order_by(ModelRecord.id.desc())
            .all()
        )
        return _successResponse({
            "items": [r.toDict() for r in records],
        })
    except Exception as e:
        return _errorResponse(f"查询记录失败: {str(e)}", "QUERY_ERROR", 500)
