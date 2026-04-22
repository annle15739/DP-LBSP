"""
数据库模型定义（SQLAlchemy ORM）
"""

from datetime import datetime, timezone

from app import db


class Trajectory(db.Model):
    """轨迹表"""
    __tablename__ = "trajectories"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    vehicleId = db.Column(db.String(64), nullable=False, index=True)
    createdAt = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )
    isProtected = db.Column(db.Boolean, default=False)
    epsilon = db.Column(db.Float, nullable=True)
    # 原始轨迹的 ID（若本条为保护后的版本）
    originalTrajectoryId = db.Column(db.Integer, nullable=True)
    metadata_ = db.Column("metadata", db.Text, nullable=True)

    points = db.relationship(
        "TrajectoryPoint", backref="trajectory",
        cascade="all, delete-orphan", lazy="dynamic"
    )

    def toDict(self) -> dict:
        return {
            "id": self.id,
            "vehicleId": self.vehicleId,
            "createdAt": self.createdAt.isoformat() if self.createdAt else None,
            "isProtected": self.isProtected,
            "epsilon": self.epsilon,
            "originalTrajectoryId": self.originalTrajectoryId,
            "pointCount": self.points.count(),
        }


class TrajectoryPoint(db.Model):
    """轨迹点表"""
    __tablename__ = "trajectory_points"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    trajectoryId = db.Column(
        db.Integer, db.ForeignKey("trajectories.id"), nullable=False,
        index=True
    )
    seqIndex = db.Column(db.Integer, nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    speed = db.Column(db.Float, nullable=True)
    heading = db.Column(db.Float, nullable=True)
    timestamp = db.Column(db.Float, nullable=False)

    def toDict(self) -> dict:
        return {
            "id": self.id,
            "seqIndex": self.seqIndex,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "speed": self.speed,
            "heading": self.heading,
            "timestamp": self.timestamp,
        }


class EvaluationResult(db.Model):
    """评估结果表"""
    __tablename__ = "evaluation_results"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    createdAt = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )
    epsilon = db.Column(db.Float, nullable=False)
    locationEntropy = db.Column(db.Float, nullable=True)
    trajectoryDtw = db.Column(db.Float, nullable=True)
    kAnonymity = db.Column(db.Integer, nullable=True)
    computationTimeMs = db.Column(db.Float, nullable=True)
    extra = db.Column(db.Text, nullable=True)

    def toDict(self) -> dict:
        return {
            "id": self.id,
            "createdAt": self.createdAt.isoformat() if self.createdAt else None,
            "epsilon": self.epsilon,
            "locationEntropy": self.locationEntropy,
            "trajectoryDtw": self.trajectoryDtw,
            "kAnonymity": self.kAnonymity,
            "computationTimeMs": self.computationTimeMs,
        }


class ModelRecord(db.Model):
    """模型训练记录表"""
    __tablename__ = "model_records"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    createdAt = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )
    modelName = db.Column(db.String(128), nullable=False)
    epochs = db.Column(db.Integer, nullable=True)
    learningRate = db.Column(db.Float, nullable=True)
    hiddenSize = db.Column(db.Integer, nullable=True)
    numLayers = db.Column(db.Integer, nullable=True)
    trainLoss = db.Column(db.Float, nullable=True)
    valLoss = db.Column(db.Float, nullable=True)
    modelPath = db.Column(db.String(256), nullable=True)
    status = db.Column(db.String(32), default="pending")

    def toDict(self) -> dict:
        return {
            "id": self.id,
            "createdAt": self.createdAt.isoformat() if self.createdAt else None,
            "modelName": self.modelName,
            "epochs": self.epochs,
            "learningRate": self.learningRate,
            "hiddenSize": self.hiddenSize,
            "numLayers": self.numLayers,
            "trainLoss": self.trainLoss,
            "valLoss": self.valLoss,
            "modelPath": self.modelPath,
            "status": self.status,
        }
