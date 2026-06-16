<template>
  <div class="studio-workbench">
    <div class="mode-switch">
      <button class="mode-btn" :class="{active: mode === 'manual'}" @click="setMode('manual')"><ThunderboltOutlined /> 手动</button>
      <button class="mode-btn" :class="{active: mode === 'auto'}" @click="setMode('auto')"><CloudSyncOutlined /> 自动</button>
      <button class="mode-btn" :class="{active: mode === 'script'}" @click="setMode('script')"><FileTextOutlined /> 脚本</button>
      <button class="mode-icon" title="帮助"><QuestionCircleOutlined /></button>
    </div>

    <section class="workflow-grid">
      <div class="left-stack">
        <article class="module-card extract-card" :class="{'step-active': currentStep === 1, 'step-done': currentStep > 1}">
          <ModuleHeader :step="1" title="提取文案" :icon="FileSearchOutlined" />

          <label class="field-label">视频链接</label>
          <div class="joined-control">
            <a-input
              v-model:value="shareUrl"
              placeholder="请输入视频链接"
              @pressEnter="startParse"
            />
            <a-button type="primary" :loading="parsing" @click="startParse">提取文案</a-button>
          </div>
          <div class="extract-actions">
            <a-button :loading="parsing" @click="pickTranscriptVideo">
              <FolderOpenOutlined /> 上传视频提取
            </a-button>
            <span>链接提取失败时，直接上传原视频跑 ASR。</span>
          </div>
          <input
            ref="uploadVideoInput"
            class="hidden-file"
            type="file"
            accept="video/*,audio/*"
            @change="handleBrowserUpload"
          />

          <label class="field-label">原文案</label>
          <a-textarea
            v-model:value="sourceText"
            class="fill-textarea"
            :rows="9"
            placeholder="提取的文案将显示在这里..."
          />
        </article>

        <article class="module-card rewrite-card" :class="{'step-active': currentStep === 2, 'step-done': currentStep > 2}">
          <ModuleHeader :step="2" title="改写文案" :icon="EditOutlined" />

          <div class="two-cols">
            <div>
              <label class="field-label">写作思路和模型</label>
              <a-select v-model:value="rewriteStyle" class="full-width">
                <a-select-option value="通用口播脚本">通用口播脚本</a-select-option>
                <a-select-option value="知识科普">知识科普</a-select-option>
                <a-select-option value="营销带货">营销带货</a-select-option>
                <a-select-option value="情感故事">情感故事</a-select-option>
              </a-select>
            </div>
            <div>
              <label class="field-label">字数限制</label>
              <div class="word-limit-row">
                <a-select v-model:value="limitMode">
                  <a-select-option value="custom">自定义</a-select-option>
                  <a-select-option value="short">短文案</a-select-option>
                  <a-select-option value="long">长文案</a-select-option>
                </a-select>
                <a-input-number v-model:value="wordLimit" :min="50" :max="1000" />
                <span>字</span>
              </div>
            </div>
          </div>

          <div class="action-row">
            <a-button type="primary" :loading="rewriting" @click="rewriteScript">
              <EditOutlined /> 一键改写文案
            </a-button>
            <a-button class="orange-btn" :loading="titleGenerating" @click="generateTitle">
              <ThunderboltOutlined /> AI 生成新标题
            </a-button>
          </div>

          <label class="field-label">改写内容</label>
          <a-textarea
            v-model:value="scriptText"
            class="fill-textarea rewrite-textarea"
            :rows="9"
            placeholder="改写的文案将显示在这里..."
          />
          <div class="counter">{{ scriptText.length }}</div>
        </article>
      </div>

      <div class="middle-stack">
        <article class="module-card voice-card" :class="{'step-active': currentStep === 3, 'step-done': currentStep > 3}">
          <ModuleHeader :step="3" title="声音设置" :icon="SoundOutlined">
            <button class="text-link" @click="goVoiceClone">上传声音</button>
          </ModuleHeader>

          <div class="status-pill" :class="{ ready: voices.length }">
            {{ voices.length ? '声音加载成功 · 在线' : '声音未加载，使用默认音色' }}
          </div>

          <label class="field-label">选择声音</label>
          <div class="select-with-icon">
            <a-select v-model:value="voiceId" class="full-width">
              <a-select-option v-for="voice in voices" :key="voice.id" :value="voice.id">
                {{ voice.name }}
              </a-select-option>
              <a-select-option v-if="!voices.length" :value="voiceId">默认音色</a-select-option>
            </a-select>
            <a-button class="icon-only" @click="loadVoices"><ReloadOutlined /></a-button>
          </div>

          <div class="voice-controls">
            <div>
              <label class="field-label">语速</label>
              <a-slider v-model:value="ttsSpeed" :min="0.5" :max="2" :step="0.1" />
            </div>
            <div>
              <label class="field-label">情绪强度</label>
              <div class="compact-row">
                <a-select v-model:value="ttsEmotion">
                  <a-select-option value="">正常</a-select-option>
                  <a-select-option value="happy">高兴</a-select-option>
                  <a-select-option value="sad">伤心</a-select-option>
                  <a-select-option value="angry">生气</a-select-option>
                  <a-select-option value="neutral">平静</a-select-option>
                </a-select>
                <a-input-number v-model:value="emotionStrength" :min="0" :max="1" :step="0.1" />
              </div>
            </div>
          </div>

          <a-button type="primary" block class="primary-gradient" :loading="ttsRunning" @click="runTTS">
            <SoundOutlined /> 试听声音
          </a-button>

          <div class="drop-preview">
            <SoundOutlined />
            <strong>克隆的声音将在这里播放</strong>
            <span>{{ ttsAudio ? `已生成 ${ttsDuration || '-'} 秒音频` : '稍候或点击上方试听音频' }}</span>
            <audio v-if="ttsAudio" :src="'file://' + ttsAudio" controls />
          </div>
        </article>

        <article class="module-card human-card" :class="{'step-active': currentStep === 4, 'step-done': currentStep > 4}">
          <ModuleHeader :step="4" title="口播形象" :icon="UserOutlined">
            <button class="text-link" @click="goDigitalHuman">照片驱动</button>
          </ModuleHeader>

          <div class="visual-mode-grid">
            <button
              class="visual-mode"
              :class="{ active: visualMode === 'video' }"
              @click="visualMode = 'video'"
            >
              <VideoCameraOutlined />
              <strong>真人视频</strong>
              <span>用本地口播素材</span>
            </button>
            <button
              class="visual-mode"
              :class="{ active: visualMode === 'photo' }"
              @click="visualMode = 'photo'"
            >
              <UserOutlined />
              <strong>照片驱动</strong>
              <span>跳转生成口播</span>
            </button>
            <button
              class="visual-mode"
              :class="{ active: visualMode === 'none' }"
              @click="setNoPersonMode"
            >
              <PictureOutlined />
              <strong>无人物</strong>
              <span>素材混剪字幕</span>
            </button>
          </div>

          <template v-if="visualMode === 'video'">
            <label class="field-label">真人口播视频</label>
            <div class="joined-control mini">
              <a-input :value="avatarVideo || '选择本地视频，作为剪辑主画面'" readonly />
              <a-button @click="pickVideoSource"><FolderOpenOutlined /></a-button>
            </div>
          </template>

          <template v-else-if="visualMode === 'photo'">
            <label class="field-label">照片驱动方案</label>
            <a-select v-model:value="humanVersion" class="full-width">
              <a-select-option value="高清基础版V2">高清基础版V2</a-select-option>
              <a-select-option value="SadTalker">SadTalker</a-select-option>
              <a-select-option value="InfiniteTalk">InfiniteTalk</a-select-option>
            </a-select>
          </template>

          <template v-else>
            <label class="field-label">画面策略</label>
            <div class="no-person-note">
              当前使用无人物模式：后续用背景素材、字幕、标题和配音生成视频，稳定性最高。
            </div>
          </template>

          <a-button type="primary" block class="primary-gradient" :loading="humanGenerating" @click="handleVisualAction">
            <component :is="visualActionIcon" /> {{ visualActionLabel }}
          </a-button>

          <div class="human-preview">
            <component :is="visualPreviewIcon" />
            <strong>{{ visualPreviewTitle }}</strong>
            <span>{{ visualPreviewDesc }}</span>
          </div>
        </article>
      </div>

      <div class="right-stack">
        <article class="module-card edit-card" :class="{'step-active': currentStep === 5, 'step-done': currentStep > 5}">
          <ModuleHeader :step="5" title="视频剪辑" :icon="ExperimentOutlined" />

          <div class="edit-layout">
            <div class="edit-form">
              <label class="field-label">视频源</label>
              <div class="joined-control mini">
                <a-input :value="videoSourceLabel" readonly />
                <a-button @click="pickVideoSource"><FolderOpenOutlined /></a-button>
              </div>

              <label class="field-label">字幕设置（关闭字幕后，才可以配置音频说）</label>
              <div class="toggle-row">
                <a-checkbox v-model:checked="subtitleEnabled">启用</a-checkbox>
                <a-radio-group v-model:value="subtitleMode">
                  <a-radio value="filter">字幕过滤</a-radio>
                  <a-radio value="only">仅打字幕</a-radio>
                  <a-radio value="none">不叠加原视频字幕进度</a-radio>
                </a-radio-group>
              </div>

              <div class="three-cols">
                <div>
                  <label class="field-label">混剪（选中后）素材</label>
                  <a-select v-model:value="mixMaterial" class="full-width">
                    <a-select-option value="none">不混剪</a-select-option>
                    <a-select-option value="auto">自动混剪</a-select-option>
                  </a-select>
                </div>
                <div>
                  <label class="field-label">视频背景</label>
                  <a-select v-model:value="bgmFile" class="full-width">
                    <a-select-option :value="null">视频背景模糊</a-select-option>
                    <a-select-option v-for="bgm in bgmList" :key="bgm.path" :value="bgm.path">
                      {{ bgm.name }}
                    </a-select-option>
                  </a-select>
                </div>
                <div>
                  <label class="field-label">BGM</label>
                  <div class="volume-inline">
                    <a-checkbox v-model:checked="bgmEnabled" />
                    <a-slider v-model:value="bgmVol" :min="0" :max="1" :step="0.1" />
                    <span>{{ bgmVol }}</span>
                  </div>
                </div>
              </div>

              <div class="volume-grid">
                <div>
                  <label class="field-label">人声音量</label>
                  <a-slider v-model:value="voiceVol" :min="0" :max="2" :step="0.1" />
                </div>
                <div>
                  <label class="field-label">BGM音量</label>
                  <a-slider v-model:value="bgmVol" :min="0" :max="1" :step="0.1" />
                </div>
              </div>

              <label class="field-label">剪辑口（自动识别静音片段）</label>
              <a-checkbox v-model:checked="autoCut">启用剪辑口</a-checkbox>

              <div class="action-row bottom-actions">
                <a-button @click="autoGenerateSubtitles"><EditOutlined /> 编辑字幕</a-button>
                <a-button type="primary" class="primary-gradient" :loading="composing" @click="composeVideo">
                  <PlayCircleOutlined /> 预览视频
                </a-button>
              </div>
            </div>

            <div class="video-preview">
              <video v-if="finalVideo" :src="'file://' + finalVideo" controls />
              <div v-else class="video-empty">
                <VideoCameraOutlined />
                <strong>预览视频画面</strong>
                <span>生成后视频将在此处预览播放</span>
              </div>
            </div>
          </div>
        </article>

        <div class="bottom-grid">
          <article class="module-card export-card" :class="{'step-active': currentStep === 6, 'step-done': currentStep > 6}">
            <ModuleHeader :step="6" title="视频导出（用于发布）" :icon="FileDoneOutlined" />

            <label class="field-label">标题</label>
            <div class="joined-control mini">
              <a-input v-model:value="titleH1" placeholder="输入视频标题" />
              <a-button @click="generateTitle">一键生成</a-button>
            </div>

            <label class="field-label">视频封面</label>
            <div class="cover-row">
              <button class="cover-picker"><PictureOutlined /> 图片裁剪</button>
              <div class="cover-settings">
                <a-select v-model:value="coverTemplate" class="full-width">
                  <a-select-option value="默认截图（前5秒）">默认截图（前5秒）</a-select-option>
                  <a-select-option value="标题封面">标题封面</a-select-option>
                </a-select>
                <div class="action-row">
                  <a-button>更换封面图片</a-button>
                  <a-button @click="openVideo">打开预览</a-button>
                </div>
              </div>
            </div>

            <label class="field-label">描述</label>
            <a-textarea v-model:value="description" :rows="2" placeholder="输入视频描述..." />
            <div class="desc-counter">{{ description.length }}/100</div>
          </article>

          <article class="module-card publish-card" :class="{'step-active': currentStep === 7, 'step-done': currentStep === 8}">
            <ModuleHeader :step="7" title="视频发布" :icon="CloudUploadOutlined" />

            <div class="two-cols">
              <div>
                <label class="field-label">视频地址</label>
                <div class="joined-control mini">
                  <a-input :value="finalVideo || '自动发布上一步视频...'" readonly />
                  <a-button @click="openVideo"><FolderOpenOutlined /></a-button>
                </div>
              </div>
              <div>
                <label class="field-label">视频草稿</label>
                <a-input v-model:value="draftAddress" placeholder="刷新地址" />
              </div>
            </div>

            <label class="field-label">发布方式</label>
            <div class="publish-options">
              <a-checkbox v-model:checked="directPublish">直接发布</a-checkbox>
              <a-checkbox v-model:checked="timedPublish">定时</a-checkbox>
              <a-checkbox v-model:checked="closeAfterPublish">发布后关闭浏览器</a-checkbox>
              <a-button type="primary" class="primary-gradient" :disabled="!finalVideo" @click="publishVideo">
                <CloudUploadOutlined /> 立即发布
              </a-button>
            </div>
          </article>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, defineComponent, h, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { message } from 'ant-design-vue'
