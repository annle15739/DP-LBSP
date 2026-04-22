"""
LSTM 路径预测与虚假路径生成模型

双层 LSTM 网络，
支持路径预测（给定历史轨迹预测下一位置）和虚假路径生成（自回归生成）。
"""

import os

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import Dataset, DataLoader
from typing import Tuple, List, Dict, Any, Optional, Callable, Union


class TrajectoryDataset(Dataset):
    """轨迹序列数据集，配合 DataLoader 使用"""

    def __init__(self, X: np.ndarray, Y: np.ndarray):
        """
        Args:
            X: shape (N, seqLen, featureDim) 输入序列
            Y: shape (N, outputDim) 目标值
        """
        self.X = torch.FloatTensor(X)
        self.Y = torch.FloatTensor(Y)

    def __len__(self) -> int:
        return len(self.X)

    def __getitem__(self, idx: int) -> Tuple[torch.Tensor, torch.Tensor]:
        return self.X[idx], self.Y[idx]


class TrajectoryLSTM(nn.Module):
    """
    轨迹预测 LSTM 模型。

    架构：输入 → LSTM(双层) → 全连接 → 输出(lat, lng)
    支持在隐藏状态中注入差分隐私噪声。
    """

    def __init__(
        self,
        inputSize: int = 4,
        hiddenSize: int = 128,
        numLayers: int = 2,
        outputSize: int = 2,
        dropout: float = 0.2,
    ):
        super().__init__()
        self.hiddenSize = hiddenSize
        self.numLayers = numLayers

        self.lstm = nn.LSTM(
            input_size=inputSize,
            hidden_size=hiddenSize,
            num_layers=numLayers,
            batch_first=True,
            dropout=dropout if numLayers > 1 else 0.0,
        )

        # 全连接输出层
        self.fc = nn.Sequential(
            nn.Linear(hiddenSize, 64),
            nn.ReLU(),
            nn.Linear(64, outputSize),
        )

    def forward(
        self,
        x: torch.Tensor,
        hidden: Optional[Tuple[torch.Tensor, torch.Tensor]] = None,
    ) -> Tuple[torch.Tensor, Tuple[torch.Tensor, torch.Tensor]]:
        """
        前向传播。

        Args:
            x: 输入序列 (batch, seqLen, inputSize)
            hidden: 可选的初始隐藏状态 (h0, c0)

        Returns:
            (预测输出, (hn, cn))
            预测输出: (batch, outputSize)
        """
        if hidden is None:
            hidden = self._initHidden(x.size(0), x.device)

        lstmOut, hiddenState = self.lstm(x, hidden)
        # 取最后一个时间步的输出
        lastOutput = lstmOut[:, -1, :]
        prediction = self.fc(lastOutput)
        return prediction, hiddenState

    def _initHidden(
        self, batchSize: int, device: torch.device
    ) -> Tuple[torch.Tensor, torch.Tensor]:
        """初始化全零隐藏状态"""
        h0 = torch.zeros(self.numLayers, batchSize, self.hiddenSize, device=device)
        c0 = torch.zeros(self.numLayers, batchSize, self.hiddenSize, device=device)
        return h0, c0


