<template>
  <div class="digital-human">
    <a-page-header title="数字人" sub-title="云端 GPU 口播生成 · 支持照片/视频驱动" />

    <a-row :gutter="16" align="stretch">
      <a-col :span="8">
        <a-card title="1. 选择形象" size="small" style="height: 100%">
          <!-- 如果用户上传了自定义照片/视频，高亮显示 -->
          <div v-if="customImage" class="custom-upload-preview active-upload">
            <div class="upload-label">
              <a-tag color="success" size="small">📷 当前使用（你的照片）</a-tag>
              <a-button size="small" type="link" danger @click="customImage = ''; if (!selectedImage && exampleImages.length) selectedImage = exampleImages[0]">移除</a-button>
            </div>
            <img :src="'file://' + customImage" class="uploaded-thumb" />
            <p class="upload-name">{{ customImage.split('/').pop() }}</p>
          </div>
          <div v-else-if="customVideo" class="custom-upload-preview active-upload">
            <div class="upload-label">
              <a-tag color="success" size="small">🎬 当前使用（你的视频）</a-tag>
              <a-button size="small" type="link" danger @click="customVideo = ''; if (!selectedImage && exampleImages.length) selectedImage = exampleImages[0]">移除</a-button>
            </div>
            <video :src="'file://' + customVideo" class="uploaded-thumb" controls />
            <p class="upload-name">{{ customVideo.split('/').pop() }}</p>
          </div>
          <div v-else>
            <p class="hint-text">👇 点下面任意形象可换，或上传你自己的：</p>
            <div class="image-grid">
              <div v-for="img in exampleImages" :key="img"
                class="image-item" :class="{ active: selectedImage === img }"
                @click="selectedImage = img">
                <img :src="'file://' + img" class="face-preview" />
              </div>
            </div>
          </div>
          <a-divider>或上传自定义素材</a-divider>
          <a-space direction="vertical" style="width:100%">
            <a-button block @click="uploadImage">📷 上传照片</a-button>
            <a-button block @click="uploadVideo">🎬 上传视频</a-button>
          </a-space>
          <input ref="imageInputRef" class="native-file" type="file" accept="image/png,image/jpeg" @change="onBrowserImage" />
          <input ref="videoInputRef" class="native-file" type="file" accept="video/mp4,video/quicktime,video/webm" @change="onBrowserVideo" />
          <p v-if="isBrowserPreview" class="preview-note">浏览器预览只能选择文件名；真正生成请在 Electron 应用里操作。</p>
        </a-card>
      </a-col>

      <a-col :span="8">
        <a-card title="2. 选择音频" size="small" style="height: 100%">
          <!-- 自动承接上一步的 TTS 音频（顶部小提示）-->
          <a-alert
            v-if="ttsFromPrevious && ttsAudio"
            type="success"
            show-icon
            style="margin-bottom:12px"
            message="已自动加载上一步生成的音频"
            :description="`${ttsDuration}秒${ttsPreviewText ? ' · ' + ttsPreviewText : ''}`"
            closable
            @close="ttsFromPrevious = false" />

          <a-tabs v-model:activeKey="audioSource" size="small">
            <a-tab-pane key="tts" tab="合成语音">
              <!-- 音频已就绪时突出显示 -->
              <div v-if="ttsAudio" class="tts-ready-box">
                <div class="tts-ready-header">
                  <a-tag color="success" size="large">✅ 音频已就绪</a-tag>
                  <span class="tts-duration">{{ ttsDuration }}秒</span>
                  <a-button v-if="!ttsFromPrevious" size="small" type="link" danger @click="ttsAudio = ''; ttsDuration = 0; ttsFromPrevious = false">清除</a-button>
                </div>
                <audio :src="'file://' + ttsAudio" controls style="width:100%;margin-top:8px" />
                <p v-if="ttsPreviewText" class="tts-preview">"{{ ttsPreviewText.slice(0, 60) }}{{ ttsPreviewText.length > 60 ? '...' : '' }}"</p>
              </div>
              <!-- 没音频时显示生成界面 -->
              <div v-else>
                <a-form layout="vertical" size="small">
                  <a-form-item label="选择声音" style="margin-bottom:8px">
                    <a-select v-model:value="voiceId">
                      <a-select-option v-for="v in (voices.length ? voices : [{id:'moss_audio_c3f3f096-58af-11f1-9fc0-0e79d69db2c1',name:'宝哥（克隆音色）'},{id:'male-qn-qingse',name:'青涩青年音'},{id:'male-qn-jingying',name:'精英青年音'},{id:'female-shaonv',name:'少女音'},{id:'female-yujie',name:'御姐音'}])" :key="v.id" :value="v.id">{{ v.name }}</a-select-option>
                    </a-select>
                  </a-form-item>
                  <a-form-item label="口播文本" style="margin-bottom:8px">
                    <a-textarea v-model:value="ttsText" :rows="3" placeholder="输入要说的内容..." />
                  </a-form-item>
                  <a-form-item label="语速" style="margin-bottom:8px">
                    <a-space>
                      <a-slider v-model:value="ttsSpeed" :min="0.8" :max="2.0" :step="0.1" style="width:180px" />
                      <span style="width:40px">{{ ttsSpeed }}x</span>
                    </a-space>
                  </a-form-item>
                </a-form>
                <a-button type="primary" block size="large" :loading="ttsRunning" @click="runTTS" style="margin-top:12px">
                  🎙️ 合成并试听
                </a-button>
                <p class="hint-text" style="margin-top:8px">💡 也可以去"声音设置"页生成声音，会自动带过来</p>
              </div>
            </a-tab-pane>
            <a-tab-pane key="file" tab="上传音频">
              <a-button block @click="uploadAudio">选择音频文件</a-button>
              <input ref="audioInputRef" class="native-file" type="file" accept="audio/wav,audio/mpeg,audio/mp4,audio/x-m4a" @change="onBrowserAudio" />
              <div v-if="uploadedAudio" class="selected-file">{{ uploadedAudio.split('/').pop() }}</div>
            </a-tab-pane>
          </a-tabs>
        </a-card>
      </a-col>

      <a-col :span="8">
        <a-card title="3. 生成数字人" size="small" style="height: 100%">
          <div class="summary">
            <p>形象：{{ (selectedImage || customImage || customVideo || '未选择').split('/').pop() }}</p>
            <p>音频：{{ (ttsAudio || uploadedAudio || '未选择').split('/').pop() }}</p>
          </div>
          <a-divider style="margin:8px 0">选择引擎</a-divider>
          <a-radio-group v-model:value="engine" style="width:100%">
            <a-radio value="aliyun720" style="display:block;margin-bottom:8px">
              <b>阿里云万相</b> · 720P · ~90秒 · 0.9元/秒 · <a-tag color="success" size="small">推荐</a-tag>
            </a-radio>
            <a-radio value="aliyun480" style="display:block;margin-bottom:8px">
              <b>阿里云万相</b> · 480P · ~60秒 · 0.5元/秒
            </a-radio>
            <a-radio value="volcengine_dh" style="display:block;margin-bottom:8px">
              <b>火山引擎数字人</b> · 720P · 备份通道
            </a-radio>
          </a-radio-group>
          <a-alert
            v-if="needsApiKey"
            :message="`${engineLabel}需要 API Key，去 设置 → 阿里云/火山 配置`"
            type="warning" show-icon style="margin-top:8px" />
          <a-button type="primary" block size="large"
            :loading="generating"
            :disabled="!activeAudio || !activeMedia"
            @click="generateDigitalHuman"
            style="margin-top:12px">
            🎬 生成数字人视频
          </a-button>
          <div v-if="generating" style="margin-top:12px">
            <a-progress :percent="progress" :status="progress >= 100 ? 'success' : 'active'" />
            <p style="color:var(--text-secondary);margin-top:8px;font-size:12px">
              {{ progressMsg || generatingText }}
            </p>
            <p v-if="taskId" style="color:var(--text-tertiary);font-size:11px">
              任务ID: {{ taskId }}
            </p>
          </div>
          <div v-if="outputVideo" class="result-box" style="margin-top:12px">
            <a-tag color="success">生成完成</a-tag>
            <p class="result-file">{{ outputVideo.split('/').pop() }}</p>
            <p class="result-path">{{ outputVideo }}</p>
            <a-space style="margin-top:8px" wrap>
              <a-button @click="openVideo">📁 打开</a-button>
              <a-button @click="revealInFinder">🔍 在 Finder 中显示</a-button>
              <a-button @click="copyVideoPath">📋 复制路径</a-button>
              <a-button type="primary" @click="playVideo">▶️ 播放</a-button>
            </a-space>
          </div>
        </a-card>
      </a-col>
    </a-row>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { message } from 'ant-design-vue'