import {
  CloudSyncOutlined,
  CloudUploadOutlined,
  EditOutlined,
  ExperimentOutlined,
  FileDoneOutlined,
  FileSearchOutlined,
  FileTextOutlined,
  FolderOpenOutlined,
  PictureOutlined,
  PlayCircleOutlined,
  QuestionCircleOutlined,
  ReloadOutlined,
  SoundOutlined,
  ThunderboltOutlined,
  UserOutlined,
  VideoCameraOutlined
} from '@ant-design/icons-vue'

const router = useRouter()

const ModuleHeader = defineComponent({
  props: {
    step: { type: Number, required: true },
    title: { type: String, required: true },
    icon: { type: [Object, Function], required: true }
  },
  setup(props, { slots }) {
    return () => h('header', { class: 'module-header' }, [
      h('div', { class: 'module-title' }, [
        h('span', { class: 'module-icon' }, [h(props.icon)]),
        h('span', null, `${props.step}. ${props.title}`),
        h(QuestionCircleOutlined, { class: 'help-icon' })
      ]),
      slots.default?.()
    ])
  }
})

const shareUrl = ref('')
const sourceText = ref('')
const scriptText = ref('')
const titleH1 = ref('')
const titleH2 = ref('')
const description = ref('')

// 自动/手动/脚本模式 + 步骤追踪
const mode = ref('manual')  // 'manual' | 'auto' | 'script'
const currentStep = ref(0)  // 0=未开始, 1-7 步骤
const stepRefs = ref({})

