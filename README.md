# TokenHub - LLM Token Proxy Platform

## 项目架构

```
token-hub/
├── backend/
│   ├── main.py              # FastAPI 主应用
│   ├── database.py          # 数据库配置
│   ├── models.py            # 数据模型
│   ├── schemas.py           # Pydantic schemas
│   ├── auth.py              # 认证模块
│   ├── routes/
│   │   ├── users.py         # 用户相关路由
│   │   ├── tokens.py        # Token/充值相关路由
│   │   ├── paypal.py        # PayPal 集成
│   │   ├── qwen_proxy.py    # Qwen API 代理
│   │   └── admin.py         # Admin 管理路由
│   ├── services/
│   │   ├── paypal_service.py
│   │   └── qwen_service.py
│   └── config.py            # 配置文件
├── public/
│   └── index.html           # 前端应用（已翻译为英文）
├── database/
│   └── tokenhub.db          # SQLite 数据库
├── requirements.txt
├── run.sh                   # Linux/Mac 启动脚本
└── run.bat                  # Windows 启动脚本
```

## 核心功能

### 1. 用户系统
- 用户注册（邮箱+密码）
- 用户登录（JWT 认证）
- 密码加密存储
- 100,000 免费 Token 注册赠送

### 2. Token 充值系统
- PayPal 支付集成
- 按比例兑换 Token ($1 = 1,000,000 Tokens)
- 充值记录追踪
- 余额管理（免费余额 + 付费余额）

### 3. 提现系统
- Token 转 USD 提现
- PayPal 收款
- 管理员审核流程
- 5% 手续费

### 4. Qwen API 代理
- 用户配置自己的 Qwen API Key
- Token 消耗计费
- 统一的 API 调用接口
- 用量统计

### 5. Admin 后台
- 用户管理（查看、禁用、删除）
- 免费额度调整
- 模型价格配置
- 充值/提现审核
- 平台统计数据

## API 端点

### 认证
- POST /api/auth/register - 用户注册
- POST /api/auth/login - 用户登录
- GET /api/auth/me - 获取当前用户

### 用户
- GET /api/users/profile - 获取用户信息
- PUT /api/users/profile - 更新用户信息

### Token
- GET /api/tokens/balance - 获取余额
- POST /api/tokens/recharge - 创建充值订单
- GET /api/tokens/history - 用量历史
- POST /api/tokens/withdraw - 申请提现
- GET /api/tokens/withdrawals - 提现记录

### API Keys
- GET /api/keys - 获取用户的 API Keys
- POST /api/keys - 创建 API Key
- DELETE /api/keys/{id} - 删除 API Key

### Qwen 代理
- POST /api/proxy/chat - Qwen API 代理调用

### Admin
- GET /api/admin/users - 用户列表
- PUT /api/admin/users/{id} - 更新用户
- GET /api/admin/pending-recharges - 待处理充值
- POST /api/admin/approve-recharge/{id} - 审批充值
- GET /api/admin/pending-withdrawals - 待处理提现
- POST /api/admin/approve-withdrawal/{id} - 审批提现
- GET /api/admin/pricing - 获取价格配置
- PUT /api/admin/pricing - 更新价格配置
- GET /api/admin/stats - 平台统计

### PayPal
- POST /api/paypal/create-order - 创建支付订单
- POST /api/paypal/capture-order - 确认支付
- GET /api/paypal/success - 支付成功回调
- GET /api/paypal/cancel - 支付取消回调

## 环境变量

```
# 数据库
DATABASE_URL=sqlite:///./database/tokenhub.db

# JWT 密钥
SECRET_KEY=your-secret-key-here
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30

# PayPal
PAYPAL_CLIENT_ID=your-paypal-client-id
PAYPAL_CLIENT_SECRET=your-paypal-client-secret
PAYPAL_MODE=sandbox  # 或 live

# Qwen API
QWEN_API_KEY=your-qwen-api-key

# 管理员
ADMIN_EMAIL=admin@tokenhub.dev
```
