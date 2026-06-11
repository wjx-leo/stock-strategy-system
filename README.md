# 股票策略系统 (Stock Strategy System)

一个全栈股票策略分析系统，包含后端 API 服务和前端可视化界面。

## 项目结构

```
├── backend/          # 后端服务 (FastAPI)
│   ├── app/         # 应用代码
│   │   ├── api/     # API 路由
│   │   ├── core/    # 核心配置
│   │   ├── data/    # 数据获取模块
│   │   ├── models/  # 数据模型
│   │   ├── services/# 业务逻辑
│   │   └── strategies/# 策略引擎
│   └── tests/       # 测试代码
└── frontend/        # 前端应用 (Next.js)
    └── src/
        ├── app/     # 页面路由
        ├── components/# 组件
        ├── services/# API 服务
        └── stores/  # 状态管理
```

## 功能特性

- 实时行情数据获取
- 多种技术指标计算
- 策略回测引擎
- 股票筛选功能
- 交易信号生成
- 可视化图表展示

## 快速开始

### 后端

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload
```

### 前端

```bash
cd frontend
npm install
npm run dev
```

## 技术栈

- **后端**: Python, FastAPI, SQLAlchemy
- **前端**: TypeScript, Next.js, React, Tailwind CSS
- **数据库**: SQLite (开发), PostgreSQL (生产)
