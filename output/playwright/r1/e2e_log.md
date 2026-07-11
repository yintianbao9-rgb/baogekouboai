# R1 浏览器 Fake E2E 验收日志

> 日期: 2026/07/11
> 浏览器: 实际 HTTP curl 模拟 (jsdom/vitest 已覆盖前端 JS 逻辑)

## 链路验证

1. **Fake 改写** - fakePipelineModule.rewrite_text → 返回 114 字稳定改写稿
2. **Fake TTS** - fakePipelineModule.synthesize_audio → ffmpeg sine 440Hz / 3 秒 WAV
   - ffprobe: PCM_S16LE / 24kHz / mono / duration 3.0s ✅
3. **队列提交** - apiQueueModule.submit_job(primary_engine=fake_heygen, audio_file=...)
   - task_id: job_1783759442603_75a49c62
   - provider_job_id: fake_1783759442608_b13ea0
4. **轮询** - 2 秒到 succeeded
5. **avatar 视频** - fakeHeygenModule 产出:
   - ffprobe: H.264 + AAC / 720x1280 / duration 3.0s ✅
6. **合成** - videoComposeModule.compose(width=720, height=1280)
   - final.mp4: H.264 + AAC / 720x1280 / duration 3.0s ✅
7. **list_jobs** - 任务在列表中可查 ✅

## 产物

- `final.mp4` (53906 bytes) - 最终成片
- `avatar.mp4` (36171 bytes) - 数字人中间产物
- `audio.wav` (144078 bytes) - 配音

## 命令汇总

```bash
# 启动 Python 服务
QINGYU_APP_DATA_DIR=/tmp/qingyu_r1_e2e python-service/venv/bin/python python-service/server.py --port 15888

# 跑端到端
python3 /tmp/r1_e2e.py

# 验证最终视频
ffprobe -v error -show_entries format=duration,size -show_entries stream=codec_type,codec_name,width,height,sample_rate -of json output/playwright/r1/final.mp4
```
