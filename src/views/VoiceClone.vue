<template>
  <div class="voice-clone">
    <a-page-header title="语音克隆" sub-title="MiniMax AI 语音合成" />

    <a-row :gutter="16">
      <a-col :span="6">
        <a-card title="1. 选择音色" size="small">
          <a-tabs v-model:activeKey="voiceTab" size="small">
            <a-tab-pane key="preset" tab="预设">
              <div class="voice-list">
                <div v-for="v in presetVoices" :key="v.id"
                  class="voice-item" :class="{ active: voiceId === v.id }"
                  @click="voiceId = v.id">
                  <div class="voice-name">{{ v.name }}</div>
                  <a-button size="small" type="link" @click.stop="previewVoice(v)">试听</a-button>
                </div>
              </div>
            </a-tab-pane>
            <a-tab-pane key="cloned" tab="克隆">
              <div class="voice-list">
                <div v-for="v in clonedVoices" :key="v.id"
                  class="voice-item" :class="{ active: voiceId === v.id }"
                  @click="voiceId = v.id">
                  <div class="voice-name">{{ v.name }}</div>
                </div>
                <a-empty v-if="clonedVoices.length === 0" description="暂无克隆音色" />
              </div>
              <a-divider>上传音频克隆</a-divider>
              <a-button block size="small" @click="uploadForClone">选择音频文件</a-button>
              <a-input v-model:value="cloneName" placeholder="音色名称" size="small" style="margin-top:8px" />
              <a-button block size="small" type="primary" :loading="cloning" @click="doClone" style="margin-top:8px">
                开始克隆
              </a-button>
            </a-tab-pane>
          </a-tabs>
          <a-divider>自定义音色 ID</a-divider>
          <a-input v-model:value="voiceId" placeholder="输入 MiniMax voice_id" size="small" />
        </a-card>
      </a-col>

      <a-col :span="9">
        <a-card title="2. 输入文案" size="small">
          <a-textarea v-model:value="ttsText" :rows="6" placeholder="输入要合成的文本..." />
          <div class="tts-params">
            <a-row :gutter="12">
              <a-col :span="8">
                <span class="param-label">语速 {{ speed }}x</span>
                <a-slider v-model:value="speed" :min="0.5" :max="2.0" :step="0.1" />
              </a-col>
              <a-col :span="8">
                <span class="param-label">音量 {{ vol }}</span>
                <a-slider v-model:value="vol" :min="0.1" :max="3.0" :step="0.1" />
              </a-col>
              <a-col :span="8">
                <span class="param-label">情感</span>
                <a-select v-model:value="emotion" size="small" style="width:100%">
                  <a-select-option value="">无</a-select-option>
                  <a-select-option value="happy">😊 高兴</a-select-option>
                  <a-select-option value="sad">😢 伤心</a-select-option>
                  <a-select-option value="angry">😡 生气</a-select-option>
                  <a-select-option value="fearful">😨 害怕</a-select-option>
                  <a-select-option value="neutral">😐 平静</a-select-option>
                  <a-select-option value="surprised">😲 惊讶</a-select-option>
                </a-select>
              </a-col>
            </a-row>
          </div>
          <a-button type="primary" block :loading="generating" @click="generateVoice" size="large" style="margin-top:16px">
            🎙️ 开始合成
          </a-button>

          <a-divider>AI 生成文案</a-divider>
          <a-input v-model:value="topic" placeholder="输入主题，AI 帮你写文案" />
          <a-button block :loading="aiWriting" @click="aiWrite" style="margin-top:8px">
            🤖 AI 写文案
          </a-button>
        </a-card>
      </a-col>

      <a-col :span="9">
        <a-card title="3. 合成结果" size="small">
          <div v-if="!resultAudio" class="empty-result">
            <sound-outlined :style="{fontSize:64,color:'#444'}" />
            <p>输入文案，点「开始合成」</p>
          </div>
          <div v-else class="result-preview">
            <div class="result-card">
              <a-tag color="success" style="margin-bottom:8px">✅ 合成完成</a-tag>
              <p class="result-text">{{ ttsText.slice(0, 80) }}{{ ttsText.length > 80 ? '...' : '' }}</p>
              <p class="result-meta">{{ resultDuration }}秒 · {{ resultSize }} · {{ voiceId?.slice(0,30) }}...</p>
            </div>
            <audio :src="'file://' + resultAudio" ref="audioPlayer" controls style="width:100%;margin-top:12px"></audio>
            <a-space style="margin-top:12px">
              <a-button size="small" @click="openFile">📁 打开文件</a-button>
              <a-button size="small" type="primary" @click="composeVideo">🎬 合成视频</a-button>
            </a-space>
          </div>

          <!-- 生成历史 -->
          <a-divider>生成历史</a-divider>
          <a-list :data-source="history" size="small" :pagination="{ pageSize: 5 }">
            <template #renderItem="{ item }">
              <a-list-item>
                <a-list-item-meta>
                  <template #title>{{ item.text?.slice(0, 30) }}...</template>
                  <template #description>{{ item.duration }}s · {{ item.created_at }}</template>
                </a-list-item-meta>
                <template #actions>
                  <a-button size="small" type="link" @click="playHistory(item)">播放</a-button>
                </template>
              </a-list-item>
            </template>
          </a-list>
        </a-card>
      </a-col>
    </a-row>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { message } from 'ant-design-vue'
