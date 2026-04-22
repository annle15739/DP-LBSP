"""
基于差分隐私和LSTM的车联网路径隐私保护系统 —— Flask 应用工厂
"""

import os

from flask import Flask
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def createApp(configName: str | None = None) -> Flask:
    """Flask 应用工厂函数"""
    app = Flask(__name__)

    # 加载配置
    from app.config import CONFIG_MAP

    configName = configName or os.getenv("FLASK_ENV", "development")
    app.config.from_object(CONFIG_MAP.get(configName, CONFIG_MAP["development"]))

    # 初始化扩展
    db.init_app(app)
    CORS(app, resources={r"/api/*": {"origins": "*"}})

    # 确保模型保存目录存在
    modelSaveDir = app.config.get("MODEL_SAVE_DIR", "./saved_models")
    os.makedirs(modelSaveDir, exist_ok=True)

    # 注册蓝图
    from app.api.trajectories import trajectoriesBp
    from app.api.privacy import privacyBp
    from app.api.model import modelBp
    from app.api.evaluation import evaluationBp

    app.register_blueprint(trajectoriesBp, url_prefix="/api/v1/trajectories")
    app.register_blueprint(privacyBp, url_prefix="/api/v1/privacy")
    app.register_blueprint(modelBp, url_prefix="/api/v1/model")
    app.register_blueprint(evaluationBp, url_prefix="/api/v1/evaluation")

    # 创建数据库表
    with app.app_context():
        from app.models import schemas  # noqa: F401
        db.create_all()

    return app