const exampleImages = ref([])
const selectedImage = ref('')
const customImage = ref('')
const customVideo = ref('')
const imageInputRef = ref(null)
const videoInputRef = ref(null)
const audioInputRef = ref(null)
const isBrowserPreview = computed(() => import.meta.env.DEV && !window.api)

const audioSource = ref('tts')  // 默认在合成语音 tab
const ttsText = ref('宝哥智能体，让数字人生产视频更简单。')  // 预填示例
const ttsSpeed = ref(1.3)
const ttsRunning = ref(false)
const ttsAudio = ref('')
const ttsDuration = ref(0)
const uploadedAudio = ref('')
const ttsFromPrevious = ref(false)  // 标记是否从上一步带过来的
const ttsPreviewText = ref('')  // 上一段文本预览
const ttsVoiceId = ref('')  // 从上一步带过来的声音 ID
const ttsSpeedCached = ref(null)  // 从上一步带过来的语速
const showAudioHint = ref(false)
const voices = ref([])  // 声音列表
const voiceId = ref('male-qn-qingse')  // 默认公共音色（不用宝哥克隆音）
const ttsEmotion = ref('')

const engine = ref('aliyun720')
const generating = ref(false)
const outputVideo = ref('')
const taskId = ref('')
const progress = ref(0)
const progressMsg = ref('')

