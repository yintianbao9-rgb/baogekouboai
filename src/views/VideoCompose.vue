<template>
  <div class="video-compose">
    <a-page-header title="视频合成" sub-title="选模板→AI文案→MiniMax配音→字幕→合成" />

    <a-steps :current="step" size="small" style="margin-bottom:24px">
      <a-step title="文案" description="AI写稿" />
      <a-step title="配音" description="MiniMax TTS" />
      <a-step title="字幕" description="自动提取" />
      <a-step title="合成" description="生成视频" />
    </a-steps>

    <!-- Step 0: AI文案 -->
    <a-card v-if="step === 0" title="📝 AI 生成文案">
      <a-row :gutter="16">
        <a-col :span="8">
          <label>视频主题</label>
          <a-textarea v-model:value="topic" :rows="3" placeholder="输入主题，如：夏季养生小妙招" />
          <label style="margin-top:12px">风格</label>
          <a-select v-model:value="style" style="width:100%">
            <a-select-option value="知识科普">知识科普</a-select-option>
            <a-select-option value="营销带货">营销带货</a-select-option>
            <a-select-option value="新闻资讯">新闻资讯</a-select-option>
            <a-select-option value="情感故事">情感故事</a-select-option>
          </a-select>
          <a-button type="primary" block :loading="aiWriting" @click="generateScript" style="margin-top:12px">
            🤖 AI 生成文案
          </a-button>
        </a-col>
        <a-col :span="8">
          <label>标题（可编辑）</label>
          <a-input v-model:value="titleH1" placeholder="主标题" size="large" />
          <a-input v-model:value="titleH2" placeholder="副标题" style="margin-top:8px" />
        </a-col>
        <a-col :span="8">
          <label>口播文案（可编辑）</label>
          <a-textarea v-model:value="scriptText" :rows="10" placeholder="AI 生成的文案..." />
        </a-col>
      </a-row>
      <div style="margin-top:16px;text-align:right">
        <a-button type="primary" :disabled="!scriptText" @click="step = 1" size="large">
          下一步：配音 →
        </a-button>
      </div>
    </a-card>

    <!-- Step 1: MiniMax 配音 -->
    <a-card v-if="step === 1" title="🎙️ MiniMax 语音合成">
      <a-row :gutter="16">
        <a-col :span="6">
          <label>音色</label>
          <a-select v-model:value="voiceId" style="width:100%">
            <a-select-option v-for="v in voices" :key="v.id" :value="v.id">{{ v.name }}</a-select-option>
          </a-select>
          <a-input v-model:value="voiceId" placeholder="或直接输入 Voice ID" size="small" style="margin-top:8px" />
        </a-col>
        <a-col :span="4">
          <label>语速</label>
          <a-slider v-model:value="ttsSpeed" :min="0.5" :max="2.0" :step="0.1" />
          <span class="param-val">{{ ttsSpeed }}x</span>
        </a-col>
        <a-col :span="4">
          <label>情感</label>
          <a-select v-model:value="ttsEmotion" size="small">
            <a-select-option value="">无</a-select-option>
            <a-select-option value="happy">高兴</a-select-option>
            <a-select-option value="sad">伤心</a-select-option>
            <a-select-option value="angry">生气</a-select-option>
            <a-select-option value="neutral">平静</a-select-option>
          </a-select>
        </a-col>
        <a-col :span="10">
          <label>文案预览</label>
          <div class="text-preview">{{ scriptText?.slice(0, 100) }}{{ scriptText?.length > 100 ? '...' : '' }}</div>
          <a-button type="primary" block :loading="ttsRunning" @click="runTTS" size="large" style="margin-top:12px">
            🎙️ 生成配音
          </a-button>
          <div v-if="ttsAudio" style="margin-top:8px">
            <a-tag color="success">配音完成 {{ ttsDuration }}秒</a-tag>
            <audio :src="'file://' + ttsAudio" controls style="width:100%;margin-top:4px"></audio>
          </div>
        </a-col>
      </a-row>
      <div style="margin-top:16px;text-align:right">
        <a-button @click="step = 0">上一步</a-button>
        <a-button type="primary" :disabled="!ttsAudio" @click="step = 2" style="margin-left:8px">
          下一步：字幕 →
        </a-button>
      </div>
    </a-card>

    <!-- Step 2: 字幕 -->
    <a-card v-if="step === 2" title="📝 字幕编辑">
      <a-row :gutter="16">
        <a-col :span="12">
          <a-button block @click="autoGenerateSubtitles" :loading="asrRunning">
            🔍 自动提取字幕（按句子拆分）
          </a-button>
          <a-table :dataSource="subtitles" :columns="subColumns" size="small" rowKey="index" style="margin-top:12px">
            <template #bodyCell="{ column, record }">
              <template v-if="column.key === 'start'">
                <a-input v-model:value="record.start" size="small" style="width:70px" />
              </template>
              <template v-if="column.key === 'end'">
                <a-input v-model:value="record.end" size="small" style="width:70px" />
              </template>
              <template v-if="column.key === 'text'">
                <a-input v-model:value="record.text" size="small" />
              </template>
              <template v-if="column.key === 'action'">
                <a-button type="link" danger size="small" @click="subtitles = subtitles.filter(s => s.index !== record.index)">✕</a-button>
              </template>
            </template>
          </a-table>
        </a-col>
        <a-col :span="12">
          <label>背景音乐</label>
          <a-select v-model:value="bgmFile" style="width:100%" placeholder="选 BGM（可选）">
            <a-select-option v-for="b in bgmList" :key="b.path" :value="b.path">{{ b.name }}</a-select-option>
          </a-select>
          <label style="margin-top:16px">数字人视频（可选）</label>
          <a-select v-model:value="avatarVideo" style="width:100%" placeholder="选数字人形象（可选）">
            <a-select-option v-for="d in digitalHumans" :key="d.id" :value="d.video_path">{{ d.name }}</a-select-option>
          </a-select>
          <a-checkbox v-model:checked="noAvatar" style="margin-top:8px">纯字幕模式（无数字人）</a-checkbox>
        </a-col>
      </a-row>
      <div style="margin-top:16px;text-align:right">
        <a-button @click="step = 1">上一步</a-button>
        <a-button type="primary" @click="step = 3" style="margin-left:8px">
          下一步：合成 →
        </a-button>
      </div>
    </a-card>

    <!-- Step 3: 合成 -->
    <a-card v-if="step === 3" title="🎬 合成视频">
      <a-row :gutter="16">
        <a-col :span="8">
          <div class="summary-card">
            <div class="summary-title">合成参数</div>
            <p>标题：{{ titleH1 || '无' }}</p>
            <p>副标题：{{ titleH2 || '无' }}</p>
            <p>配音：{{ ttsDuration }}秒</p>
            <p>字幕：{{ subtitles.length }}条</p>
            <p>BGM：{{ bgmFile?.split('/').pop() || '无' }}</p>
            <p>音色：{{ voiceId?.slice(0, 25) }}...</p>
            <p>语速：{{ ttsSpeed }}x</p>
          </div>
          <a-button type="primary" block size="large" :loading="composing" @click="composeVideo" style="margin-top:16px">
            🎬 开始合成视频
          </a-button>
        </a-col>
        <a-col :span="16">
          <div v-if="composing" style="text-align:center;padding:40px">
            <a-progress :percent="Math.round(composeProgress)" />
            <p style="margin-top:12px;color:var(--text-secondary)">正在渲染视频...</p>
          </div>
          <div v-else-if="finalVideo" class="result-box">
            <a-tag color="success" style="margin-bottom:8px">✅ 视频合成完成</a-tag>
            <p class="result-file">{{ finalVideo.split('/').pop() }}</p>
            <a-space style="margin-top:8px">
              <a-button @click="openVideo">📁 打开文件夹</a-button>
              <a-button type="primary" @click="playVideo">▶️ 播放</a-button>
            </a-space>
          </div>
          <div v-else class="waiting-box">
            <video-camera-outlined :style="{fontSize:48,color:'#444'}" />
            <p>点击「开始合成」按钮</p>
          </div>
        </a-col>
      </a-row>
      <div style="margin-top:16px;text-align:right">
        <a-button @click="step = 2">上一步</a-button>
      </div>
    </a-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { message } from 'ant-design-vue'
