# 基于差分隐私和LSTM的车联网路径隐私保护系统

## 系统简介

本系统实现了一个基于差分隐私（Differential Privacy）和LSTM深度学习的车联网路径隐私保护方案。通过模拟车辆轨迹数据，施加拉普拉斯机制的差分隐私保护，利用LSTM模型生成虚假路径，并提供位置熵、轨迹DTW相似度、k-匿名度等指标评估保护效果。

## 技术栈

- **前端**：Vue 3 + TypeScript + ElementPlus + ECharts + Leaflet.js
- **后端**：Python Flask + SQLAlchemy + SQLite
- **深度学习**：PyTorch（LSTM）
- **差分隐私**：自实现拉普拉斯机制

## 项目结构

```
DP_LSTM/
├── backend/            # Flask 后端
│   ├── app/
│   │   ├── api/        # API 路由（轨迹/隐私/模型/评估）
│   │   ├── core/       # 核心算法（模拟器/DP引擎/LSTM/评估器）
│   │   ├── models/     # ORM 数据模型
│   │   └── utils/      # 工具函数
│   ├── run.py          # 启动入口
│   └── requirements.txt
│
├── frontend/           # Vue3 前端
│   ├── src/
│   │   ├── pages/      # 页面组件
│   │   ├── services/   # API 调用封装
│   │   ├── router/     # 路由配置
│   │   └── App.vue     # 主布局
│   └── package.json
│
└── README.md
```

## 快速开始

### 1. 后端启动

```bash
cd backend

# 创建虚拟环境
python -m venv venv
venv\Scripts\activate  # Windows

# 安装依赖
pip install -r requirements.txt

# 启动服务
python run.py
```

后端默认运行在 `http://localhost:5000`

### 2. 前端启动

```bash
cd frontend

# 安装依赖
npm install

# 启动开发服务器
npm run dev
```

前端默认运行在 `http://localhost:5173`

## 功能模块

| 模块 | 说明 |
|------|------|
| 总控台 | 系统概览、工作流程指引 |
| 数据模拟 | 配置参数生成模拟车辆轨迹，地图展示 |
| 隐私保护 | 设置 ε 值施加差分隐私保护，噪声影响对比 |
| 模型训练 | 训练 LSTM 模型，生成虚假路径 |
| 效果评估 | 运行隐私与效用评估（位置熵、DTW、k-匿名度） |

## 使用流程

1. 在「数据模拟」页面生成模拟车辆轨迹
2. 在「隐私保护」页面选择轨迹并施加差分隐私保护
3. 在「模型训练」页面训练 LSTM 模型
4. 在「效果评估」页面运行评估并查看保护效果
