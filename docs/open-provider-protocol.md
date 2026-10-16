# 宝哥智能体开放模型协议 v1

本协议给本地模型或局域网 GPU 服务提供一个稳定适配层。客户端不直接依赖 HeyGen、HeyGem、CosyVoice 或任何模型仓库。

## 约定

- API 地址由用户直接填写，例如 `http://127.0.0.1:18180` 或 `http://192.168.1.20:8080`。
- 可选认证：`Authorization: Bearer <token>`。
- 所有成功响应使用 JSON；媒体可以直接返回二进制，或返回可下载的 URL。
- 只允许用户有授权的声音和人物素材。

## 健康检查

`GET /health` 返回任意 `2xx` 即表示可连接。

## 开放文案服务

文案连接使用 OpenAI 兼容的非流式 Chat Completions API。配置页中的 API 地址填写**完整端点**，包括端口和路径，例如：

`http://192.168.1.20:8000/v1/chat/completions`

请求：

```json
{
  "model": "your-model-id",
  "messages": [
    {"role": "system", "content": "可选系统提示词"},
    {"role": "user", "content": "需要改写的文案"}
  ],
  "temperature": 0.7,
  "max_tokens": 1200,
  "stream": false
}
```

响应兼容标准格式：

```json
{"choices":[{"message":{"content":"改写后的文案"}}]}
```

也接受 `text`、`output_text`、`data.text`、`data.output_text` 字段。

## 声音 API

### 克隆

`POST /v1/voices`，`multipart/form-data`：`reference_audio`、`name`、`language`。

响应：`{"voice_id":"local_voice_001"}`。

### 合成

`POST /v1/tts`，JSON：

```json
{"text":"要朗读的文字","voice_id":"local_voice_001","speed":1.0,"emotion":"","format":"mp3"}
```

响应可直接为 `audio/mpeg`，或 JSON `{"audio_url":"http://.../audio.mp3"}` / `{"audio_base64":"..."}`。

## 数字人 API

### 提交

`POST /v1/avatar/jobs`，`multipart/form-data`：`audio_file`、`avatar_id`、`aspect_ratio`、`title`。

响应：`{"job_id":"job_001"}`。

### 查询

`GET /v1/avatar/jobs/{job_id}`。

处理中：`{"status":"queued"}` 或 `{"status":"running"}`。

成功：`{"status":"succeeded","video_url":"http://.../result.mp4"}`。

失败：`{"status":"failed","error":"原因"}`。

服务端只要把任何本地模型的参数转换为上述五个接口即可接入；模型升级不需要改桌面端。
