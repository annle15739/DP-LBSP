import torch
import time

from backend.app.core.lstm_model import TrajectoryLSTM


def test_speed():
    device = torch.device("cpu")
    model = TrajectoryLSTM(inputSize=4, hiddenSize=64, numLayers=1).to(device)

    # 模拟训练
    x = torch.randn(32, 20, 4)  # batch=32, seqLen=20
    y = torch.randn(32, 2)

    start = time.time()
    for _ in range(100):  # 100 步
        pred, _ = model(x)
        loss = ((pred - y) ** 2).mean()
        loss.backward()
    print(f"100 步耗时: {time.time() - start:.2f}s")
    print(f"预估 1 epoch (1000 samples): {(time.time() - start) * 10 / 60:.1f} 分钟")


test_speed()