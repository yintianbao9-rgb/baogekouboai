<template>
  <div class="digital-human">
    <a-page-header title="数字人" sub-title="SadTalker 唇形驱动 · 一张照片开口说话" />

    <a-row :gutter="16">
      <a-col :span="8">
        <a-card title="1. 选择形象" size="small">
          <div class="image-grid">
            <div v-for="img in exampleImages" :key="img"
              class="image-item" :class="{ active: selectedImage === img }"
              @click="selectedImage = img">
              <img :src="'file://' + img" class="face-preview" />
            </div>
          </div>
          <a-divider>或上传自定义素材</a-divider>
          <a-space direction="vertical" style="width:100%">
            <a-button block @click="uploadImage">📷 上传照片</a-button>
            <a-button block @click="uploadVideo">🎬 上传视频</a-button>
          </a-space>
          <div v-if="customImage" class="selected-file">📷 {{ customImage.split('/').pop() }}</div>
          <div v-if="customVideo" class="selected-file">🎬 {{ customVideo.split('/').pop() }}</div>
        </a-card>
      </a-col>

      <a-col :span="8">
        <a-card title="2. 选择音频" size="small">
          <a-tabs v-model:activeKey="audioSource" size="small">
            <a-tab-pane key="tts" tab="合成语音">
              <a-textarea v-model:value="ttsText" :rows="4" placeholder="输入文本，AI 配音..." />
              <a-space style="margin-top:8px">
                <span>语速</span>
                <a-slider v-model:value="ttsSpeed" :min="0.8" :max="2.0" :step="0.1" style="width:100px" />
                <span>{{ ttsSpeed }}x</span>
              </a-space>
              <a-button type="primary" block :loading="ttsRunning" @click="runTTS" style="margin-top:8px">
                🎙️ 合成语音
              </a-button>
              <div v-if="ttsAudio" style="margin-top:8px">
                <a-tag color="success">完成 {{ ttsDuration }}秒</a-tag>
                <audio :src="'file://' + ttsAudio" controls style="width:100%;margin-top:4px" />
              </div>
            </a-tab-pane>
            <a-tab-pane key="file" tab="上传音频">
              <a-button block @click="uploadAudio">选择音频文件</a-button>
              <div v-if="uploadedAudio" class="selected-file">{{ uploadedAudio.split('/').pop() }}</div>
            </a-tab-pane>
          </a-tabs>
        </a-card>
      </a-col>

      <a-col :span="8">
        <a-card title="3. 生成数字人" size="small">
          <div class="summary">
            <p>形象：{{ (selectedImage || customImage || customVideo || '未选择').split('/').pop() }}</p>
            <p>音频：{{ (ttsAudio || uploadedAudio || '未选择').split('/').pop() }}</p>
          </div>
          <a-divider style="margin:8px 0">选择引擎</a-divider>
          <a-radio-group v-model:value="engine" style="width:100%">
            <a-radio value="aliyun720" style="display:block;margin-bottom:8px">
              <b>阿里云万相</b> · 720P · ~90秒 · 0.9元/秒
            </a-radio>
            <a-radio value="aliyun480" style="display:block;margin-bottom:8px">
              <b>阿里云万相</b> · 480P · ~60秒 · 0.5元/秒
            </a-radio>
            <a-radio value="sadtalker" style="display:block">
              <b>SadTalker</b> · 本地CPU · ~10分钟 · 免费
            </a-radio>
          </a-radio-group>
          <p v-if="engine === 'sadtalker'" class="note">⚠️ CPU 渲染较慢，每秒音频约需 2 分钟</p>
          <a-button type="primary" block size="large"
            :loading="generating"
            :disabled="!activeAudio || !(selectedImage || customImage)"
            @click="generateDigitalHuman"
            style="margin-top:12px">
            🎬 生成数字人视频
          </a-button>
          <div v-if="generating" style="text-align:center;margin-top:12px">
            <a-spin />
            <p style="color:var(--text-secondary);margin-top:8px">SadTalker 渲染中，请耐心等待...</p>
          </div>
          <div v-if="outputVideo" class="result-box" style="margin-top:12px">
            <a-tag color="success">生成完成</a-tag>
            <p class="result-file">{{ outputVideo.split('/').pop() }}</p>
            <a-space style="margin-top:8px">
              <a-button @click="openVideo">📁 打开</a-button>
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