import { VideoCameraOutlined } from '@ant-design/icons-vue'

// 步骤
const step = ref(0)

// AI 文案
const topic = ref('')
const style = ref('知识科普')
const scriptText = ref('')
const titleH1 = ref('')
const titleH2 = ref('')
const aiWriting = ref(false)

// MiniMax TTS
const voices = ref([])
const voiceId = ref('moss_audio_c3f3f096-58af-11f1-9fc0-0e79d69db2c1')
const ttsSpeed = ref(1.3)
const ttsEmotion = ref('')
const ttsRunning = ref(false)
const ttsAudio = ref('')
const ttsDuration = ref(0)

// 字幕
const subtitles = ref([])
const subtitleSource = ref('')
const asrRunning = ref(false)
const bgmFile = ref(null)
const bgmList = ref([])
const digitalHumans = ref([])
const avatarVideo = ref(null)
const noAvatar = ref(true)

// 合成
const composing = ref(false)
const composeProgress = ref(0)
const finalVideo = ref('')
const subColumns = [
  { title: '#', dataIndex: 'index', width: 40 },
  { title: '开始', key: 'start', width: 80 },
  { title: '结束', key: 'end', width: 80 },
  { title: '文本', key: 'text' },
  { title: '', key: 'action', width: 40 }
]

