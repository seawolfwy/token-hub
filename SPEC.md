# TokenHub - 大模型Token代理平台

## 1. 项目概述

**项目名称**: TokenHub  
**项目类型**: SaaS平台（Token代理 + 额度管理 + 支付系统）  
**核心功能**: 代理国内大模型API，客户可调用API、管理额度、充值提现  
**目标用户**: 开发者、企业、需要调用大模型API的客户

## 2. 功能模块

### 2.1 用户系统
- [x] 用户注册（邮箱/手机）
- [x] 用户登录（邮箱+密码）
- [x] 密码重置
- [x] 用户资料管理
- [x] API密钥管理（生成/查看/删除）

### 2.2 额度管理
- [x] 免费额度设置（管理员配置）
- [x] 用户免费额度领取
- [x] 充值额度管理
- [x] 额度消耗记录
- [x] 额度阈值提醒

### 2.3 收费系统
- [x] Token计费模式
- [x] 价格配置（按模型定价）
- [x] 消费明细记录
- [x] 月度/年度账单

### 2.4 PayPal集成
- [x] PayPal SDK集成
- [x] 充值功能（美元→额度）
- [x] 提现申请（额度→美元）
- [x] 交易记录查询

### 2.5 API网关
- [x] 统一API入口
- [x] 请求签名验证
- [x] 额度扣减
- [x] 请求日志
- [x] 限流控制

### 2.6 管理后台
- [x] 用户管理
- [x] 额度配置
- [x] 价格管理
- [x] 充值/提现审核
- [x] 消费统计

## 3. 设计风格

### 视觉风格
- **主题**: 深色科技风（Dark Mode First）
- **主色调**: 深蓝/靛蓝 (#1e293b, #3b82f6)
- **强调色**: 青色/绿色 (#06b6d4, #10b981)
- **背景**: 深灰渐变 (#0f172a → #1e293b)
- **文字**: 白色/灰色 (#f8fafc, #94a3b8)

### 设计特点
- 简洁的卡片布局
- 微妙的玻璃态效果（Glassmorphism）
- 流畅的过渡动画
- 清晰的数据可视化
- 专业的数据表格

### 图标
- Lucide Icons（统一风格）
- 不使用Emoji作为图标

## 4. 技术栈

### 前端
- React 18 + TypeScript
- Vite
- Tailwind CSS
- shadcn/ui
- React Router
- Zustand（状态管理）

### 后端
- Python Flask
- SQLite（开发）/ PostgreSQL（生产）
- JWT认证
- PayPal API

## 5. 页面结构

### 客户端
1. 首页/落地页
2. 注册/登录
3. 控制台仪表盘
4. API密钥管理
5. 充值页面
6. 消费记录
7. 提现申请

### 管理后台
1. 用户列表
2. 额度配置
3. 价格管理
4. 充值审核
5. 提现审核
6. 消费统计

## 6. 数据库模型

### User
- id, email, password_hash, name
- created_at, updated_at
- is_admin

### ApiKey
- id, user_id, key, name
- created_at, last_used_at

### Balance
- id, user_id, free_balance, paid_balance
- updated_at

### Transaction
- id, user_id, type (charge/consume/recharge/withdraw)
- amount, token_count
- created_at

### Recharge
- id, user_id, amount, currency
- paypal_order_id, status
- created_at

### Withdrawal
- id, user_id, amount
- paypal_email, status
- created_at

### Pricing
- id, model_name, price_per_1k_tokens
- updated_at

## 7. API端点

### 认证
- POST /api/auth/register
- POST /api/auth/login
- POST /api/auth/reset-password

### 用户
- GET /api/user/profile
- PUT /api/user/profile
- GET /api/user/balance

### API密钥
- GET /api/keys
- POST /api/keys
- DELETE /api/keys/:id

### 代理API
- POST /api/v1/chat/completions
- POST /api/v1/embeddings

### 充值
- POST /api/recharge/create
- POST /api/recharge/callback

### 提现
- POST /api/withdraw/request
- GET /api/withdraw/history

### 管理
- GET /api/admin/users
- PUT /api/admin/balance/:userId
- PUT /api/admin/pricing