import { SoundOutlined } from '@ant-design/icons-vue'

const voiceTab = ref('preset')
const voiceId = ref('moss_audio_c3f3f096-58af-11f1-9fc0-0e79d69db2c1')
const presetVoices = ref([])
const clonedVoices = ref([])
const cloneName = ref('')
const cloning = ref(false)

const ttsText = ref('')
const topic = ref('')
const speed = ref(1.3)
const vol = ref(1.0)
const emotion = ref('')
const generating = ref(false)
const aiWriting = ref(false)

const resultAudio = ref('')
const resultDuration = ref(0)
const resultSize = ref('')
const audioPlayer = ref(null)
const history = ref([])

onMounted(async () => {
  try {
    const resp = await window.api.python.call('voiceCloneModule', 'listVoices', {})
    if (resp.success) {
      presetVoices.value = resp.data.filter(v => v.type === 'preset')
      clonedVoices.value = resp.data.filter(v => v.type === 'cloned')
    }
  } catch {}
  try {
    const cfg = await window.api.config.getAll()
    if (cfg.minimax_voice) voiceId.value = cfg.minimax_voice
  } catch {}
  try { history.value = await window.api.db.list('voice', { orderBy: 'created_at', limit: 20 }) } catch {}
})

async function previewVoice(v) {
  try {
    message.loading('试听生成中...', 0)
    const outDir = await window.api.file.getTempDir()
    const outPath = await window.api.path.join(outDir, `preview_${Date.now()}.mp3`)
    const res = await window.api.python.call('voiceCloneModule', 'soundClone', {
      text: '你好，这是宝哥智能体的语音测试。', voice_id: v.id,
      output_path: outPath, speed: speed.value, model: 'speech-02-turbo'
    })
    message.destroy()
    if (res.success) {
      const a = new Audio('file://' + res.data.output_path)
      a.play()
      message.success('试听 ' + v.name)
    }
  } catch (e) { message.destroy(); message.error(e.message) }
}

async function uploadForClone() {
  const file = await window.api.file.selectFile({
    filters: [{ name: 'Audio', extensions: ['wav','mp3','m4a'] }]
  })
  if (file) cloneAudioPath.value = file
}

const cloneAudioPath = ref('')