function setMode(m) {
  mode.value = m
  if (m === 'manual') {
    message.info('手动模式：每步需手动点按钮')
  } else if (m === 'auto') {
    message.success('自动模式：跑完当前步自动跳下一步')
    // 智能跳到第一个未完成的步骤
    smartScrollToNextPending()
  } else if (m === 'script') {
    message.info('脚本模式：填一次参数，全程自动跑完 7 步（待开发）')
  }
}

function scrollToStep(n, { smooth = true } = {}) {
  if (n < 1 || n > 7) return
  currentStep.value = n
  nextTick(() => {
    // 找到第 n 个 module-card 的位置
    const cards = document.querySelectorAll('.module-card')
    const card = cards[n - 1]
    if (card) {
      card.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: 'start' })
    }
  })
}

function smartScrollToNextPending() {
  // 找第一个未完成的步骤：根据 sourceText/scriptText/ttsAudio/outputVideo 判断
  let next = 1
  if (sourceText.value) next = 2
  if (scriptText.value && scriptText.value !== sourceText.value) next = 3
  if (ttsAudio.value) next = 4
  if (outputVideo.value) next = 5
  if (finalVideo.value) next = 6
  if (false) next = 7  // 没有发布状态字段
  scrollToStep(next)
}

function maybeAdvance(fromStep) {
  if (mode.value === 'auto') {
    scrollToStep(fromStep + 1)
  }
}
const parsing = ref(false)
const uploadVideoInput = ref(null)
const rewriting = ref(false)
const titleGenerating = ref(false)