const activeAudio = computed(() => ttsAudio.value || uploadedAudio.value)
const activeMedia = computed(() => customVideo.value || customImage.value || selectedImage.value)
const generatingText = computed(() => {
  if (engine.value === 'volcengine_dh') return '火山引擎正在生成，请稍候...'
  if (engine.value === 'cloud_gpu') return '云端 GPU 正在生成，请稍候...'
  return '阿里云万相正在生成，请稍候...'
})

const engineLabel = computed(() => ({
  aliyun720: '阿里云万相 720P',
  aliyun480: '阿里云万相 480P',
  volcengine_dh: '火山引擎数字人',
  cloud_gpu: '云端 GPU',
}[engine.value] || '该引擎'))

const needsApiKey = ref(false)

onMounted(async () => {
  if (!window.api) return

  // 动态查找 SadTalker 示例图片目录
  const home = await window.api.path.getDocumentsPath()
  const possibleDirs = [
    await window.api.path.join(home, '..', 'SadTalker', 'examples', 'source_image'),
    await window.api.path.join(home, 'SadTalker', 'examples', 'source_image'),
    '/Applications/SadTalker/examples/source_image',
  ]
  for (const dir of possibleDirs) {
    try {
      const files = await window.api.file.readDir(dir)
      const imgs = files.filter(f => f.name.endsWith('.png'))
      if (imgs.length > 0) {
        exampleImages.value = imgs.map(f => dir + '/' + f.name)
        selectedImage.value = exampleImages.value[0]
        break
      }
    } catch {}
  }

  // 加载声音列表
  try {
    const r = await window.api.python.call('voiceCloneModule', 'getVoices', {})
    if (r && r.success && r.data) {
      voices.value = r.data
      if (voices.value.length && !voices.value.find(v => v.id === voiceId.value)) {
        voiceId.value = voices.value[0].id
      }
    }
  } catch {}

  // 尝试从上一步的"声音克隆"页带过来音频
  try {
    const cached = localStorage.getItem('qingyu_last_tts')
    if (cached) {
      const data = JSON.parse(cached)
      // 检查文件是否还存在（1 小时内有效）
      if (Date.now() - data.created_at < 3600 * 1000) {
        ttsAudio.value = data.path
        ttsDuration.value = data.duration || 0
        ttsPreviewText.value = data.text || ''
        ttsVoiceId.value = data.voice_id || ''
        ttsSpeedCached.value = data.speed || null
        ttsFromPrevious.value = true
        // 强制切到 合成语音 tab，让用户看到音频
        audioSource.value = 'tts'
        message.success(`✅ 已自动加载上一步生成的声音（${data.duration || '?'}秒）`)
      } else {
        localStorage.removeItem('qingyu_last_tts')
      }
    }
  } catch {}
})

async function uploadImage() {
  if (!window.api) {
    imageInputRef.value?.click()
    return
  }
  const file = await window.api.file.selectFile({
    filters: [{ name: 'Images', extensions: ['png','jpg','jpeg'] }]
  })
  if (file) {
    customImage.value = file
    customVideo.value = ''
    selectedImage.value = ''  // 上传后取消示例图选中，避免视觉冲突
  }
}

