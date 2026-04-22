"""
虚假路径生成器

结合 LSTM 预测能力和差分隐私噪声，自回归生成虚假轨迹。
生成的路径在统计特征上与真实路径相似，但无法反推原始轨迹。
"""

import numpy as np
import torch
from typing import List, Dict, Any, Optional

from app.core.lstm_model import TrajectoryLSTM
from app.core.differential_privacy import (
    addLaplaceNoiseToCoordinates,
    addNoiseToHiddenState,
)


def generateFakePath(
    model: TrajectoryLSTM,
    seedSequence: np.ndarray,
    generateSteps: int,
    epsilon: float,
    sensitivityMeters: float = 100.0,
    noiseTarget: str = "input",
    device: Optional[torch.device] = None,
) -> List[Dict[str, Any]]:
    """
    使用 LSTM + 差分隐私生成虚假路径（自回归方式）。

    工作流程：
    1. 输入 seed 序列（真实历史轨迹的前 N 步）
    2. 每一步用 LSTM 预测下一个位置
    3. 根据 noiseTarget 策略在对应位置注入拉普拉斯噪声
    4. 将预测结果（含噪声）作为下一步输入，循环生成

    Args:
        model: 已训练的 LSTM 模型
        seedSequence: 种子序列 shape (seqLen, 4) — lat, lng, speed, heading
        generateSteps: 要生成的步数
        epsilon: 差分隐私预算（每步）
        sensitivityMeters: 位置敏感度（米）
        noiseTarget: 噪声注入目标
            - "input": 对预测的坐标加噪后再输入下一步
            - "hidden": 对 LSTM 隐藏状态加噪
            - "output": 对最终输出加噪（不影响内部状态）
        device: 计算设备

    Returns:
        生成的轨迹点列表 [{lat, lng, speed, heading, step}, ...]
    """
    if device is None:
        device = torch.device("cpu")

    model.eval()
    model.to(device)

    # 准备种子序列
    currentSeq = torch.FloatTensor(seedSequence).unsqueeze(0).to(device)
    generatedPoints = []
    hidden = None

    with torch.no_grad():
        for step in range(generateSteps):
            prediction, hidden = model(currentSeq, hidden)
            predLat = prediction[0, 0].item()
            predLng = prediction[0, 1].item()

            # 根据策略注入噪声
            if noiseTarget == "input":
                # 输入层扰动：对预测坐标加噪
                noisyLat, noisyLng = addLaplaceNoiseToCoordinates(
                    predLat, predLng, epsilon, sensitivityMeters
                )
            elif noiseTarget == "hidden":
                # 隐藏层扰动：对隐藏状态加噪
                h, c = hidden
                hNoisy = addNoiseToHiddenState(
                    h.cpu().numpy(), epsilon, sensitivity=1.0
                )
                hidden = (
                    torch.FloatTensor(hNoisy).to(device),
                    c,
                )
                noisyLat, noisyLng = predLat, predLng
            elif noiseTarget == "output":
                # 输出层扰动：仅对最终输出加噪，不影响内部状态传递
                noisyLat, noisyLng = addLaplaceNoiseToCoordinates(
                    predLat, predLng, epsilon, sensitivityMeters
                )
            else:
                raise ValueError(f"不支持的噪声注入目标: {noiseTarget}")

            # 估计速度和方向（使用简单的线性延续）
            if len(generatedPoints) > 0:
                prevLat = generatedPoints[-1]["latitude"]
                prevLng = generatedPoints[-1]["longitude"]
                # 简化速度估计
                speed = seedSequence[-1, 2]
            else:
                speed = seedSequence[-1, 2]

            heading = seedSequence[-1, 3]

            generatedPoints.append({
                "step": step,
                "latitude": noisyLat,
                "longitude": noisyLng,
                "speed": float(speed * 100),  # 反归一化
                "heading": float(heading * 360),
            })

            # 构建下一步输入（取序列的最后 seqLen-1 步 + 新预测的一步）
            newPoint = torch.FloatTensor([[
                noisyLat if noiseTarget == "input" else predLat,
                noisyLng if noiseTarget == "input" else predLng,
                speed,
                heading,
            ]]).unsqueeze(0).to(device)

            currentSeq = torch.cat([currentSeq[:, 1:, :], newPoint], dim=1)

    return generatedPoints


def generateMultipleFakePaths(
    model: TrajectoryLSTM,
    seedSequence: np.ndarray,
    generateSteps: int,
    epsilon: float,
    numPaths: int = 5,
    sensitivityMeters: float = 100.0,
    noiseTarget: str = "input",
    device: Optional[torch.device] = None,
) -> List[List[Dict[str, Any]]]:
    """
    生成多条虚假路径，用于轨迹混淆和 k-匿名。

    生成的多条路径共享相同的起点，但各自演化方向不同（因噪声随机性）。

    Args:
        model: 已训练的 LSTM 模型
        seedSequence: 种子序列
        generateSteps: 每条路径的步数
        epsilon: 隐私预算
        numPaths: 生成路径数量
        sensitivityMeters: 位置敏感度
        noiseTarget: 噪声注入策略
        device: 计算设备

    Returns:
        路径列表 [path1, path2, ...]，每条路径为轨迹点字典列表
    """
    allPaths = []
    for _ in range(numPaths):
        path = generateFakePath(
            model=model,
            seedSequence=seedSequence,
            generateSteps=generateSteps,
            epsilon=epsilon,
            sensitivityMeters=sensitivityMeters,
            noiseTarget=noiseTarget,
            device=device,
        )
        allPaths.append(path)

    return allPaths