const rewriteStyle = ref('通用口播脚本')
const limitMode = ref('custom')
const wordLimit = ref(200)

const voices = ref([])
const voiceId = ref('male-qn-qingse')
const ttsSpeed = ref(1.0)
const ttsEmotion = ref('')
const emotionStrength = ref(0.3)
const ttsRunning = ref(false)
const ttsAudio = ref('')
const ttsDuration = ref(0)

const digitalHumans = ref([])
const visualMode = ref('none')
const avatarVideo = ref(null)
const humanVersion = ref('高清基础版V2')
const humanGenerating = ref(false)

const subtitleEnabled = ref(true)
const subtitleMode = ref('filter')
const mixMaterial = ref('none')
const bgmList = ref([])
const bgmFile = ref(null)
const bgmEnabled = ref(true)
const bgmVol = ref(0.3)
const voiceVol = ref(1)
const autoCut = ref(false)
const subtitles = ref([])
const composing = ref(false)
const finalVideo = ref('')

const coverTemplate = ref('默认截图（前5秒）')
const draftAddress = ref('')
const directPublish = ref(false)
const timedPublish = ref(true)
const closeAfterPublish = ref(false)

const visualActionLabel = computed(() => {
  if (visualMode.value === 'video') return avatarVideo.value ? '已选择视频' : '选择视频'
  if (visualMode.value === 'photo') return '去生成照片口播'
  return '使用无人物模式'
})

const visualActionIcon = computed(() => {
  if (visualMode.value === 'video') return FolderOpenOutlined
  if (visualMode.value === 'photo') return UserOutlined
  return PictureOutlined
})

const visualPreviewIcon = computed(() => {
  if (visualMode.value === 'video') return VideoCameraOutlined
  if (visualMode.value === 'photo') return UserOutlined
  return PictureOutlined
})

const visualPreviewTitle = computed(() => {
  if (visualMode.value === 'video') return avatarVideo.value ? '已选择真人口播视频' : '等待选择真人视频'
  if (visualMode.value === 'photo') return '照片驱动在独立页面生成'
  return '无人物混剪模式'
})

const visualPreviewDesc = computed(() => {
  if (visualMode.value === 'video') return avatarVideo.value ? avatarVideo.value.split('/').pop() : '推荐使用已录制真人口播素材'
  if (visualMode.value === 'photo') return `${humanVersion.value}，生成后可作为剪辑视频源`
  return '用配音、字幕、背景和素材完成视频'
})

const videoSourceLabel = computed(() => {
  if (avatarVideo.value) return avatarVideo.value
  if (visualMode.value === 'photo') return '照片驱动视频生成后将作为视频源'
  if (visualMode.value === 'none') return '无人物模式：使用背景素材和字幕生成'
  return '请选择真人口播视频'
})

onMounted(async () => {
  await Promise.all([loadVoices(), loadDigitalHumans(), loadBgmResources(), loadRecentDraft()])
})

async function loadVoices() {
  try {
    const resp = await window.api.python.call('voiceCloneModule', 'listVoices', {})
    if (resp.success && Array.isArray(resp.data)) {
      voices.value = resp.data
      if (!voices.value.some(v => v.id === voiceId.value) && voices.value[0]) {
        voiceId.value = voices.value[0].id
      }
    }
  } catch {}
}

async function loadDigitalHumans() {
  try {
    digitalHumans.value = await window.api.db.list('digital_human', { limit: 50 })
  } catch {}
}

async function loadBgmResources() {
  try {
    const bgm = await window.api.videoComposition.getBgmResources()
    if (!bgm) return
    bgmList.value = Object.entries(bgm).flatMap(([category, files]) =>
      files.map(file => ({ name: `[${category}] ${file.name}`, path: file.path }))
    )
  } catch {}
}

async function loadRecentDraft() {
  try {
    const rows = await window.api.db.search('draft', '', [], { orderBy: 'created_at', limit: 1 })
    const content = rows?.[0]?.content ? JSON.parse(rows[0].content) : null
    if (content?.text && !sourceText.value) sourceText.value = content.text
  } catch {}
}