async function uploadVideo() {
  if (!window.api) {
    videoInputRef.value?.click()
    return
  }
  const file = await window.api.file.selectFile({
    filters: [{ name: 'Video', extensions: ['mp4','mov','webm'] }]
  })
  if (file) {
    customVideo.value = file
    customImage.value = ''
    selectedImage.value = ''  // 上传后取消示例图选中
  }
}

async function uploadAudio() {
  if (!window.api) {
    audioInputRef.value?.click()
    return
  }
  const file = await window.api.file.selectFile({
    filters: [{ name: 'Audio', extensions: ['wav','mp3','m4a'] }]
  })
  if (file) uploadedAudio.value = file
}

function onBrowserImage(event) {
  const file = event.target.files?.[0]
  if (!file) return
  customImage.value = file.name
  customVideo.value = ''
  selectedImage.value = ''
  message.success(`已选择照片：${file.name}`)
}

function onBrowserVideo(event) {
  const file = event.target.files?.[0]
  if (!file) return
  customVideo.value = file.name
  customImage.value = ''
  selectedImage.value = ''
  message.success(`已选择视频：${file.name}`)
}

function onBrowserAudio(event) {
  const file = event.target.files?.[0]
  if (!file) return
  uploadedAudio.value = file.name
  message.success(`已选择音频：${file.name}`)
}

async function runTTS() {
  if (!ttsText.value) { message.warn('请输入文本'); return }
  if (!window.api) {
    message.info('浏览器预览不能调用本地 TTS，请在 Electron 应用里生成')
    return
  }
  ttsRunning.value = true
  try {
    const outDir = await window.api.file.getTempDir()
    const outPath = await window.api.path.join(outDir, `dh_tts_${Date.now()}.mp3`)
    const res = await window.api.python.call('voiceCloneModule', 'soundClone', {
      text: ttsText.value, voice_id: 'moss_audio_c3f3f096-58af-11f1-9fc0-0e79d69db2c1',
      output_path: outPath, speed: ttsSpeed.value, model: 'speech-02-turbo'
    })
    if (res.success) {
      ttsAudio.value = res.data.output_path
      ttsDuration.value = Math.round(res.data.duration || 0)
      message.success(`配音完成 ${ttsDuration.value}秒`)
    } else { message.error('配音失败: ' + res.error) }
  } catch (e) { message.error(e.message) }
  ttsRunning.value = false
}

async function generateDigitalHuman() {
  const audio = ttsAudio.value || uploadedAudio.value
  const image = activeMedia.value
  if (!audio || !image) { message.warn('请选择形象和音频'); return }
  if (!window.api) {
    message.info('浏览器预览不能提交生成，请在 Electron 应用里操作')
    return
  }

  // 检查引擎对应积分
  const costMap = { aliyun720: 60, aliyun480: 30, volcengine_dh: 50, cloud_gpu: 0 }
  let cost = costMap[engine.value] || 0
  // 开发者模式：跳过积分检查
  const devMode = await window.api.config.get('dev_mode')
  if (devMode === '1') {
    cost = 0
  }
  if (cost > 0) {
    const balance = await window.api.points.getBalance()
    if (balance.success && balance.balance < cost) {
      message.warning(`积分不足：需要 ${cost}，当前 ${balance.balance}。请先充值`)
      window.location.hash = '#/account'
      return
    }
  }

  generating.value = true
  taskId.value = ''
  progress.value = 0
  progressMsg.value = '提交任务...'

  try {
    const outDir = await window.api.file.getTempDir()
    // 提交到任务队列（积分扣减/退还由队列模块处理）
    const submit = await window.api.python.call('apiQueueModule', 'submit_job', {
      feature: 'digital_human_' + (engine.value || 'aliyun720'),
      params: {
        audio_file: audio,
        image_or_video: image,
        output_dir: outDir,
      },
      primary_engine: engine.value,
      cost_points: cost,
    })

    if (!submit.success) {
      message.error('提交失败: ' + (submit.error || '未知'))
      generating.value = false
      return
    }

    taskId.value = submit.data.task_id
    progressMsg.value = `任务已提交 (${submit.data.engine})，排队中...`
    message.success(`任务已提交：${submit.data.task_id}`)

    // 开始轮询
    startPolling(submit.data.task_id)
  } catch (e) {
    message.error(e.message)
    generating.value = false
  }
}