onMounted(async () => {
  try {
    const resp = await window.api.python.call('voiceCloneModule', 'listVoices', {})
    if (resp.success) voices.value = resp.data
  } catch {}
  try {
    const cfg = await window.api.config.getAll()
    if (cfg.minimax_voice) voiceId.value = cfg.minimax_voice
  } catch {}
  try { digitalHumans.value = await window.api.db.list('digital_human') } catch {}
  try {
    const bgm = await window.api.videoComposition.getBgmResources()
    if (bgm) {
      for (const [cat, files] of Object.entries(bgm)) {
        for (const f of files) bgmList.value.push({ name: `[${cat}] ${f.name}`, path: f.path })
      }
    }
  } catch {}
})

// AI 文案
async function generateScript() {
  if (!topic.value) { message.warn('请输入主题'); return }
  aiWriting.value = true
  try {
    const prompt = `你是短视频文案专家。主题："${topic.value}"，风格：${style.value}。
请生成 JSON：{"h1":"主标题(8字内)","h2":"副标题(6字内)","script":"口播文案(200字，口语化有感染力)"}
只输出 JSON，不要其他内容。`
    const result = await window.api.llm.sendMessage(prompt)
    try {
      const match = result.match(/\{[\s\S]*\}/)
      if (match) {
        const parsed = JSON.parse(match[0])
        titleH1.value = parsed.h1 || ''
        titleH2.value = parsed.h2 || ''
        scriptText.value = parsed.script || result
      } else {
        scriptText.value = result
      }
    } catch { scriptText.value = result }
    message.success('文案生成完成')
  } catch (e) {
    message.error('AI 生成失败，请检查 LLM 配置: ' + e.message)
  }
  aiWriting.value = false
}

// MiniMax TTS
async function runTTS() {
  if (!scriptText.value) { message.warn('请先生成文案'); return }
  ttsRunning.value = true
  try {
    const outDir = await window.api.file.getTempDir()
    const outPath = await window.api.path.join(outDir, `compose_tts_${Date.now()}.mp3`)
    const res = await window.api.python.call('voiceCloneModule', 'soundClone', {
      text: scriptText.value,
      voice_id: voiceId.value,
      output_path: outPath,
      speed: ttsSpeed.value,
      model: 'speech-02-turbo',
      emotion: ttsEmotion.value || ''
    })
    if (res.success) {
      ttsAudio.value = res.data.output_path
      ttsDuration.value = Math.round(res.data.duration || 0)
      message.success(`配音完成 ${ttsDuration.value}秒`)
    } else {
      message.error('配音失败: ' + (res.error || '未知'))
    }
  } catch (e) { message.error(e.message) }
  ttsRunning.value = false
}

// 字幕
async function autoGenerateSubtitles() {
  const speechFile = getComposeAudioFile()
  if (!speechFile) {
    message.warning('请先准备配音或数字人视频，再按真实音频提取字幕')
    return false
  }
  asrRunning.value = true
  try {
    const data = await window.api.python.call('videoParserModule', 'transcribe_subtitles_file', { file_path: speechFile, context: scriptText.value.slice(0, 500) })
    const timed = subtitlesFromAsrSegments(data?.segments || data?.data?.segments || [])
    if (!timed.length) throw new Error('未获得带时间戳的字幕')
    subtitles.value = timed
    subtitleSource.value = speechFile
    message.success(`已按真实配音生成 ${timed.length} 条字幕`)
    return true
  } catch (error) {
    message.error(`字幕提取失败：${error.message || '本地 ASR 未返回时间轴'}`)
    return false
  } finally {
    asrRunning.value = false
  }
}

function getComposeAudioFile() {
  if (!noAvatar.value && avatarVideo.value) return avatarVideo.value
  return ttsAudio.value
}