async function startParse() {
  const rawInput = shareUrl.value.trim()
  if (!rawInput) {
    message.warning('请输入视频链接')
    return
  }

  const parseTarget = extractShareTarget(rawInput)
  if (!window.api?.videoParser) {
    parsing.value = true
    try {
      const result = await callPythonPreview('videoParserModule', 'parseAndExtract', { share_url: parseTarget })
      const data = result?.data || result || {}
      const text = getTranscriptText(data)
      if (text) {
        applyTranscriptResult(data, text)
      } else {
        handleNoTranscript(data)
      }
    } catch {
      handleNoTranscript()
    } finally {
      parsing.value = false
    }
    return
  }

  parsing.value = true
  try {
    const result = await window.api.videoParser.parseAndExtract(parseTarget)
    if (result.success) {
      const data = result.data?.data || result.data || {}
      const text = getTranscriptText(data)
      if (text) {
        applyTranscriptResult(data, text)
        await window.api.db.create('draft', {
          id: `parse_${Date.now()}`,
          title: titleH1.value || '视频文案',
          template_id: 'parse',
          content: JSON.stringify({ text, source: rawInput, video_url: data.video_url || '', platform: data.platform || 'douyin' })
        })
      } else {
        handleNoTranscript(data)
      }
    } else {
      message.error('提取失败: ' + (result.error || '未知错误'))
    }
  } catch (error) {
    message.error(error.message || '提取失败')
  } finally {
    parsing.value = false
  }
}

function extractShareTarget(input) {
  const url = input.match(/https?:\/\/[^\s，。"'<>]+/i)?.[0]
  return url || input
}

function getTranscriptText(data) {
  const transcript = data?.transcript
  if (typeof transcript === 'string') return transcript.trim()
  if (transcript?.text) return String(transcript.text).trim()
  if (data?.extracted_text) return String(data.extracted_text).trim()
  if (Array.isArray(transcript?.segments)) {
    return transcript.segments
      .map(item => item.text || item.content || '')
      .join('')
      .trim()
  }
  return ''
}

function applyTranscriptResult(data, text) {
  sourceText.value = text
  // scriptText 不预填原文，让用户点击"一键改写"后才填充
  if (!titleH1.value) titleH1.value = data?.title || text.slice(0, 20)
  message.success('逐字稿提取完成')
  maybeAdvance(1)
}

function handleNoTranscript(data = {}) {
  sourceText.value = ''
  if (!titleH1.value && data.title && data.video_url) titleH1.value = data.title
  const detail = data.error ? `原因：${String(data.error).slice(0, 80)}` : ''
  const reason = data.video_url
    ? `已解析到视频链接，但没有拿到可用逐字稿。${detail || '可上传本地视频提取。'}`
    : `没有解析到有效视频链接。请粘贴包含 https://v.douyin.com/ 的分享链接，或上传本地视频。${detail}`
  message.warning(reason)
}

async function pickTranscriptVideo() {
  if (window.api?.file?.selectFile) {
    const file = await window.api.file.selectFile({
      properties: ['openFile'],
      filters: [{ name: 'Media', extensions: ['mp4', 'mov', 'avi', 'mkv', 'mp3', 'wav', 'm4a', 'aac'] }]
    })
    if (file) await transcribeLocalPath(file)
    return
  }
  uploadVideoInput.value?.click()
}

async function transcribeLocalPath(filePath) {
  parsing.value = true
  try {
    const result = await window.api.python.call('videoParserModule', 'transcribe_file', { file_path: filePath })
    const data = result?.data || result || {}
    const text = getTranscriptText(data)
    if (!text) {
      message.warning(data.error || '没有识别到可用逐字稿')
      return
    }
    applyTranscriptResult(data, text)
    avatarVideo.value = filePath
    visualMode.value = 'video'
  } catch (error) {
    message.error(error.message || '上传视频提取失败')
  } finally {
    parsing.value = false
  }
}

async function handleBrowserUpload(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  parsing.value = true
  try {
    const form = new FormData()
    form.append('file', file)
    const response = await fetch('http://127.0.0.1:15888/transcribe-upload', {
      method: 'POST',
      body: form
    })
    if (!response.ok) throw new Error(await response.text())
    const data = await response.json()
    const text = getTranscriptText(data)
    if (!text) {
      message.warning(data.error || '没有识别到可用逐字稿')
      return
    }
    applyTranscriptResult(data, text)
  } catch (error) {
    message.error(`上传视频提取失败：${String(error.message || error).slice(0, 120)}`)
  } finally {
    parsing.value = false
  }
}

async function callPythonPreview(moduleName, functionName, params = {}) {
  const response = await fetch('http://127.0.0.1:15888/call', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ moduleName, functionName, params })
  })
  if (!response.ok) throw new Error(`Python service ${response.status}`)
  return response.json()
}

async function rewriteScript() {
  const base = sourceText.value || scriptText.value
  if (!base.trim()) {
    message.warning('请先提取或输入文案')
    return
  }
  rewriting.value = true
  try {
    const prompt = `你是爆款短视频口播脚本改写专家。请将下面这段原始文案，**真正重新创作**一份短视频口播脚本。

【改写要求 - 必须严格遵守】
1. **结构重组**：不能按原文顺序照搬，必须重新组织：开头钩子 → 核心论点 → 案例/数字 → 结尾引导
2. **用词全部重写**：不能保留原文的长句子、倒装、口头禅（"啊""就是说""然后呢"等全部删掉）
3. **开头加钩子**：第一句必须是 1 句话钩住观众（疑问/震惊/共鸣/悬念），让人想听下去
4. **口语化**：用 15-20 字以内的短句，多用"你""我"，节奏要快
5. **保留核心信息**：原文中具体数字、案例、关键概念必须保留
6. **风格**：${rewriteStyle.value}
7. **字数**：控制在 ${wordLimit.value} 字以内
8. **输出**：只输出改写后的口播脚本，不要任何解释、标题、引导语

【原文案】
${base}

【改写后的口播脚本】`
    const result = await window.api.llm.sendMessage(prompt)
    scriptText.value = String(result || '').trim()
    message.success('文案改写完成')
    maybeAdvance(2)
  } catch (error) {
    message.error('改写失败，请检查 LLM 配置: ' + (error.message || '未知错误'))
  } finally {
    rewriting.value = false
  }
}

