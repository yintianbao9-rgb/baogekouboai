# R1 真实浏览器 Fake E2E 验收日志

日期：2026-07-11

前端：`VITE_FAKE_E2E=1` / `http://127.0.0.1:5173/#/`

后端：隔离目录 `/tmp/qingyu_r1_browser` / `http://127.0.0.1:15888`

浏览器：Playwright Chromium（headed）

## 验收结果

1. 页面明确显示“Fake E2E 测试模式”，Fake Profile 自动可用，不读取真实 HeyGen Key。
2. 手工模式完成：原文 -> Fake 改写 -> 3 秒 WAV -> Fake 数字人 -> 最终 MP4。
3. 自动模式完成：点击“自动”后一路运行到 `exported`，不是只滚动页面。
4. 页面显示本地 `task_id`、`provider_job_id`、数字人预览和最终成片预览。
5. 双击数字人提交按钮时，任务数仅增加 1，未产生重复任务。
6. 在数字人排队后立即刷新，页面继续轮询同一个任务，最终恢复为 `avatar_ready`；任务数仅增加 1。
7. `/task` 页面能查到同一个任务及 Provider ID。
8. DigitalHuman 页面在浏览器模式下可保存测试 Key 和 Avatar/Voice Profile；未调用“测试连接”，未访问真实 HeyGen。
9. 全新浏览器会话 console errors = 0；全部静态和业务请求均为 200/206，无 4xx/5xx。

## 干净自动链产物

- local task_id：`job_1783760598407_39cf0de3`
- provider_job_id：`fake_1783760598435_c1a11c`
- audio：`/tmp/qingyu-clone/fake_audio/fake_tts_1783760598190_23d367.wav`
- avatar：`/tmp/qingyu-clone/fake_1783760598435_c1a11c.mp4`
- final：`/tmp/qingyu-clone/studio_final_1783760600426.mp4`
- 便于本机查看的副本：`output/playwright/r1/audio.wav`、`avatar.mp4`、`final.mp4`

最终视频 `ffprobe`：

```text
duration=3.000000
size=36120
video=h264 720x1280
audio=aac 24000Hz mono
```

## 刷新恢复链

- 刷新前后任务：`job_1783760692444_8e173ab3`
- Provider：`fake_1783760692448_5ead94`
- 刷新后状态：`avatar_ready`
- 隔离任务库计数：`4 -> 5`，只增加 1 条

## 截图

- `01-home.png`：Fake 模式首页和合成禁用状态
- `05-task-center.png`：任务中心找到同一任务
- `06-digital-human-key-saved.png`：浏览器保存测试 Key
- `08-avatar-preview-frame.png`：数字人视频真实画面
- `09-final-preview-section.png`：最终成片和交付信息
- `10-clean-auto-complete.png`：干净会话自动链完成
- `11-refresh-resume.png`：排队刷新恢复

## 数据隔离

- 正式 `jobs.db`：测试前 30，测试后 30
- 浏览器验收任务全部写入 `/tmp/qingyu_r1_browser/jobs.db`
- 未调用真实 HeyGen、真实 LLM、真实 TTS，未扣积分