function subtitlesFromAsrSegments(segments) {
  const words = (segments || []).flatMap(segment => segment.words || []).filter(word => word?.word && Number.isFinite(Number(word.start)) && Number.isFinite(Number(word.end)))
  if (!words.length) return (segments || []).map((segment, index) => ({
    index, start: Number(segment.start || 0), end: Number(segment.end || 0), text: String(segment.text || '').trim()
  })).filter(item => item.text && item.end > item.start)
  const result = []
  let chunk = []
  const flush = () => {
    if (!chunk.length) return
    const text = chunk.map(item => String(item.word).trim()).join('').trim()
    if (text) result.push({ index: result.length, start: Number(Number(chunk[0].start).toFixed(2)), end: Number(Number(chunk[chunk.length - 1].end).toFixed(2)), text })
    chunk = []
  }
  for (const word of words) {
    chunk.push(word)
    const text = chunk.map(item => String(item.word).trim()).join('')
    if (/[，。！？,.!?；;]$/.test(String(word.word)) || text.length >= 15 || Number(word.end) - Number(chunk[0].start) >= 3.8) flush()
  }
  flush()
  return result.filter(item => item.end > item.start)
}

// 合成视频
async function composeVideo() {
  const speechFile = getComposeAudioFile()
  if (!speechFile) { message.warn('请先生成配音或选择带原声的数字人视频'); return }
  if ((!subtitles.value.length || subtitleSource.value !== speechFile) && !(await autoGenerateSubtitles())) return
  composing.value = true
  composeProgress.value = 10

  try {
    // 生成字幕图层
    composeProgress.value = 20
    const outDir = await window.api.file.getTempDir()
    const overlayPath = await window.api.path.join(outDir, `overlay_${Date.now()}.png`)

    // 用 Python PIL 生成字幕图层
    composeProgress.value = 40

    // 获取音频时长
    let duration = ttsDuration.value
    if (!duration) {
      try {
        const info = await window.api.file.getInfo(ttsAudio.value)
        duration = 10 // fallback
      } catch { duration = 10 }
    }

    const outPath = await window.api.path.join(outDir, `final_${Date.now()}.mp4`)

    // FFmpeg 合成（画布 + 音频）
    composeProgress.value = 60

    const unsubscribe = window.api.videoComposition.onProgress((data) => {
      composeProgress.value = 60 + Math.min((data.progress || 0) * 0.4, 39)
    })

    // 先用纯黑画布 + 音频合成基础视频
    let videoFile = avatarVideo.value
    if (noAvatar.value || !videoFile) {
      // 生成空白画布视频
      videoFile = ''
    }

    const result = await window.api.videoComposition.compose({
      template: null,
      subtitles: toPlainSubtitles(subtitles.value),
      audioFile: String(speechFile),
      videoFile: videoFile || null,
      bgmFile: bgmFile.value,
      // 标题用于发布元数据，不默认烧录到人物画面。
      titleH1: '',
      titleH2: '',
      burnTitle: false,
      outputFile: String(outPath || '')
    })

    unsubscribe()
    composeProgress.value = 100
    finalVideo.value = outPath
    message.success('视频合成完成！')

    // 保存任务记录
    await window.api.db.create('task', {
      id: `task_${Date.now()}`,
      title: topic.value || '视频合成',
      mode: 'compose',
      status: 'completed',
      pipeline_data: JSON.stringify({ outputFile: outPath })
    })
  } catch (e) {
    message.error('合成失败: ' + e.message)
  } finally {
    composing.value = false
  }
}

function toPlainSubtitles(items) {
  return (items || []).map((item, index) => ({
    index: Number.isFinite(Number(item?.index)) ? Number(item.index) : index,
    start: Number(item?.start || 0),
    end: Number(item?.end || 0),
    text: String(item?.text || '')
  }))
}

function openVideo() {
  if (finalVideo.value) window.api.file.openPath(finalVideo.value)
}

function playVideo() {
  if (finalVideo.value) window.api.file.openExternal('file://' + finalVideo.value)
}
</script>

<style scoped>
.video-compose { max-width: 1200px; margin: 0 auto; }
.text-preview { padding: 10px; background: rgba(42,42,42,0.5); border-radius: 6px; font-size: 12px; max-height: 120px; overflow-y: auto; white-space: pre-wrap; }
.param-val { font-size: 12px; color: var(--primary); margin-left: 4px; }
.summary-card { padding: 12px; background: rgba(42,42,42,0.5); border-radius: 8px; }
.summary-card p { font-size: 13px; margin-bottom: 4px; }
.summary-title { font-weight: 700; font-size: 15px; margin-bottom: 8px; color: var(--primary); }
.result-box { text-align: center; padding: 30px; background: rgba(38,222,129,0.05); border-radius: 8px; border: 1px solid rgba(38,222,129,0.2); }
.result-file { font-size: 14px; color: var(--text); margin-top: 8px; }
.waiting-box { text-align: center; padding: 60px 0; color: var(--text-secondary); }
label { font-size: 13px; color: var(--text-secondary); display: block; margin-bottom: 4px; margin-top: 8px; }
</style>
