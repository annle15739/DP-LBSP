"""
应用配置管理
"""

import os


class BaseConfig:
    """基础配置"""
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-change-in-production")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MODEL_SAVE_DIR = os.getenv("MODEL_SAVE_DIR", "./saved_models")

    # LSTM 默认超参数
    LSTM_INPUT_SIZE = 4       # lat, lng, speed, heading
    LSTM_HIDDEN_SIZE = 128
    LSTM_NUM_LAYERS = 2
    LSTM_DROPOUT = 0.2
    LSTM_SEQ_LENGTH = 20
    LSTM_OUTPUT_SIZE = 2      # lat, lng

    # 差分隐私默认参数
    DP_DEFAULT_EPSILON = 1.0
    DP_DEFAULT_SENSITIVITY = 0.001  # 坐标敏感度（经纬度变化量）


class DevelopmentConfig(BaseConfig):
    """开发环境配置"""
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL", "sqlite:///dp_lstm_dev.db"
    )


class ProductionConfig(BaseConfig):
    """生产环境配置"""
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL", "sqlite:///dp_lstm.db"
    )


class TestingConfig(BaseConfig):
    """测试环境配置"""
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}