async function generateTitle() {
  const base = scriptText.value || sourceText.value
  if (!base.trim()) {
    message.warning('请先准备文案')
    return
  }
  titleGenerating.value = true
  try {
    const prompt = `基于下面短视频文案生成一个吸引人的中文标题，12字以内，只输出标题。\n\n${base}`
    const result = await window.api.llm.sendMessage(prompt)
    titleH1.value = String(result || '').replace(/[「」"']/g, '').trim().slice(0, 24)
    message.success('标题生成完成')
  } catch (error) {
    message.error('标题生成失败: ' + (error.message || '未知错误'))
  } finally {
    titleGenerating.value = false
  }
}

async function runTTS() {
  if (!scriptText.value.trim()) {
    message.warning('请先准备改写文案')
    return
  }
  ttsRunning.value = true
  try {
    const outDir = await window.api.file.getTempDir()
    await window.api.file.mkdir(outDir)
    const outPath = await window.api.path.join(outDir, `studio_tts_${Date.now()}.mp3`)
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
      // 同时存到 localStorage，让数字人页能自动取用
      try {
        localStorage.setItem('qingyu_last_tts', JSON.stringify({
          path: res.data.output_path,
          duration: ttsDuration.value,
          text: scriptText.value.slice(0, 100),
          voice_id: voiceId.value,
          speed: ttsSpeed.value,
          created_at: Date.now(),
        }))
      } catch {}
      message.success(`声音生成完成 ${ttsDuration.value || ''}秒`)
      maybeAdvance(3)
    } else {
      message.error('声音生成失败: ' + (res.error || '未知错误'))
    }
  } catch (error) {
    message.error(error.message || '声音生成失败')
  } finally {
    ttsRunning.value = false
  }
}

function autoGenerateSubtitles() {
  if (!scriptText.value.trim()) {
    message.warning('请先准备文案')
    return
  }
  const text = scriptText.value.replace(/\n/g, ' ')
  const sentences = text.split(/[，。！？,\.!\?~～、\n]+/).map(s => s.trim()).filter(Boolean)
  const totalLen = Math.max(text.length, 1)
  const totalDur = ttsDuration.value || Math.max(8, totalLen * 0.22)
  const charsPerSec = totalLen / totalDur
  let cursor = 0
  subtitles.value = sentences.map((sentence, index) => {
    const duration = Math.max(1.2, sentence.length / charsPerSec)
    const sub = {
      index,
      start: Number(cursor.toFixed(1)),
      end: Number((cursor + duration).toFixed(1)),
      text: sentence
    }
    cursor += duration
    return sub
  })
  message.success(`已生成 ${subtitles.value.length} 条字幕`)
}

async function composeVideo() {
  if (!ttsAudio.value) {
    await runTTS()
    if (!ttsAudio.value) return
  }
  if (!subtitles.value.length && subtitleEnabled.value) autoGenerateSubtitles()
  composing.value = true
  try {
    const outDir = await window.api.file.getTempDir()
    await window.api.file.mkdir(outDir)
    const outPath = await window.api.path.join(outDir, `studio_final_${Date.now()}.mp4`)
    const result = await window.api.videoComposition.compose({
      template: null,
      subtitles: subtitleEnabled.value ? subtitles.value : [],
      audioFile: ttsAudio.value,
      videoFile: visualMode.value === 'video' ? avatarVideo.value || null : null,
      bgmFile: bgmEnabled.value ? bgmFile.value : null,
      titleH1: titleH1.value,
      titleH2: titleH2.value,
      outputFile: outPath,
      voiceVol: voiceVol.value,
      bgmVol: bgmVol.value
    })
    if (result.success === false) {
      message.error('视频生成失败: ' + (result.error || '未知错误'))
      return
    }
    finalVideo.value = result.data?.outputFile || outPath
    await window.api.db.create('task', {
      id: `task_${Date.now()}`,
      title: titleH1.value || '视频合成',
      mode: 'studio',
      status: 'completed',
      pipeline_data: JSON.stringify({ outputFile: finalVideo.value })
    })
    message.success('视频预览生成完成')
  } catch (error) {
    message.error('视频生成失败: ' + (error.message || '未知错误'))
  } finally {
    composing.value = false
  }
}

async function pickVideoSource() {
  const file = await window.api.file.selectFile({
    properties: ['openFile'],
    filters: [{ name: 'Video', extensions: ['mp4', 'mov', 'avi', 'mkv'] }]
  })
  if (file) {
    visualMode.value = 'video'
    avatarVideo.value = file
  }
}

function setNoPersonMode() {
  visualMode.value = 'none'
  avatarVideo.value = null
}

async function handleVisualAction() {
  if (visualMode.value === 'video') {
    await pickVideoSource()
    return
  }
  if (visualMode.value === 'photo') {
    goDigitalHuman()
    return
  }
  markNoPersonReady()
}

function markNoPersonReady() {
  humanGenerating.value = true
  setTimeout(() => {
    humanGenerating.value = false
    message.success('已使用无人物混剪模式')
  }, 500)
}

function openVideo() {
  if (finalVideo.value) window.api.file.openPath(finalVideo.value)
  else message.info('暂无可打开的视频')
}

function publishVideo() {
  message.success('发布任务已提交')
}

function goVoiceClone() { router.push('/voice-clone') }
function goDigitalHuman() { router.push('/digital-human') }
</script>

<style scoped>
.studio-workbench {
  min-height: 100%;
  padding: 10px 22px 24px;
  background:
    radial-gradient(circle at 30% -10%, rgba(147, 51, 234, 0.18), transparent 32%),
    linear-gradient(180deg, #111827 0%, #0d1117 60%, #0b111d 100%);
  color: var(--text-primary);
}

.mode-switch {
  width: max-content;
  margin: 0 auto 14px;
  padding: 5px;
  display: flex;
  align-items: center;
  gap: 4px;
  border: 1px solid rgba(168, 85, 247, 0.35);
  border-radius: 22px;
  background: rgba(31, 41, 55, 0.78);
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.22), inset 0 0 18px rgba(147, 51, 234, 0.14);
}

.mode-btn,
.mode-icon {
  height: 26px;
  border: 0;
  border-radius: 15px;
  padding: 0 14px;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--text-secondary);
  background: transparent;
  font-size: 12px;
  cursor: pointer;
}