async function doClone() {
  if (!cloneAudioPath.value) { message.warn('请选择音频文件'); return }
  if (!cloneName.value) { message.warn('请输入音色名称'); return }
  cloning.value = true
  try {
    const res = await window.api.python.call('voiceCloneModule', 'voiceClone', {
      audio_path: cloneAudioPath.value,
      voice_name: cloneName.value,
      text: '这是一个测试音频用于声音克隆'
    })
    if (res.success) {
      message.success('克隆成功！voice_id: ' + res.data.voice_id)
      voiceId.value = res.data.voice_id
    } else { message.error(res.error) }
  } catch (e) { message.error(e.message) }
  cloning.value = false
}

async function generateVoice() {
  if (!ttsText.value) { message.warn('请输入文本'); return }
  if (!voiceId.value) { message.warn('请选择或输入音色 ID'); return }

  generating.value = true
  try {
    const outDir = await window.api.file.getTempDir()
    const outPath = await window.api.path.join(outDir, `tts_${Date.now()}.mp3`)

    const res = await window.api.python.call('voiceV2Module', 'soundClone', {
      text: ttsText.value, voice_id: voiceId.value,
      output_path: outPath, speed: speed.value,
      volume: vol.value, emotions: emotion.value ? [emotion.value] : null,
      model: 'speech-02-turbo'
    })

    if (res.success) {
      resultAudio.value = res.data.output_path
      resultDuration.value = Math.round(res.data.duration)
      // Get file size
      try { const info = await window.api.file.getInfo(res.data.output_path); resultSize.value = (info.size / 1024).toFixed(0) + 'KB' } catch {}
      message.success(`合成完成 ${resultDuration.value}秒`)

      await window.api.db.create('voice', {
        id: `tts_${Date.now()}`, name: ttsText.value.slice(0, 30),
        audio_path: res.data.output_path, source: 'minimax', duration: res.data.duration
      })
      history.value = await window.api.db.list('voice', { orderBy: 'created_at', limit: 20 })
    } else {
      message.error('失败: ' + (res.error || '未知'))
    }
  } catch (e) { message.error(e.message) }
  generating.value = false
}

async function aiWrite() {
  if (!topic.value) { message.warn('请输入主题'); return }
  aiWriting.value = true
  try {
    const result = await window.api.llm.sendMessage(
      `你是短视频文案专家。请为主题"${topic.value}"写一段口播文案，200字左右，口语化有感染力，直接输出文案不要其他内容。`
    )
    ttsText.value = result
    message.success('AI 文案已生成')
  } catch (e) { message.error(e.message) }
  aiWriting.value = false
}

function openFile() {
  if (resultAudio.value) window.api.file.openPath(resultAudio.value)
}

async function composeVideo() {
  message.info('请前往「视频合成」页面完成视频制作')
}

function playHistory(item) {
  if (item.audio_path) {
    const a = new Audio('file://' + item.audio_path)
    a.play()
  }
}
</script>

<style scoped>
.voice-clone { max-width: 1400px; margin: 0 auto; }
.voice-list { max-height: 320px; overflow-y: auto; }
.voice-item { padding: 8px 10px; margin-bottom: 4px; border-radius: 6px; border: 1px solid var(--border); cursor: pointer; transition: all .2s; display: flex; justify-content: space-between; align-items: center; }
.voice-item:hover, .voice-item.active { border-color: var(--primary); background: rgba(255,107,107,0.08); }
.voice-name { font-weight: 600; font-size: 13px; }
.tts-params { margin-top: 12px; }
.param-label { font-size: 11px; color: var(--text-secondary); display: block; margin-bottom: 2px; }
.empty-result { text-align: center; padding: 40px 0; color: var(--text-secondary); }
.result-card { padding: 12px; background: rgba(38,222,129,0.05); border-radius: 8px; border: 1px solid rgba(38,222,129,0.2); }
.result-text { color: var(--text); font-size: 13px; margin: 4px 0; }
.result-meta { color: var(--text-secondary); font-size: 11px; }
</style>
