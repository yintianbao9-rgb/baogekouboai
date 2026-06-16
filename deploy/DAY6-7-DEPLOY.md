# Day 6-7 部署 Runbook

## 上线前 5 件必做

### 1. 域名 + ICP 备案
- 阿里云/腾讯云买域名（建议 .com 或 .cn，¥50-100/年）
- 提交 ICP 备案（**个人 7-10 个工作日下证**）
- ⚠️ 备案没下来前，用 `localhost` 内网调试

### 2. 申请 API Key
- **阿里云 DashScope**: https://dashscope.console.aliyun.com → 创建 API Key → 充值 ¥100 起
- **火山引擎 AK/SK**: https://console.volcengine.com → 访问控制 → 创建 AccessKey
- **虎皮椒**: https://www.xunhupay.com → 注册 → 创建应用 → 拿 APPID/APPKEY

### 3. 把 key 配到 Settings 页面
打开 qingyu-clone → 设置 → 填 4 个 key：
- 阿里云 DashScope API Key
- 火山引擎 AK/SK
- 虎皮椒 APPID/APPKEY/notify_url

### 4. 启动项目测试
```bash
cd /Users/a111/qingyu-clone
npm run python:install   # 装 Python 依赖
npm run dev             # 启动 Electron + Vite
```

### 5. 灰度发布
- 先发 5-10 个熟人内测
- 监控任务失败率（`~/Library/Application Support/qingyu-clone/jobs.db` 查 status=failed 比例）
- 7 天后视情况扩大

---

## 关键文件清单

| 文件 | 状态 | 作用 |
|---|---|---|
| `python-service/modules/volcengineDhModule.py` | 新建 | 火山数字人 backup |
| `python-service/modules/apiQueueModule.py` | 新建 | 异步任务队列 + 失败重试 + 自动退款 |
| `python-service/modules/paymentModule.py` | 新建 | 虎皮椒支付 |
| `python-service/modules/notifyModule.py` | 新建 | 支付回调 |
| `python-service/modules/humanModule.py` | 修改 | 加 volcengine_dh dispatch |
| `python-service/modules/pointsModule.py` | 修改 | 加 volcengine_dh 积分项 |
| `python-service/server.py` | 修改 | 加 /queue/*, /payment/* 路由 |
| `src/views/DigitalHuman.vue` | 修改 | 默认 aliyun720, 加进度条 |
| `src/views/Account.vue` | 修改 | 真实支付流程 |
| `src/views/Settings.vue` | 修改 | 加火山/虎皮椒配置卡 |

---

## 关键 API 文档

### 阿里通义万相 S2V
- 申请: https://dashscope.console.aliyun.com
- 文档: https://help.aliyun.com/zh/dashscope/developer-reference/api-details-9
- 模型: `wan2.2-s2v`
- 价格: ~0.15 元/秒视频
- 限制: 单条 ≤ 2 分钟音频

### 火山引擎数字人
- 控制台: https://console.volcengine.com/product/avatar
- 文档: 登录后可见
- ⚠️ 数字人 API 需单独申请开通

### 虎皮椒支付
- 注册: https://www.xunhupay.com
- 文档: https://www.xunhupay.com/help
- 结算: T+1
- 费率: 支付宝 1.5% / 微信 1.8%

---

## 排错清单

### 阿里 S2V 报"未授权"
→ 在阿里云控制台开通"通义万相"产品，**不是 DashScope 通用权限**

### 火山 AK/SK 错
→ 控制台"访问控制" → 用户 → 添加 `Avatar` 权限

### 虎皮椒回调收不到
→ notify_url 必须是**公网可访问**的 HTTPS，本地测试用 ngrok.cc 之类的

### 任务卡在 queued 不动
→ 看 `~/Library/Logs/qingyu-clone/python-service.log` 找错

### 数字人失败但积分不退
→ 看 `~/Library/Application Support/qingyu-clone/jobs.db` 查 `refunded` 字段
→ 手动 SQL: `UPDATE jobs SET cost_points=0 WHERE id='xxx'`

---

## 接下来 3 件事（按优先级）

1. **今天**：申请 3 个 key，填到 Settings，跑通 aliyun720 一条
2. **明天**：连虎皮椒，做一次完整支付闭环
3. **后天**：ICP 备案 + 灰度发布

**Day 1 收入预期**：5 单 × ¥6/条 × 30% 利润率 ≈ ¥9
**Day 30 收入预期**（按你 1 个视频 3 分钟出）：20 单/天 × 30 = ¥600/天毛利