.mode-btn.active {
  color: #fff;
  background: linear-gradient(135deg, #4f46e5, #d946ef);
  box-shadow: 0 0 16px rgba(168, 85, 247, 0.45);
}

.mode-icon {
  width: 28px;
  padding: 0;
  justify-content: center;
}

.workflow-grid {
  display: grid;
  grid-template-columns: minmax(280px, 1fr) minmax(290px, 1fr) minmax(520px, 2fr);
  gap: 12px;
  align-items: stretch;
}

.left-stack,
.middle-stack,
.right-stack {
  display: grid;
  gap: 12px;
}

.left-stack,
.middle-stack {
  grid-template-rows: 1fr 1fr;
}

.right-stack {
  grid-template-rows: minmax(390px, 1.35fr) minmax(260px, 0.85fr);
}

.bottom-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.module-card {
  min-width: 0;
  padding: 13px;
  border: 1px solid rgba(148, 163, 184, 0.12);
  border-radius: 8px;
  background: rgba(22, 27, 34, 0.86);
  box-shadow: 0 14px 28px rgba(0, 0, 0, 0.22);
  /* overflow: visible 让 ant-select 下拉框不被裁剪 */
  overflow: visible;
}

/* 给 ant-select 下拉框设高 z-index，确保浮在所有卡片之上 */
.module-card :deep(.ant-select-dropdown) {
  z-index: 9999;
}

.module-header {
  height: 30px;
  margin: -13px -13px 12px;
  padding: 7px 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: rgba(31, 41, 55, 0.62);
  border-bottom: 1px solid rgba(148, 163, 184, 0.08);
}

.module-title {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #f8fafc;
  font-size: 13px;
  font-weight: 700;
}

.module-icon {
  width: 24px;
  height: 24px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  background: linear-gradient(135deg, #2563eb, #d946ef);
  box-shadow: 0 0 18px rgba(147, 51, 234, 0.42);
}

.help-icon {
  color: var(--text-secondary);
  font-size: 12px;
}

.text-link {
  border: 0;
  background: transparent;
  color: #d946ef;
  font-size: 12px;
  cursor: pointer;
}

.field-label {
  display: block;
  margin: 10px 0 6px;
  color: #d7dce5;
  font-size: 12px;
  font-weight: 600;
}

.full-width {
  width: 100%;
}

.joined-control {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 0;
}

.joined-control :deep(.ant-input),
.joined-control :deep(.ant-input-affix-wrapper) {
  border-radius: 6px 0 0 6px !important;
}

.joined-control :deep(.ant-btn) {
  border-radius: 0 6px 6px 0 !important;
  height: 36px;
}

.joined-control.mini :deep(.ant-btn) {
  min-width: 42px;
}

.extract-actions {
  margin-top: 8px;
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-secondary);
  font-size: 11px;
}

.extract-actions :deep(.ant-btn) {
  height: 30px;
  padding: 0 12px;
  font-size: 12px;
}

.hidden-file {
  display: none;
}

.fill-textarea {
  min-height: 148px;
}

.rewrite-textarea {
  min-height: 132px;
}

/* 自动模式：步骤高亮 */
.module-card.step-active {
  border-color: #9333ea !important;
  box-shadow: 0 0 0 2px rgba(147, 51, 234, 0.4), 0 14px 28px rgba(0, 0, 0, 0.22) !important;
  scroll-margin-top: 80px;
  transition: box-shadow 0.3s ease, border-color 0.3s ease;
}
.module-card.step-done {
  border-color: rgba(34, 197, 94, 0.4) !important;
  opacity: 0.85;
}
.module-card.step-done::after {
  content: '✓';
  position: absolute;
  top: 8px;
  right: 8px;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: #22c55e;
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  font-weight: bold;
  z-index: 1;
}
.module-card { position: relative; }

.two-cols {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}

.three-cols {
  display: grid;
  grid-template-columns: 0.9fr 1fr 0.9fr;
  gap: 10px;
}

.word-limit-row,
.compact-row,
.select-with-icon,
.volume-inline {
  display: flex;
  align-items: center;
  gap: 8px;
}

.word-limit-row :deep(.ant-select) {
  min-width: 94px;
}

.action-row {
  display: flex;
  gap: 10px;
  margin-top: 12px;
}

.action-row :deep(.ant-btn) {
  flex: 1;
}

.orange-btn {
  border: 0 !important;
  color: #fff !important;
  background: linear-gradient(135deg, #f59e0b, #f97316) !important;
}

.counter,
.desc-counter {
  margin-top: 4px;
  text-align: right;
  color: var(--text-secondary);
  font-size: 11px;
}

.status-pill {
  height: 27px;
  padding: 0 10px;
  display: flex;
  align-items: center;
  border-radius: 5px;
  color: #fbbf24;
  background: rgba(245, 158, 11, 0.12);
  border: 1px solid rgba(245, 158, 11, 0.22);
  font-size: 12px;
}

.status-pill.ready {
  color: #34d399;
  background: rgba(34, 197, 94, 0.15);
  border-color: rgba(34, 197, 94, 0.28);
}

.icon-only {
  width: 36px;
  padding: 0 !important;
}

.voice-controls,
.volume-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.primary-gradient {
  margin-top: 12px;
  border: 0 !important;
  background: linear-gradient(135deg, #2563eb, #d946ef) !important;
}

.drop-preview,
.human-preview,
.video-empty {
  margin-top: 12px;
  min-height: 118px;
  border: 1px dashed rgba(148, 163, 184, 0.35);
  border-radius: 8px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: var(--text-secondary);
  text-align: center;
}

.drop-preview > .anticon,
.human-preview > .anticon,
.video-empty > .anticon {
  font-size: 31px;
  color: #cbd5e1;
}

.drop-preview strong,
.human-preview strong,
.video-empty strong {
  color: #cbd5e1;
  font-size: 12px;
}

.drop-preview span,
.human-preview span,
.video-empty span {
  font-size: 11px;
}

.drop-preview audio {
  width: calc(100% - 22px);
}

.human-preview {
  min-height: 170px;
}

.visual-mode-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
}

.visual-mode {
  min-width: 0;
  height: 78px;
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 8px;
  padding: 8px 6px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  color: var(--text-secondary);
  background: rgba(15, 23, 42, 0.38);
  cursor: pointer;
  transition: border-color 0.2s, background 0.2s, transform 0.2s;
}

.visual-mode:hover {
  border-color: rgba(168, 85, 247, 0.45);
  background: rgba(147, 51, 234, 0.12);
}

.visual-mode.active {
  border-color: rgba(168, 85, 247, 0.65);
  background: linear-gradient(135deg, rgba(37, 99, 235, 0.22), rgba(217, 70, 239, 0.18));
  color: #fff;
  box-shadow: inset 0 0 18px rgba(147, 51, 234, 0.14);
}

.visual-mode > .anticon {
  font-size: 18px;
}

.visual-mode strong {
  max-width: 100%;
  overflow: hidden;
  color: inherit;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.visual-mode span {
  max-width: 100%;
  overflow: hidden;
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.no-person-note {
  min-height: 36px;
  padding: 9px 10px;
  border: 1px solid rgba(34, 197, 94, 0.22);
  border-radius: 6px;
  color: #bbf7d0;
  background: rgba(34, 197, 94, 0.1);
  font-size: 12px;
  line-height: 1.45;
}

.edit-layout {
  height: calc(100% - 18px);
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(260px, 0.9fr);
  gap: 12px;
}

.edit-form {
  min-width: 0;
}

.toggle-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.toggle-row :deep(.ant-radio-wrapper),
.toggle-row :deep(.ant-checkbox-wrapper) {
  margin-inline-end: 4px;
  font-size: 12px !important;
}

.volume-inline :deep(.ant-slider) {
  flex: 1;
  min-width: 70px;
}

.bottom-actions {
  align-items: flex-end;
}

.video-preview {
  min-height: 330px;
  border: 1px dashed rgba(148, 163, 184, 0.42);
  border-radius: 8px;
  overflow: hidden;
}

.video-preview video {
  width: 100%;
  height: 100%;
  min-height: 330px;
  object-fit: contain;
  background: #05070d;
}

.video-empty {
  height: 100%;
  min-height: 330px;
  margin: 0;
}

.cover-row {
  display: grid;
  grid-template-columns: 72px minmax(0, 1fr);
  gap: 10px;
}

.cover-picker {
  height: 82px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  border-radius: 6px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  color: var(--text-secondary);
  background: rgba(15, 23, 42, 0.35);
  cursor: pointer;
}

.cover-settings {
  min-width: 0;
}

.publish-options {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px 12px;
  align-items: center;
}

.publish-options :deep(.ant-btn) {
  margin-top: 0;
}

@media (max-width: 1180px) {
  .workflow-grid {
    grid-template-columns: 1fr;
  }

  .left-stack,
  .middle-stack,
  .right-stack {
    grid-template-rows: none;
  }
}

@media (max-width: 760px) {
  .studio-workbench {
    padding: 10px;
  }

  .bottom-grid,
  .two-cols,
  .three-cols,
  .voice-controls,
  .volume-grid,
  .edit-layout {
    grid-template-columns: 1fr;
  }

  .mode-switch {
    width: 100%;
    justify-content: center;
  }
}
</style>