const audioSource = ref('tts')
const ttsText = ref('')
const ttsSpeed = ref(1.3)
const ttsRunning = ref(false)
const ttsAudio = ref('')
const ttsDuration = ref(0)
const uploadedAudio = ref('')

const engine = ref('aliyun720')
const generating = ref(false)
const outputVideo = ref('')

const activeAudio = computed(() => ttsAudio.value || uploadedAudio.value)

onMounted(async () => {
  // 加载 SadTalker 示例图片
  try {
    const sadtalkerDir = '/Users/a111/SadTalker/examples/source_image'
    const files = await window.api.file.readDir(sadtalkerDir)
    exampleImages.value = files.filter(f => f.name.endsWith('.png')).map(f => sadtalkerDir + '/' + f.name)
    if (exampleImages.value.length > 0) selectedImage.value = exampleImages.value[0]
  } catch {}
})

async function uploadImage() {
  const file = await window.api.file.selectFile({
    filters: [{ name: 'Images', extensions: ['png','jpg','jpeg'] }]
  })
  if (file) customImage.value = file
}

async function uploadVideo() {
  const file = await window.api.file.selectFile({
    filters: [{ name: 'Video', extensions: ['mp4','mov','webm'] }]
  })
  if (file) customVideo.value = file
}

async function uploadAudio() {
  const file = await window.api.file.selectFile({
    filters: [{ name: 'Audio', extensions: ['wav','mp3','m4a'] }]
  })
  if (file) uploadedAudio.value = file
}

async function runTTS() {
  if (!ttsText.value) { message.warn('请输入文本'); return }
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
  const image = customVideo.value || customImage.value || selectedImage.value
  if (!audio || !image) { message.warn('请选择形象和音频'); return }

  generating.value = true
  try {
    const outDir = await window.api.file.getTempDir()
    const res = await window.api.python.call('humanModule', 'generateDigitalHuman', {
      audio_file: audio,
      video_file: image,
      output_dir: outDir,
      model_version: engine.value
    })
    if (res.success) {
      outputVideo.value = res.data.output_file
      message.success('数字人生成完成！')
    } else { message.error('失败: ' + (res.error || '未知')) }
  } catch (e) { message.error(e.message) }
  generating.value = false
}

function openVideo() { if (outputVideo.value) window.api.file.openPath(outputVideo.value) }
function playVideo() { if (outputVideo.value) window.api.file.openExternal('file://' + outputVideo.value) }
</script>

<style scoped>
.digital-human { max-width: 1200px; margin: 0 auto; }
.image-grid { display: flex; flex-wrap: wrap; gap: 8px; max-height: 300px; overflow-y: auto; }
.image-item { width: 90px; height: 90px; border-radius: 8px; overflow: hidden; cursor: pointer; border: 2px solid transparent; }
.image-item:hover, .image-item.active { border-color: var(--primary); }
.face-preview { width: 100%; height: 100%; object-fit: cover; }
.selected-file { margin-top: 8px; padding: 8px; background: rgba(42,42,42,0.5); border-radius: 6px; font-size: 12px; }
.summary { padding: 12px; background: rgba(42,42,42,0.5); border-radius: 8px; }
.summary p { margin-bottom: 4px; font-size: 13px; }
.note { color: var(--warning); font-size: 11px !important; margin-top: 8px !important; }
.result-box { text-align: center; padding: 16px; background: rgba(38,222,129,0.05); border-radius: 8px; border: 1px solid rgba(38,222,129,0.2); }
.result-file { font-size: 13px; color: var(--text); margin-top: 8px; }
</style>