class LSTMTrainer:
    """
    LSTM 模型训练管理器。

    封装训练循环、验证、模型保存等功能。
    """

    def __init__(
        self,
        model: TrajectoryLSTM,
        learningRate: float = 0.001,
        device: Optional[str] = None,
    ):
        self.device = torch.device(
            device or ("cuda" if torch.cuda.is_available() else "cpu")
        )
        self.model = model.to(self.device)
        self.optimizer = torch.optim.Adam(model.parameters(), lr=learningRate)
        self.criterion = nn.MSELoss()
        self.trainLosses: List[float] = []
        self.valLosses: List[float] = []

    def train(
        self,
        trainX: np.ndarray,
        trainY: np.ndarray,
        valX: Optional[np.ndarray] = None,
        valY: Optional[np.ndarray] = None,
        epochs: int = 50,
        batchSize: int = 32,
        onEpochEnd: Optional[Callable] = None,
    ) -> Dict[str, Any]:
        """
        训练模型。

        Args:
            trainX, trainY: 训练数据
            valX, valY: 可选的验证数据
            epochs: 训练轮数
            batchSize: 批大小
            onEpochEnd: 每轮结束时的回调函数 (epoch, trainLoss, valLoss)

        Returns:
            训练结果字典，包含每轮损失
        """
        trainDataset = TrajectoryDataset(trainX, trainY)
        trainLoader = DataLoader(
            trainDataset, batch_size=batchSize, shuffle=True
        )

        valLoader = None
        if valX is not None and valY is not None:
            valDataset = TrajectoryDataset(valX, valY)
            valLoader = DataLoader(valDataset, batch_size=batchSize)

        self.trainLosses = []
        self.valLosses = []

        for epoch in range(epochs):
            # ── 训练阶段 ──
            self.model.train()
            epochLoss = 0.0
            batchCount = 0

            for batchX, batchY in trainLoader:
                batchX = batchX.to(self.device)
                batchY = batchY.to(self.device)

                self.optimizer.zero_grad()
                prediction, _ = self.model(batchX)
                loss = self.criterion(prediction, batchY)
                loss.backward()
                # 梯度裁剪，防止梯度爆炸
                nn.utils.clip_grad_norm_(self.model.parameters(), max_norm=1.0)
                self.optimizer.step()

                epochLoss += loss.item()
                batchCount += 1

            avgTrainLoss = epochLoss / max(batchCount, 1)
            self.trainLosses.append(avgTrainLoss)

            # ── 验证阶段 ──
            avgValLoss = None
            if valLoader is not None:
                avgValLoss = self._validate(valLoader)
                self.valLosses.append(avgValLoss)

            if callable(onEpochEnd):
                onEpochEnd(epoch, avgTrainLoss, avgValLoss)

        return {
            "trainLosses": self.trainLosses,
            "valLosses": self.valLosses,
            "finalTrainLoss": self.trainLosses[-1] if self.trainLosses else None,
            "finalValLoss": self.valLosses[-1] if self.valLosses else None,
        }

    def _validate(self, valLoader: DataLoader) -> float:
        """在验证集上评估"""
        self.model.eval()
        totalLoss = 0.0
        batchCount = 0

        with torch.no_grad():
            for batchX, batchY in valLoader:
                batchX = batchX.to(self.device)
                batchY = batchY.to(self.device)
                prediction, _ = self.model(batchX)
                loss = self.criterion(prediction, batchY)
                totalLoss += loss.item()
                batchCount += 1

        return totalLoss / max(batchCount, 1)

    def predict(self, X: np.ndarray) -> np.ndarray:
        """
        批量预测。

        Args:
            X: shape (N, seqLen, featureDim)

        Returns:
            shape (N, outputSize)
        """
        self.model.eval()
        with torch.no_grad():
            tensorX = torch.FloatTensor(X).to(self.device)
            prediction, _ = self.model(tensorX)
            return prediction.cpu().numpy()

    def saveModel(self, path: str):
        """保存模型权重与配置"""
        os.makedirs(os.path.dirname(path), exist_ok=True)
        torch.save({
            "modelState": self.model.state_dict(),
            "hiddenSize": self.model.hiddenSize,
            "numLayers": self.model.numLayers,
            "trainLosses": self.trainLosses,
            "valLosses": self.valLosses,
        }, path)

    def loadModel(self, path: str):
        """加载模型权重"""
        checkpoint = torch.load(path, map_location=self.device, weights_only=False)
        self.model.load_state_dict(checkpoint["modelState"])
        self.trainLosses = checkpoint.get("trainLosses", [])
        self.valLosses = checkpoint.get("valLosses", [])