let pollTimer = null
function startPolling(task_id) {
  if (pollTimer) clearInterval(pollTimer)
  pollTimer = setInterval(async () => {
    try {
      const r = await window.api.python.call('apiQueueModule', 'get_job', { task_id })
      if (!r.success) return
      const job = r.data
      progress.value = job.progress || 0
      progressMsg.value = job.progress_msg || job.status
      if (job.status === 'succeeded') {
        clearInterval(pollTimer)
        pollTimer = null
        generating.value = false
        outputVideo.value = job.result?.output_file || ''
        message.success(`生成完成 (${job.engine})！${job.engines_tried.length > 1 ? '已自动切换引擎' : ''}`)
      } else if (job.status === 'failed') {
        clearInterval(pollTimer)
        pollTimer = null
        generating.value = false
        message.error('生成失败: ' + (job.error || '未知') + (job.refunded ? '（积分已退还）' : ''))
      }
    } catch {}
  }, 3000)
}

function openVideo() { if (outputVideo.value) window.api.file.openPath(outputVideo.value) }
function playVideo() { if (outputVideo.value) window.api.file.openExternal('file://' + outputVideo.value) }
async function revealInFinder() {
  if (!outputVideo.value) return
  // macOS 用 'open -R' 在 Finder 中显示
  if (window.api?.shell?.showItemInFolder) {
    await window.api.shell.showItemInFolder(outputVideo.value)
  } else {
    // 兜底用 open -R
    await window.api.file.openPath(outputVideo.value)
  }
}
async function copyVideoPath() {
  if (!outputVideo.value) return
  try {
    await navigator.clipboard.writeText(outputVideo.value)
    message.success('路径已复制')
  } catch {
    // 兜底
    const ta = document.createElement('textarea')
    ta.value = outputVideo.value
    document.body.appendChild(ta)
    ta.select()
    document.execCommand('copy')
    document.body.removeChild(ta)
    message.success('路径已复制')
  }
}
</script>

<style scoped>
.digital-human { max-width: 1200px; margin: 0 auto; }
.native-file { display: none; }
.image-grid { display: flex; flex-wrap: wrap; gap: 8px; max-height: 300px; overflow-y: auto; }
.image-item { width: 90px; height: 90px; border-radius: 8px; overflow: hidden; cursor: pointer; border: 2px solid transparent; }
.image-item:hover, .image-item.active { border-color: var(--primary); }
.face-preview { width: 100%; height: 100%; object-fit: cover; }
.selected-file { margin-top: 8px; padding: 8px; background: rgba(42,42,42,0.5); border-radius: 6px; font-size: 12px; }

.custom-upload-preview {
  margin-bottom: 12px;
  padding: 10px;
  border: 2px solid rgba(147,51,234,0.6);
  border-radius: 8px;
  background: rgba(147,51,234,0.06);
  text-align: center;
}
.active-upload { border-color: #22c55e; background: rgba(34,197,94,0.08); }
.upload-label { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.uploaded-thumb { max-width: 100%; max-height: 220px; border-radius: 6px; object-fit: cover; }
.upload-name { font-size: 11px; color: var(--text-secondary); margin-top: 6px; word-break: break-all; }
.hint-text { font-size: 12px; color: var(--text-secondary); margin-bottom: 8px; }

.tts-ready-box {
  padding: 12px;
  background: linear-gradient(135deg, rgba(34,197,94,0.12), rgba(34,197,94,0.04));
  border: 1.5px solid rgba(34,197,94,0.5);
  border-radius: 8px;
}
.tts-ready-header { display: flex; align-items: center; gap: 10px; }
.tts-duration { font-weight: 700; color: #22c55e; font-size: 14px; }
.tts-preview { font-size: 12px; color: var(--text-secondary); margin: 8px 0 0; font-style: italic; }
.summary { padding: 12px; background: rgba(42,42,42,0.5); border-radius: 8px; }
.summary p { margin-bottom: 4px; font-size: 13px; }
.note { color: var(--warning); font-size: 11px !important; margin-top: 8px !important; }
.it-note { color: var(--info); font-size: 11px !important; }
.cloud-note { color: var(--success); }
.preview-note { margin: 8px 0 0; color: var(--text-secondary); font-size: 11px; }
.result-box { text-align: center; padding: 16px; background: rgba(38,222,129,0.05); border-radius: 8px; border: 1px solid rgba(38,222,129,0.2); }
.result-file { font-size: 13px; color: var(--text); margin-top: 8px; }
.result-path { font-size: 11px; color: var(--text-tertiary); margin: 4px 0 0; word-break: break-all; opacity: 0.6; }
</style>
