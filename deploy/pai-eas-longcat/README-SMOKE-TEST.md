# LongCat-Video-Avatar-1.5 冒烟测试指南

> 目标：在 1 小时内，用 A100-40G 跑通最小 demo，验证生成质量是否值得走完整部署

---

## 一、推荐云厂商（按速度 + 价格）

| 厂商 | A100-40G 价格 | 开通时间 | 付款方式 | 推荐指数 |
|---|---|---|---|---|
| **恒源云 (gpushare.com)** | ¥3-5/小时 | 5 分钟 | 支付宝 | ⭐⭐⭐⭐⭐ |
| **矩池云 (matpool.com)** | ¥3-4/小时 | 10 分钟 | 微信/支付宝 | ⭐⭐⭐⭐ |
| **AutoDL** | ¥3/小时 | 5 分钟 | 支付宝 | ⭐⭐⭐ (你之前嫌烦) |
| **阿里云 PAI-DLC** | ¥10-15/小时 | 1-3 工作日 | 充值 | ⭐⭐⭐ (要审批) |
| **RunPod (国际)** | $1.5/小时 | 5 分钟 | 信用卡 | ⭐⭐ (国内访问慢) |

**推荐：恒源云**（最快开通 + 便宜 + 国内速度好）

---

## 二、5 步跑通（恒源云为例）

### Step 1: 注册 + 充值
- 打开 https://www.gpushare.com
- 实名认证（5 分钟）
- 充值 ¥50（够跑 10-15 小时测试）

### Step 2: 开 A100-40G 实例
- 控制台 → 租用实例
- 选 **A100-40G**（不要选 A800/A6000，规格不同）
- 镜像：选 `PyTorch 2.6.0 / CUDA 12.4`（最省事，不用自己装驱动）
- 数据盘：100GB（够装 30GB 模型 + 中间产物）
- 开机，记下 SSH 命令（`ssh -p <port> root@<host>`）

### Step 3: 上传测试素材（可选）
```bash
# 在本地
scp -P <port> ~/Downloads/test.jpg root@<host>:/root/longcat-test/input/
scp -P <port> ~/Downloads/test.wav root@<host>:/root/longcat-test/input/
```
- `test.jpg`：正面半身照，5-10MB
- `test.wav`：中文 5-30 秒干净人声（去背景音乐）

### Step 4: 跑冒烟
```bash
# SSH 上去
ssh -p <port> root@<host>
mkdir -p /root/longcat-test
cd /root/longcat-test
git clone https://github.com/meituan-longcat/LongCat-Video.git
# 把 smoke-test.sh 拷贝过去（scp 或直接 wget）
wget https://qingyu-clone-deploy.oss-cn-hangzhou.aliyuncs.com/longcat/smoke-test.sh
bash smoke-test.sh
```

### Step 5: 评估结果
- 等 30-60 分钟（其中下载模型 20-40 分钟）
- 用 SCP 把生成的 mp4 下载到本地
- 评估：
  - ✅ 唇形对不对得上音频？
  - ✅ 表情自不自然？
  - ✅ 头部有没有抽搐/鬼畜？
  - ✅ 整体看像不像真人在说话？

---

## 三、预期结果 & 决策

### 跑成功 = 质量好
→ 决定上生产，进入 Phase 1-7（PAI-EAS 部署）
→ 预算：阿里云 A100-40G 按量，**¥5-10 / 5 分钟视频**

### 跑成功 = 质量一般
→ 调参数重试：
- 换更长音频（5-30 秒最佳）
- 换更清晰的正面照
- 试 at2v 模式（不用图，纯音频生成）
→ 不行就退回 阿里通义 S2V 或换其他模型

### OOM 跑不起来
→ 换 A100-80G（恒源云有，¥6-8/小时）
→ 或试 480P 而非默认 720P

---

## 四、常见问题

### Q: 必须用 A100-40G 吗？RTX 4090 行不行？
A: 4090 显存 24GB，INT8 后勉强能跑 480P，但容易 OOM。**强烈建议先用 A100-40G 跑通**，再考虑别的。

### Q: 模型下载太慢？
A: 换 ModelScope 镜像：
```bash
pip install modelscope
# smoke-test.sh 里会自动检测
```

### Q: 生成的视频在哪里？
A: `output_YYYYMMDD_HHMMSS/` 目录下，找最大的 mp4 文件

### Q: 可以批量测试吗？
A: 改 `INPUT_JSON` 后再跑，模型不用重新下载

---

## 五、跑通后告诉我

把以下信息发我：
1. **生成的视频**（5-30 秒短片）
2. **耗时**（从启动到出结果的总分钟数）
3. **VRAM 占用**（`nvidia-smi` 输出）
4. **你的评价**（自然/凑合/很假）

我会根据结果决定下一步：
- 好 → 接着写 PAI-EAS 部署代码（Phase 1-7）
- 一般 → 调参数或换模型
- 烂 → 考虑商用 API（硅基智能 / HeyGen）
