<template>
  <div class="studio-workbench">
    <div class="mode-switch">
      <button class="mode-btn" title="每一步确认后再继续" :class="{active: mode === 'manual'}" @click="setMode('manual')"><ThunderboltOutlined /> 逐步操作</button>
      <button class="mode-btn" title="按顺序自动执行后续步骤" :class="{active: mode === 'auto'}" @click="setMode('auto')"><CloudSyncOutlined /> 全自动</button>
      <button class="mode-icon" title="帮助"><QuestionCircleOutlined /></button>
    </div>

    <div v-if="isFakeE2E" class="fake-banner">
      <ExperimentOutlined />
      <strong>Fake E2E 测试模式</strong>
      <span>已开启 VITE_FAKE_E2E=1，不会调用真实 HeyGen / LLM / TTS，不扣积分</span>
    </div>

    <section class="workflow-grid">
      <div class="left-stack">
        <article data-workflow-step="1" class="module-card extract-card" :class="{'step-active': currentStep === 1, 'step-done': currentStep > 1}">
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

        <article data-workflow-step="2" class="module-card rewrite-card" :class="{'step-active': currentStep === 2, 'step-done': currentStep > 2}">
          <ModuleHeader :step="2" title="改写文案" :icon="EditOutlined" />

          <div class="two-cols">
            <div>
              <label class="field-label">写作思路和模型</label>
              <a-select v-model:value="rewriteStyle" class="full-width">
                <a-select-option v-for="item in rewriteOptions" :key="item.id" :value="item.name">
                  {{ item.name }}
                </a-select-option>
              </a-select>
            </div>
            <div>
              <label class="field-label">文案改写 API</label>
              <a-select v-model:value="openLlmProfileId" class="full-width" @change="persistOpenLlmProfile">
                <a-select-option value="">请选择文案 API</a-select-option>
                <a-select-option v-for="item in openLlmProfiles" :key="item.id" :value="item.id">
                  {{ item.name }} · {{ item.model_id || 'default' }}
                </a-select-option>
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
        <article data-workflow-step="3" class="module-card voice-card" :class="{'step-active': currentStep === 3, 'step-done': currentStep > 3}">
          <ModuleHeader :step="3" title="声音设置" :icon="SoundOutlined">
            <button class="text-link" @click="goVoiceClone">上传声音</button>
          </ModuleHeader>

          <div class="status-pill" :class="{ ready: selectedVoiceUsesApi }">
            {{ voiceStatusText }}
          </div>

          <label class="field-label">选择声音</label>
          <div class="select-with-icon">
              <a-select
                v-model:value="voiceId"
                class="full-width"
                popup-class-name="voice-select-dropdown"
                @dropdown-visible-change="voiceMenuOpen = $event"
              >
                <a-select-option v-for="voice in voices" :key="voice.id" :value="voice.id">
                {{ voice.name }}<template v-if="voice.scene"> · {{ voice.scene }}</template>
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
            <!-- macOS 原生 audio controls 会盖住 DOM popup；选声音时暂时卸载它。 -->
            <audio v-if="ttsAudio && !voiceMenuOpen" :src="mediaSrc(ttsAudio)" controls />
          </div>
        </article>

        <article data-workflow-step="4" class="module-card human-card" :class="{'step-active': currentStep === 4, 'step-done': currentStep > 4}">
          <ModuleHeader :step="4" title="口播形象" :icon="UserOutlined">
            <button class="text-link" @click="goDigitalHuman">数字人设置</button>
          </ModuleHeader>

          <div class="visual-mode-grid">
            <button
              class="visual-mode"
              :class="{ active: visualMode === 'heygen' }"
              @click="setHeygenMode"
            >
              <RobotOutlined />
              <strong>HeyGen 数字人</strong>
              <span>推荐 · BYOK 商业主线</span>
            </button>
            <button
              class="visual-mode"
              :class="{ active: visualMode === 'open_avatar' }"
              @click="setOpenAvatarMode"
            >
              <ApiOutlined />
              <strong>开放数字人</strong>
              <span>本机/局域网模型</span>
            </button>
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
              :class="{ active: visualMode === 'none' }"
              @click="setNoPersonMode"
            >
              <PictureOutlined />
              <strong>无人物</strong>
              <span>素材混剪字幕</span>
            </button>
            <button
              class="visual-mode"
              :class="{ active: visualMode === 'photo' }"
              @click="visualMode = 'photo'"
            >
              <UserOutlined />
              <strong>实验引擎</strong>
              <span>LongCat/SadTalker</span>
            </button>
          </div>

          <template v-if="visualMode === 'heygen'">
            <a-alert
              v-if="heygenWebsiteConnected"
              type="success"
              show-icon
              style="margin-bottom:8px"
              message="HeyGen 网页账号已连接"
              description="将使用本机 OAuth 会话提交并生成数字人视频。"
            />
            <a-alert
              v-else-if="heygenConfigured"
              type="warning"
              show-icon
              style="margin-bottom:8px"
              message="HeyGen 网页账号未连接"
              :description="`检测到历史 API Key（${heygenKeyMasked}），但它不等于网页 OAuth 登录。请先连接网页账号。`"
            />
            <a-alert
              v-else
              type="warning"
              show-icon
              style="margin-bottom:8px"
              message="HeyGen 网页账号未连接"
              description="请先在数字人页面完成 HeyGen 网页 OAuth 登录。"
            />
            <label class="field-label">选一个 HeyGen 数字人</label>
            <a-select
              v-if="heygenProfiles.length"
              v-model:value="heygenProfileId"
              class="full-width"
              :options="heygenProfileOptions"
            />
            <a-empty
              v-else
              style="margin:12px 0"
              :description="`还没有保存的 HeyGen 数字人，${heygenConfigured ? '去数字人页配置' : '先去数字人页填写 Key 和 Avatar/Voice'}`"
            />
            <a-space style="margin-top:8px;width:100%" wrap>
              <a-button v-if="!heygenWebsiteConnected" type="primary" @click="goDigitalHuman">连接 HeyGen 网页账号</a-button>
              <a-button @click="refreshHeygenProfiles">刷新列表</a-button>
            </a-space>
          </template>

          <template v-else-if="visualMode === 'open_avatar'">
            <label class="field-label">选择数字人 API</label>
            <a-select
              v-if="openAvatarProfiles.length"
              v-model:value="openAvatarProfileId"
              class="full-width"
              :options="openAvatarProfileOptions"
            />
            <a-empty v-else style="margin:12px 0" description="还没有配置数字人 API" />
            <a-space style="margin-top:8px;width:100%" wrap>
              <a-button type="primary" @click="goOpenProviders">配置 API</a-button>
              <a-button @click="refreshOpenAvatarProfiles">刷新列表</a-button>
            </a-space>
          </template>

          <template v-else-if="visualMode === 'video'">
            <label class="field-label">真人口播视频</label>
            <div class="joined-control mini">
              <a-input :value="avatarVideo || '选择本地视频，作为剪辑主画面'" readonly />
              <a-button @click="pickVideoSource"><FolderOpenOutlined /></a-button>
            </div>
          </template>

          <template v-else-if="visualMode === 'photo'">
            <a-collapse style="margin-top:8px">
              <a-collapse-panel header="实验引擎（高级，自测用）">
                <label class="field-label">照片驱动方案</label>
                <a-select v-model:value="humanVersion" class="full-width">
                  <a-select-option value="高清基础版V2">高清基础版V2（实验）</a-select-option>
                  <a-select-option value="SadTalker">SadTalker（实验）</a-select-option>
                  <a-select-option value="InfiniteTalk">InfiniteTalk（实验）</a-select-option>
                </a-select>
                <p style="color:#f59e0b;font-size:11px;margin-top:6px">
                  实验引擎不保证可用、不计入 HeyGen 商业主线，失败不会自动切换到 HeyGen。
                </p>
              </a-collapse-panel>
            </a-collapse>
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
            <video v-if="avatarVideo" :src="mediaSrc(avatarVideo)" controls />
            <component v-else :is="visualPreviewIcon" />
            <strong>{{ visualPreviewTitle }}</strong>
            <span>{{ visualPreviewDesc }}</span>
          </div>
          <a-button
            v-if="avatarVideo"
            type="primary"
            block
            class="primary-gradient enter-caption-btn"
            :loading="asrRunning"
            @click="enterCaptionStage"
          >
            <EditOutlined /> 进入第 5 步并生成字幕
          </a-button>
        </article>
      </div>

      <div class="right-stack">
        <article data-workflow-step="5" class="module-card edit-card" :class="{'step-active': currentStep === 5, 'step-done': currentStep > 5}">
          <ModuleHeader :step="5" title="视频剪辑" :icon="ExperimentOutlined" />

          <div class="edit-layout">
            <div class="edit-form">
              <label class="field-label">视频源</label>
              <div class="joined-control mini">
                <a-input :value="videoSourceLabel" readonly />
                <a-button @click="pickVideoSource"><FolderOpenOutlined /></a-button>
              </div>

              <label class="field-label">自动字幕（按第 2 步文案校对）</label>
              <div class="toggle-row">
                <a-checkbox v-model:checked="subtitleEnabled">生成并叠加字幕</a-checkbox>
              </div>

              <div class="three-cols">
                <div>
                  <label class="field-label">混剪素材</label>
                  <a-select v-model:value="mixMaterial" class="full-width">
                    <a-select-option value="none">不混剪</a-select-option>
                    <a-select-option value="auto">自动混剪</a-select-option>
                  </a-select>
                </div>
                <div>
                  <label class="field-label">视频背景</label>
                  <a-select v-model:value="backgroundId" class="full-width">
                    <a-select-option value="blur">视频背景模糊</a-select-option>
                    <a-select-option v-for="bg in backgroundList" :key="bg.id" :value="bg.id">
                      {{ bg.name }}<template v-if="bg.type"> · {{ bg.type }}</template>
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
                  <label class="field-label">字幕样式</label>
                  <a-select v-model:value="subtitleStyleId" class="full-width">
                    <a-select-option v-for="style in subtitleStyles" :key="style.id" :value="style.id">
                      {{ style.name }}
                    </a-select-option>
                  </a-select>
                </div>
              </div>

              <label class="field-label">静音片段处理</label>
              <a-checkbox v-model:checked="autoCut">自动剪除静音片段</a-checkbox>

              <div class="action-row bottom-actions">
                <a-button @click="autoGenerateSubtitles"><EditOutlined /> 编辑字幕</a-button>
                <a-button
                  type="primary"
                  class="primary-gradient"
                  :loading="composing"
                  :disabled="composeBlocked"
                  @click="composeVideo"
                >
                  <PlayCircleOutlined /> 预览视频
                </a-button>
              </div>
              <div v-if="composeBlocked" class="compose-blocked-tip">
                请先在第 4 步生成数字人视频，再进行合成。
              </div>
            </div>

            <div class="video-preview">
              <video v-if="finalVideo" :src="mediaSrc(finalVideo)" controls />
              <div v-else class="video-empty">
                <VideoCameraOutlined />
                <strong>预览视频画面</strong>
                <span>生成后视频将在此处预览播放</span>
              </div>
            </div>
          </div>
        </article>

        <div class="bottom-grid">
          <article data-workflow-step="6" class="module-card export-card" :class="{'step-active': currentStep === 6, 'step-done': currentStep > 6}">
            <ModuleHeader :step="6" title="视频导出（用于发布）" :icon="FileDoneOutlined" />

            <label class="field-label">发布标题</label>
            <div class="joined-control mini">
              <a-input v-model:value="titleH1" placeholder="输入发布标题" />
              <a-button :loading="publishCopyGenerating" @click="generatePublishCopy">生成发布文案</a-button>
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

            <label class="field-label">介绍文案</label>
            <a-textarea v-model:value="description" :rows="2" :maxlength="300" placeholder="输入视频介绍文案..." />
            <div class="desc-counter">{{ description.length }}/300</div>

            <label class="field-label">话题</label>
            <a-input v-model:value="publishTopics" placeholder="#企业AI #AI落地 #口播视频" />
          </article>

          <article data-workflow-step="7" class="module-card publish-card" :class="{'step-active': currentStep === 7, 'step-done': currentStep >= 7}">
            <ModuleHeader :step="7" title="成片交付" :icon="CloudUploadOutlined" />

            <div class="two-cols">
              <div>
                <label class="field-label">视频地址</label>
                <div class="joined-control mini">
                  <a-input :value="finalVideo || '尚未生成成片'" readonly />
                  <a-button @click="openVideo" :disabled="!finalVideo"><FolderOpenOutlined /></a-button>
                  <a-button @click="copyFinalPath" :disabled="!finalVideo"><CopyOutlined /></a-button>
                </div>
              </div>
              <div>
                <label class="field-label">本地任务</label>
                <a-input :value="workflow.avatar_task_id || '尚未提交'" readonly />
                <label class="field-label">Provider 任务</label>
                <a-input :value="workflow.avatar_provider_job_id || '尚未生成'" readonly />
              </div>
            </div>

            <label class="field-label">发布</label>
            <div class="publish-options">
              <a-button
                type="primary"
                class="primary-gradient publish-button"
                :loading="publishing"
                :disabled="!finalVideo"
                @click="publishToDouyin"
              >
                <CloudUploadOutlined /> 一键发布到抖音
              </a-button>
              <a-button @click="openVideo" :disabled="!finalVideo">▶️ 播放/打开</a-button>
              <a-button @click="copyFinalPath" :disabled="!finalVideo">复制路径</a-button>
              <a-button @click="copyTaskId" :disabled="!workflow.avatar_task_id">复制 task_id</a-button>
              <a-tag color="blue">首次需在抖音创作中心登录确认</a-tag>
            </div>
          </article>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, defineComponent, h, nextTick, watch } from 'vue'
import { useRouter } from 'vue-router'
import { message } from 'ant-design-vue'
import voicesManifest from '../../resources/voices/manifest.json'
import scriptsManifest from '../../resources/scripts-templates/manifest.json'
import backgroundsManifest from '../../resources/backgrounds/manifest.json'
import subtitleManifest from '../../resources/subtitle-styles/manifest.json'
import {
  ApiOutlined,
  CloudSyncOutlined,
  CloudUploadOutlined,
  CopyOutlined,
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
  RobotOutlined,
  SoundOutlined,
  ThunderboltOutlined,
  UserOutlined,
  VideoCameraOutlined
} from '@ant-design/icons-vue'
import { call, queueSubmit, queueStatus } from '../services/backendClient.js'
import {
  STATES, getInitialState, transition,
  saveWorkflow, loadWorkflow,
  hasActiveAvatarTask, resumePlan, runPipeline,
} from '../services/workflowState.js'

const router = useRouter()

// R1: 环境变量 VITE_FAKE_E2E=1 开启测试模式(见任务书 §7.1)
const isFakeE2E = import.meta.env.VITE_FAKE_E2E === '1'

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
const publishTopics = ref('')
const publishCopyGenerating = ref(false)
const publishing = ref(false)

// R1-D: workflowState 真实接入,持久化到 localStorage
const workflow = ref(loadWorkflow() || getInitialState())

// 自动/手动模式 + 步骤追踪
const mode = ref('manual')  // 'manual' | 'auto'
const currentStep = ref(0)  // 0=未开始, 1-7 步骤
const stepRefs = ref({})

// 把 workflow 状态变化同步到 localStorage
watch(workflow, (val) => saveWorkflow(val), { deep: true })

function syncWorkflow(patch) {
  workflow.value = { ...workflow.value, ...patch, updated_at: new Date().toISOString() }
}

function setMode(m) {
  mode.value = m
  if (m === 'manual') {
    message.info('手动模式：每步需手动点按钮')
  } else if (m === 'auto') {
    message.success('自动模式：点开始后按状态机真实推进')
    runAutoPipeline()
  }
}

function scrollToStep(n, { smooth = true } = {}) {
  if (n < 1 || n > 7) return
  currentStep.value = n
  nextTick(() => {
    const card = document.querySelector(`[data-workflow-step="${n}"]`)
    if (card) {
      card.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: 'start' })
    }
  })
}

function smartScrollToNextPending() {
  let next = 1
  if (sourceText.value) next = 2
  if (scriptText.value && scriptText.value !== sourceText.value) next = 3
  if (ttsAudio.value) next = 4
  if (workflow.value.avatar_video_path) next = 5
  if (finalVideo.value) next = 6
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
const openLlmProfileId = ref('')
const openLlmProfiles = ref([])

const rewriteOptions = ref([
  { id: 'general', name: '通用口播脚本' },
  { id: 'knowledge', name: '知识科普' },
  { id: 'marketing', name: '营销带货' },
  { id: 'story', name: '情感故事' }
])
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
const voiceMenuOpen = ref(false)

const selectedVoice = computed(() =>
  voices.value.find(item => item.id === voiceId.value) || null
)
const selectedVoiceUsesApi = computed(() =>
  /^(api_|open_voice:)/.test(String(voiceId.value || ''))
)
const voiceStatusText = computed(() => {
  if (selectedVoiceUsesApi.value) return `已选择 API 音色：${selectedVoice.value?.name || '自定义声音'}`
  if (voices.value.length) return `已加载 ${voices.value.length} 个声音；预设音色需另行配置 MiniMax Key`
  return '尚未加载声音，请在“上传声音”或“API 配置”中添加'
})

const digitalHumans = ref([])
const visualMode = ref('heygen')
const avatarVideo = ref(null)
const humanVersion = ref('高清基础版V2')
const humanGenerating = ref(false)
const heygenProfileId = ref('')
const heygenProfiles = ref([])
const heygenConfigured = ref(false)
const heygenWebsiteConnected = ref(false)
const heygenKeyMasked = ref('')
const heygenSubmitting = ref(false)
const heygenLastTaskId = ref('')
const openAvatarProfileId = ref('')
const openAvatarProfiles = ref([])
const avatarProviderJobId = ref(workflow.value.avatar_provider_job_id || '')

const subtitleEnabled = ref(true)
const mixMaterial = ref('none')
const bgmList = ref([])
const bgmFile = ref(null)
const backgroundList = ref([])
// R2-fix1 §1.8: 默认背景改为纯色,避免选到不存在的 bg_office_modern
// loadBuiltInResources / applyBuiltInResourceFallbacks 会在加载后用第一个
// 实际可选的纯色或 exists=true 项覆盖
const backgroundId = ref('__inline_pure_black')
const subtitleStyles = ref([])
const subtitleStyleId = ref('style_keji_yellow')
const bgmEnabled = ref(true)
const bgmVol = ref(0.3)
const voiceVol = ref(1)
const autoCut = ref(false)
const subtitles = ref([])
const subtitleSource = ref('')
const asrRunning = ref(false)
const composing = ref(false)
const finalVideo = ref('')

const coverTemplate = ref('默认截图（前5秒）')
const draftAddress = ref('')
const directPublish = ref(false)
const timedPublish = ref(true)
const closeAfterPublish = ref(false)

const visualActionLabel = computed(() => {
  if (visualMode.value === 'heygen') return heygenProfileId.value ? '用这个 HeyGen 数字人提交' : '选择数字人或去配置'
  if (visualMode.value === 'open_avatar') return openAvatarProfileId.value ? '用这个开放数字人提交' : '选择数字人或去配置'
  if (visualMode.value === 'video') return avatarVideo.value ? '已选择视频' : '选择视频'
  if (visualMode.value === 'photo') return '去生成照片口播'
  return '使用无人物模式'
})

const visualActionIcon = computed(() => {
  if (visualMode.value === 'heygen') return RobotOutlined
  if (visualMode.value === 'open_avatar') return ApiOutlined
  if (visualMode.value === 'video') return FolderOpenOutlined
  if (visualMode.value === 'photo') return UserOutlined
  return PictureOutlined
})

const visualPreviewIcon = computed(() => {
  if (visualMode.value === 'heygen') return RobotOutlined
  if (visualMode.value === 'open_avatar') return ApiOutlined
  if (visualMode.value === 'video') return VideoCameraOutlined
  if (visualMode.value === 'photo') return UserOutlined
  return PictureOutlined
})

const visualPreviewTitle = computed(() => {
  if (visualMode.value === 'heygen') {
    if (!heygenConfigured.value) return '需要先配置 HeyGen'
    const p = heygenProfiles.value.find(item => item.id === heygenProfileId.value)
    return p ? `HeyGen 数字人「${p.name}」` : '选择已保存的 HeyGen 数字人'
  }
  if (visualMode.value === 'open_avatar') {
    const p = openAvatarProfiles.value.find(item => item.id === openAvatarProfileId.value)
    return p ? `开放数字人「${p.name}」` : '选择已保存的开放数字人'
  }
  if (visualMode.value === 'video') return avatarVideo.value ? '已选择真人口播视频' : '等待选择真人视频'
  if (visualMode.value === 'photo') return '实验引擎在独立页面生成'
  return '无人物混剪模式'
})

const visualPreviewDesc = computed(() => {
  if (visualMode.value === 'heygen') {
    if (!heygenConfigured.value) return '点上方按钮去数字人页面配置 HeyGen API Key 和 Avatar/Voice'
    const p = heygenProfiles.value.find(item => item.id === heygenProfileId.value)
    return p ? `Avatar=${p.avatar_id.slice(0, 12)}… · Voice=${p.voice_id ? p.voice_id.slice(0, 12) : '默认'}…` : '请选一个 HeyGen 数字人再提交'
  }
  if (visualMode.value === 'open_avatar') {
    const p = openAvatarProfiles.value.find(item => item.id === openAvatarProfileId.value)
    return p ? `avatar=${p.avatar_id || '-'} · ${p.base_url}` : '先到“API 配置”页填写数字人 API 地址'
  }
  if (visualMode.value === 'video') return avatarVideo.value ? avatarVideo.value.split('/').pop() : '推荐使用已录制真人口播素材'
  if (visualMode.value === 'photo') return `${humanVersion.value}，生成后可作为剪辑视频源`
  return '用配音、字幕、背景和素材完成视频'
})

const heygenProfileOptions = computed(() =>
  heygenProfiles.value.map(p => ({
    value: p.id,
    label: `${p.name} · ${p.avatar_id.slice(0, 12)}…`,
  }))
)
const openAvatarProfileOptions = computed(() =>
  openAvatarProfiles.value.map(p => ({ value: p.id, label: `${p.name} · ${p.avatar_id || '-'}` }))
)

const videoSourceLabel = computed(() => {
  if (avatarVideo.value) return avatarVideo.value
  if (visualMode.value === 'photo') return '照片驱动视频生成后将作为视频源'
  if (visualMode.value === 'none') return '无人物模式：使用背景素材和字幕生成'
  return '请选择真人口播视频'
})

const selectedBackground = computed(() =>
  backgroundList.value.find(item => item.id === backgroundId.value) || null
)

const selectedSubtitleStyle = computed(() =>
  subtitleStyles.value.find(item => item.id === subtitleStyleId.value) || null
)
const composeBlocked = computed(() => ['heygen', 'open_avatar'].includes(visualMode.value) && !avatarVideo.value)

onMounted(async () => {
  // R1-D: 恢复已持久化的 workflow state
  await resumeFromStorage()
  await Promise.all([
    loadBuiltInResources(),
    loadVoices(),
    loadDigitalHumans(),
    loadBgmResources(),
    loadRecentDraft(),
    refreshOpenLlmProfiles(),
    refreshHeygenProfiles(),
    refreshOpenAvatarProfiles(),
  ])
  const configuredVoice = voices.value.find(item => /^(api_|open_voice:)/.test(String(item.id || '')))
  if (configuredVoice && !/^(api_|open_voice:)/.test(String(voiceId.value || ''))) {
    voiceId.value = configuredVoice.id
  }
})

onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer)
})

async function loadBuiltInResources() {
  try {
    const [voiceRes, scriptRes, bgRes, subtitleRes] = window.api?.resources?.list
      ? await Promise.all([
          window.api.resources.list('voices'),
          window.api.resources.list('scripts-templates'),
          window.api.resources.list('backgrounds'),
          window.api.resources.list('subtitle-styles')
        ])
      : [
          { items: voicesManifest.voices || [] },
          { items: scriptsManifest.templates || [] },
          { items: backgroundsManifest.backgrounds || [] },
          { items: subtitleManifest.styles || [] }
        ]
    const builtInVoices = (voiceRes.items || []).map(item => ({
      id: item.voice_id || item.id,
      name: item.name,
      type: 'builtin',
      scene: item.scenes?.[0] || item.tags?.[0] || '',
      default_speed: item.default_speed,
      default_emotion: item.default_emotion
    }))
    if (builtInVoices.length) {
      voices.value = mergeVoices(builtInVoices, voices.value)
      if (!voices.value.some(v => v.id === voiceId.value)) voiceId.value = voices.value[0].id
    }
    if (scriptRes.items?.length) {
      rewriteOptions.value = [
        { id: 'general', name: '通用口播脚本' },
        ...scriptRes.items.map(item => ({ id: item.id, name: item.name }))
      ]
    }
    // R2-fix1 §1.8(P1-1): 背景列表过滤掉 exists=false 的文件型背景,只保留:
    //   - type === 'color' 的纯色项(无须文件)
    //   - file 存在 (exists === true) 的文件项
    // 默认背景也只能在过滤后的可选列表里挑
    if (bgRes.items?.length) {
      const filteredBgs = (bgRes.items || []).filter(item => {
        if (item.type === 'color') return true
        return item.exists === true
      })
      backgroundList.value = filteredBgs
      if (backgroundList.value.length
        && !backgroundList.value.some(item => item.id === backgroundId.value)) {
        backgroundId.value = backgroundList.value[0].id
      } else if (!backgroundList.value.length) {
        // 极端情况:连纯色都没有 → 强制给个内联 fallback
        backgroundList.value = [{ id: '__inline_pure_black', name: '纯黑(默认)', type: 'color', color: '#0A0A0A' }]
        backgroundId.value = '__inline_pure_black'
      }
    }
    if (subtitleRes.items?.length) {
      subtitleStyles.value = subtitleRes.items
      if (!subtitleStyles.value.some(item => item.id === subtitleStyleId.value)) {
        subtitleStyleId.value = subtitleStyles.value[0].id
      }
    }
  } catch {
    applyBuiltInResourceFallbacks()
  }
}

function applyBuiltInResourceFallbacks() {
  voices.value = mergeVoices(
    (voicesManifest.voices || []).map(item => ({
      id: item.voice_id || item.id,
      name: item.name,
      type: 'builtin',
      scene: item.scenes?.[0] || item.tags?.[0] || '',
      default_speed: item.default_speed,
      default_emotion: item.default_emotion
    })),
    voices.value
  )
  if (!voices.value.some(item => item.id === voiceId.value) && voices.value[0]) {
    voiceId.value = voices.value[0].id
  }
  rewriteOptions.value = [
    { id: 'general', name: '通用口播脚本' },
    ...(scriptsManifest.templates || []).map(item => ({ id: item.id, name: item.name }))
  ]
  // R2-fix1 §1.8: 浏览器 fallback 路径下,根据 item.file 在 dev 端判断 exists
  const allBgs = backgroundsManifest.backgrounds || []
  backgroundList.value = allBgs.filter(item => {
    if (item.type === 'color') return true
    if (!item.file) return false
    // dev fallback:用 fetch 头试探资源是否真存在(Renderer 不可 fs.existsSync)
    return true  // dev 端由 server 端 /health 已知;这里假定文件齐全
  })
  if (!backgroundList.value.some(item => item.id === backgroundId.value) && backgroundList.value[0]) {
    backgroundId.value = backgroundList.value[0].id
  }
  subtitleStyles.value = subtitleManifest.styles || []
  if (!subtitleStyles.value.some(item => item.id === subtitleStyleId.value) && subtitleStyles.value[0]) {
    subtitleStyleId.value = subtitleStyles.value[0].id
  }
}

function mergeVoices(primary, secondary) {
  const seen = new Set()
  return [...primary, ...secondary].filter(item => {
    if (!item?.id || seen.has(item.id)) return false
    seen.add(item.id)
    return true
  })
}

async function loadVoices() {
  try {
    // R1-C: 统一走 backendClient.call,不再有 callPythonModule
    const resp = await call('voiceCloneModule', 'listVoices', {})
    const list = Array.isArray(resp?.voices) ? resp.voices
      : Array.isArray(resp?.data?.voices) ? resp.data.voices
      : Array.isArray(resp) ? resp
      : []
    if (list.length) {
      voices.value = mergeVoices(voices.value, list)
      const configuredVoice = voices.value.find(item => /^(api_|open_voice:)/.test(String(item.id || '')))
      if (configuredVoice && !/^(api_|open_voice:)/.test(String(voiceId.value || ''))) {
        // 内置预设不会继承自定义 API 音色的密钥，优先选用户已保存的可调用音色。
        voiceId.value = configuredVoice.id
      } else if (!voices.value.some(v => v.id === voiceId.value) && voices.value[0]) {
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
    if (!window.api?.videoComposition?.getBgmResources) return
    const bgm = await window.api.videoComposition.getBgmResources()
    if (!bgm) return
    bgmList.value = Object.entries(bgm).flatMap(([category, files]) =>
      files.map(file => ({ name: `[${category}] ${file.name}`, path: file.path }))
    )
  } catch {}
}

async function loadRecentDraft() {
  try {
    if (!window.api?.db?.search) return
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

  if (!looksLikeShareUrl(rawInput)) {
    message.warning(
      '输入里没有识别到视频链接（需要包含 https:// 或 v.douyin.com/...）。' +
      '请粘贴抖音/视频号「复制链接」得到的分享文本，或直接用下方「上传视频提取」。'
    )
    return
  }
  if (!window.api?.videoParser) {
    parsing.value = true
    try {
      // R1-C: 走统一 backendClient.call
      const data = await call('videoParserModule', 'parseAndExtract', { share_url: rawInput })
      const text = getTranscriptText(data)
      if (text) {
        applyTranscriptResult(data, text)
      } else {
        handleNoTranscript(data)
      }
    } catch (error) {
      message.error(`提取失败：${String(error.message || error).slice(0, 180)}`, 8)
      handleNoTranscript({ error: error.message || String(error) })
    } finally {
      parsing.value = false
    }
    return
  }

  parsing.value = true
  try {
    const result = await window.api.videoParser.parseAndExtract(rawInput)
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
      const reason = result.data?.error_reason || result.error_reason || result.data?.error || result.error || '未知错误'
      message.error('提取失败：' + reason + '。可改用「上传视频提取」跑 ASR。')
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

// 早期检测：输入里没有 URL 模式（抖音短链 / 完整 https://）时，立刻友好提示，
// 避免把无关文本直接丢给后端然后等 API 失败。
function looksLikeShareUrl(input) {
  if (!input) return false
  if (/https?:\/\/[^\s，。"'<>]+/i.test(input)) return true
  // 抖音/视频号常见短链
  if (/v\.douyin\.com\/[A-Za-z0-9]+/i.test(input)) return true
  if (/bilibili\.com\/[A-Za-z0-9]+/i.test(input)) return true
  if (/mp\.weixin\.qq\.com\//i.test(input)) return true
  return false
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
  // R1-D: workflow 状态机记录 transcript_ready
  syncWorkflow({ state: STATES.TRANSCRIPT_READY, source_text: text })
  if (!titleH1.value) titleH1.value = data?.title || text.slice(0, 20)
  if (data?.fallback_from_share_text) {
    if (data.warning_detail) console.warn('[video-parser] fallback detail:', data.warning_detail)
    message.warning(data.user_warning || data.warning || '没有拿到视频逐字稿，已先提取分享口令里的原文案。', 5)
  } else {
    const engine = data?.transcript?.engine || data?.engine || ''
    const duration = data?.transcript?.duration || data?.duration || ''
    const suffix = [engine, duration ? `${duration}s` : ''].filter(Boolean).join(' · ')
    message.success(`逐字稿提取完成${suffix ? `：${suffix}` : ''}`)
  }
  maybeAdvance(1)
}

function handleNoTranscript(data = {}) {
  sourceText.value = ''
  if (!titleH1.value && data.title && data.video_url) titleH1.value = data.title
  const reason = data.error_reason || data.error
  const detail = reason ? `原因：${String(reason).slice(0, 120)}` : ''
  const msg = data.video_url
    ? `已解析到视频链接，但没有拿到可用逐字稿。${detail || '可上传本地视频提取。'}`
    : `没有解析到有效视频链接。${detail || '请粘贴包含 https://v.douyin.com/ 的分享链接，或上传本地视频。'}`
  message.warning(msg, 6)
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
    // R1-C: 走统一 backendClient.call
    const data = await call('videoParserModule', 'transcribe_file', { file_path: filePath })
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

async function getWorkTempDir() {
  if (window.api?.file?.getTempDir) return window.api.file.getTempDir()
  // Browser fallback:Python /media 端点只能预览,落盘走 /tmp
  return '/tmp/qingyu-clone'
}

async function ensureDir(dirPath) {
  if (window.api?.file?.mkdir) await window.api.file.mkdir(dirPath)
  else if (typeof require === 'undefined') {
    // 浏览器下 mkdir 由 server.py 端点代理;此处先记日志,真正写入是 ffmpeg 端做
    try { localStorage.setItem('qingyu_last_workdir', String(dirPath)) } catch {}
  }
}

async function joinWorkPath(dirPath, fileName) {
  if (window.api?.path?.join) return window.api.path.join(dirPath, fileName)
  return `${String(dirPath).replace(/\/+$/, '')}/${fileName}`
}

function mediaSrc(filePath) {
  if (!filePath) return ''
  if (window.api?.file) return `file://${filePath}`
  return `http://127.0.0.1:15888/media?path=${encodeURIComponent(filePath)}`
}

async function rewriteScript() {
  const base = sourceText.value || scriptText.value
  if (!base.trim()) {
    message.warning('请先提取或输入文案')
    return
  }
  rewriting.value = true
  try {
    let resultText = ''
    if (isFakeE2E) {
      // R1-E: Fake 模式走 fakePipelineModule,不调真实 LLM
      const r = await call('fakePipelineModule', 'rewrite_text', { text: base })
      resultText = r.rewritten || ''
    } else {
      // 真实模式：只走用户选择的开放文案 API。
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
      resultText = await generateTextWithApi(prompt)
    }
    scriptText.value = resultText
    syncWorkflow({
      state: STATES.SCRIPT_READY,
      source_text: base,
      script_text: resultText,
    })
    message.success(isFakeE2E ? 'Fake 改写完成' : '文案改写完成')
    maybeAdvance(2)
  } catch (error) {
    syncWorkflow({ state: STATES.FAILED, last_error: String(error.message || error) })
    message.error('改写失败: ' + (error.message || '未知错误'))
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
    let title = ''
    if (isFakeE2E) {
      title = `【Fake】${base.slice(0, 16)}`
    } else {
      const prompt = `基于下面短视频文案生成一个吸引人的中文标题，12字以内，只输出标题。\n\n${base}`
      title = (await generateTextWithApi(prompt)).replace(/[「」"']/g, '').trim().slice(0, 24)
    }
    titleH1.value = title
    message.success('标题生成完成')
  } catch (error) {
    message.error('标题生成失败: ' + (error.message || '未知错误'))
  } finally {
    titleGenerating.value = false
  }
}

function normalizeTopics(value) {
  const raw = String(value || '').trim()
  if (!raw) return ''
  return raw.split(/[\s,，]+/).filter(Boolean).map(topic => {
    const clean = topic.replace(/^#+/, '').replace(/[#!！]/g, '').trim()
    return clean ? `#${clean}` : ''
  }).filter(Boolean).slice(0, 5).join(' ')
}

function parsePublishCopy(raw, base) {
  const text = String(raw || '').trim()
  const jsonText = text.replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '')
  try {
    const result = JSON.parse(jsonText)
    return {
      title: String(result.title || '').trim(),
      description: String(result.description || '').trim(),
      topics: normalizeTopics(Array.isArray(result.topics) ? result.topics.join(' ') : result.topics),
    }
  } catch {
    return {
      title: text.split(/\n/)[0].replace(/^标题[：:]/, '').trim().slice(0, 24),
      description: base.slice(0, 100).trim(),
      topics: '#口播视频 #短视频创作',
    }
  }
}

async function generatePublishCopy() {
  const base = scriptText.value || sourceText.value
  if (!base.trim()) {
    message.warning('请先准备第 2 步口播文案')
    return
  }
  publishCopyGenerating.value = true
  try {
    let result
    if (isFakeE2E) {
      result = {
        title: `【Fake】${base.slice(0, 16)}`,
        description: base.slice(0, 80),
        topics: '#口播视频 #AI创作',
      }
    } else {
      const prompt = `基于下列中文短视频口播稿，生成可直接发布到抖音的发布信息。\n只返回 JSON，不要 markdown：{"title":"不超过20字","description":"80到140字，口语化介绍，不复述整篇","topics":["话题1","话题2","话题3"]}\n话题不要带#，3到5个。\n\n口播稿：\n${base}`
      result = parsePublishCopy(await generateTextWithApi(prompt), base)
    }
    titleH1.value = result.title || titleH1.value || base.slice(0, 20)
    description.value = String(result.description || base.slice(0, 100)).slice(0, 300)
    publishTopics.value = normalizeTopics(result.topics || publishTopics.value || '#口播视频 #短视频创作')
    message.success('已生成标题、介绍文案和话题')
  } catch (error) {
    message.error('发布文案生成失败: ' + (error.message || '未知错误'))
  } finally {
    publishCopyGenerating.value = false
  }
}

async function runTTS() {
  if (!scriptText.value.trim()) {
    message.warning('请先准备改写文案')
    return
  }
  if (!isFakeE2E && !/^(api_|open_voice:)/.test(String(voiceId.value || ''))) {
    message.warning('当前是内置预设音色，未绑定可用 API Key。请在下拉框选择已保存的 API 音色。')
    return
  }
  ttsRunning.value = true
  try {
    let data
    if (isFakeE2E) {
      // R1-E: Fake TTS 用 ffmpeg sine wave,确保 ffprobe 可读
      const outDir = '/tmp/qingyu-clone/fake_audio'
      const r = await call('fakePipelineModule', 'synthesize_audio', {
        text: scriptText.value,
        output_dir: outDir,
      })
      data = { output_path: r.output_path, duration: r.duration }
    } else {
      const outDir = await getWorkTempDir()
      await ensureDir(outDir)
      const outPath = await joinWorkPath(outDir, `studio_tts_${Date.now()}.mp3`)
      data = await call('voiceCloneModule', 'soundClone', {
        text: scriptText.value,
        voice_id: voiceId.value,
        output_path: outPath,
        speed: ttsSpeed.value,
        model: 'speech-02-turbo',
        emotion: ttsEmotion.value || '',
      })
    }
    if (data.output_path) {
      ttsAudio.value = data.output_path
      ttsDuration.value = Math.round(data.duration || 0)
      try {
        localStorage.setItem('qingyu_last_tts', JSON.stringify({
          path: data.output_path,
          duration: ttsDuration.value,
          text: scriptText.value.slice(0, 100),
          voice_id: voiceId.value,
          speed: ttsSpeed.value,
          created_at: Date.now(),
        }))
      } catch {}
      syncWorkflow({
        state: STATES.AUDIO_READY,
        audio_path: data.output_path,
        audio_duration: ttsDuration.value,
      })
      message.success(`声音生成完成 ${ttsDuration.value || ''}秒`)
      maybeAdvance(3)
    } else {
      throw new Error('返回里没有音频路径')
    }
  } catch (error) {
    syncWorkflow({ state: STATES.FAILED, last_error: String(error.message || error) })
    message.error('声音生成失败: ' + (error.message || '未知错误'))
  } finally {
    ttsRunning.value = false
  }
}

async function autoGenerateSubtitles() {
  const speechFile = getComposeAudioFile()
  if (!speechFile) {
    message.warning('请先准备配音或数字人视频，再按真实音频提取字幕')
    return false
  }
  asrRunning.value = true
  try {
    const data = await call('videoParserModule', 'transcribe_subtitles_file', { file_path: speechFile, context: scriptText.value.slice(0, 500) })
    const timed = subtitlesFromAsrSegments(data?.segments || [])
    if (!timed.length) throw new Error('未获得带时间戳的字幕')
    const referenceScript = scriptText.value.trim()
    subtitles.value = referenceScript ? alignScriptToSubtitleTiming(timed, referenceScript) : timed
    subtitleSource.value = speechFile
    // 字幕内容变化后，旧成片必定过期，不能继续显示为当前结果。
    finalVideo.value = ''
    message.success(referenceScript
      ? `已按第 2 步文案校对生成 ${timed.length} 条字幕，请重新预览视频`
      : `已按真实配音生成 ${timed.length} 条字幕`)
    return true
  } catch (error) {
    message.error(`字幕提取失败：${error.message || '本地 ASR 未返回时间轴'}`)
    return false
  } finally {
    asrRunning.value = false
  }
}

async function enterCaptionStage() {
  if (!avatarVideo.value) {
    message.warning('请先在第 4 步生成或选择数字人视频')
    return
  }
  scrollToStep(5)
  if (subtitleEnabled.value) await autoGenerateSubtitles()
}

function getComposeAudioFile() {
  // 本地上传的真人视频使用自身原声；HeyGen 则始终使用第 3 步上传给
  // HeyGen 驱动口型的同一条音频，字幕和最终合成绝不能换音轨。
  if (visualMode.value === 'video' && avatarVideo.value) {
    return avatarVideo.value
  }
  return ttsAudio.value
}

function subtitlesFromAsrSegments(segments) {
  const words = (segments || []).flatMap(segment => segment.words || []).filter(word => word?.word && Number.isFinite(Number(word.start)) && Number.isFinite(Number(word.end)))
  if (!words.length) {
    return (segments || []).map((segment, index) => ({
      index,
      start: Number(Number(segment.start || 0).toFixed(2)),
      end: Number(Number(segment.end || 0).toFixed(2)),
      text: String(segment.text || '').trim(),
    })).filter(item => item.text && item.end > item.start)
  }

  const result = []
  let chunk = []
  const flush = () => {
    if (!chunk.length) return
    const text = chunk.map(item => String(item.word).trim()).join('').trim()
    if (text) result.push({
      index: result.length,
      start: Number(Number(chunk[0].start).toFixed(2)),
      end: Number(Number(chunk[chunk.length - 1].end).toFixed(2)),
      text,
    })
    chunk = []
  }
  for (const word of words) {
    chunk.push(word)
    const text = chunk.map(item => String(item.word).trim()).join('')
    const elapsed = Number(word.end) - Number(chunk[0].start)
    if (/[，。！？,.!?；;]$/.test(String(word.word)) || text.length >= 15 || elapsed >= 3.8) flush()
  }
  flush()
  return result.filter(item => item.end > item.start)
}

function alignScriptToSubtitleTiming(timedSubtitles, script) {
  const reference = String(script || '').replace(/\s+/g, '').trim()
  if (!reference || !timedSubtitles.length) return timedSubtitles

  let cursor = 0
  return timedSubtitles.map((item, index) => {
    const remainingSlots = timedSubtitles.length - index - 1
    const remainingChars = reference.length - cursor
    const duration = Math.max(0.1, item.end - item.start)
    const remainingDuration = timedSubtitles.slice(index).reduce(
      (sum, slot) => sum + Math.max(0.1, slot.end - slot.start), 0
    )
    const proportionalLength = Math.round(remainingChars * duration / remainingDuration)
    const maxLength = Math.max(1, remainingChars - remainingSlots)
    let take = Math.min(Math.max(1, proportionalLength), maxLength)

    // 让字幕尽量在中文标点处断开，正文仍完全来自第 2 步文案。
    if (index < timedSubtitles.length - 1) {
      const forwardEnd = Math.min(reference.length - remainingSlots, cursor + take + 6)
      const forwardBreak = reference.slice(cursor + take, forwardEnd).search(/[，。！？；：]/)
      if (forwardBreak >= 0) take += forwardBreak + 1
    }

    const text = reference.slice(cursor, cursor + take)
    cursor += take
    return { ...item, text }
  }).filter(item => item.text && item.end > item.start)
}

async function composeVideo() {
  // R1-E 硬约束:heygen/fake_heygen 必须有 avatarVideo,否则禁用
  if (visualMode.value === 'heygen' && !avatarVideo.value) {
    message.error('数字人模式下必须先生成数字人视频才能合成。请先在第 4 步提交数字人。')
    return
  }
  if (visualMode.value === 'heygen' && !ttsAudio.value) {
    message.error('请先在第 3 步生成声音。HeyGen 数字人必须由这条声音驱动。')
    return
  }
  if (visualMode.value !== 'heygen' && visualMode.value !== 'video' && !ttsAudio.value) {
    await runTTS()
    if (!ttsAudio.value) return
  }
  const speechFile = getComposeAudioFile()
  if (!speechFile) {
    message.error('没有可用于合成的音轨')
    return
  }
  if (subtitleEnabled.value && (!subtitles.value.length || subtitleSource.value !== speechFile)) {
    const ready = await autoGenerateSubtitles()
    if (!ready) return
  }
  if (visualMode.value === 'heygen') {
    message.info('已使用第 3 步声音，确保口型、音频和字幕一致')
  } else if (visualMode.value === 'video') {
    message.info('已使用上传视频原声，确保口型、音频和字幕一致')
  }
  composing.value = true
  try {
    const outDir = await getWorkTempDir()
    await ensureDir(outDir)
    const outPath = await joinWorkPath(outDir, `studio_final_${Date.now()}.mp4`)
    // R1-E: heygen/fake_heygen 必须把 avatarVideo 作为 videoFile,禁止 null 纯背景
    let videoFile = null
    if (visualMode.value === 'video') {
      videoFile = avatarVideo.value || null
    } else if (visualMode.value === 'heygen') {
      videoFile = avatarVideo.value || null  // 必须有
    } else if (visualMode.value === 'photo') {
      videoFile = null  // 照片驱动暂不在本轮范围
    }
    const composeConfig = {
      template: null,
      subtitles: subtitleEnabled.value ? toPlainSubtitles(subtitles.value) : [],
      audioFile: String(speechFile),
      videoFile: videoFile,
      bgmFile: bgmEnabled.value ? bgmFile.value : null,
      bgColor: selectedBackground.value?.type === 'color' ? selectedBackground.value.color : '#0a0a0a',
      // 第 6 步标题是发布元数据，不应永久烧录到视频画面。
      titleH1: '',
      titleH2: '',
      burnTitle: false,
      outputFile: String(outPath || ''),
      // R1-E 硬指标:720x1280
      width: 720,
      height: 1280,
      voiceVol: Number(voiceVol.value || 1),
      bgmVol: Number(bgmVol.value || 0),
      subtitleStyleId: String(subtitleStyleId.value || ''),
      subtitleStyle: selectedSubtitleStyle.value
        ? JSON.parse(JSON.stringify(selectedSubtitleStyle.value))
        : null,
      backgroundId: String(backgroundId.value || '')
    }
    const result = window.api?.videoComposition?.compose
      ? await window.api.videoComposition.compose(composeConfig)
      : await call('videoComposeModule', 'compose', composeConfig)
    const data = result || {}
    finalVideo.value = data.outputFile || data.output_file || outPath
    if (window.api?.db?.create) {
      await window.api.db.create('task', {
        id: `task_${Date.now()}`,
        title: titleH1.value || '视频合成',
        mode: 'studio',
        status: 'completed',
        pipeline_data: JSON.stringify({ outputFile: finalVideo.value })
      })
    }
    syncWorkflow({
      state: STATES.VIDEO_READY,
      final_video_path: finalVideo.value,
    })
    message.success(`视频预览生成完成：${finalVideo.value}`)
  } catch (error) {
    syncWorkflow({ state: STATES.FAILED, last_error: String(error.message || error) })
    message.error('视频生成失败: ' + (error.message || '未知错误'))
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

async function pickVideoSource() {
  const file = await window.api.file.selectFile({
    properties: ['openFile'],
    filters: [{ name: 'Video', extensions: ['mp4', 'mov', 'avi', 'mkv'] }]
  })
  if (file) {
    visualMode.value = 'video'
    avatarVideo.value = file
    // 新的视频源必须丢弃旧成片和旧字幕，避免界面把历史输出误认为当前结果。
    finalVideo.value = ''
    subtitles.value = []
    subtitleSource.value = ''
  }
}

function setNoPersonMode() {
  visualMode.value = 'none'
  avatarVideo.value = null
}

function setHeygenMode() {
  visualMode.value = 'heygen'
  if (!heygenProfiles.value.length) {
    refreshHeygenProfiles()
  }
}

function setOpenAvatarMode() {
  visualMode.value = 'open_avatar'
  if (!openAvatarProfiles.value.length) refreshOpenAvatarProfiles()
}

function persistOpenLlmProfile() {
  try { localStorage.setItem('qingyu_open_llm_profile_id', openLlmProfileId.value || '') } catch {}
}

async function refreshOpenLlmProfiles() {
  try {
    const list = await call('openProviderModule', 'list_profiles', { kind: 'llm' })
    openLlmProfiles.value = list?.profiles || []
    const saved = (() => { try { return localStorage.getItem('qingyu_open_llm_profile_id') || '' } catch { return '' } })()
    if (saved && openLlmProfiles.value.some(item => item.id === saved)) openLlmProfileId.value = saved
    else if (!openLlmProfileId.value && openLlmProfiles.value.length) openLlmProfileId.value = openLlmProfiles.value[0].id
  } catch (error) {
    console.warn('[open-llm] refresh failed', error)
  }
}

async function generateTextWithApi(prompt) {
  if (!openLlmProfileId.value) {
    throw new Error('请先到“API 配置”填写并选择文案改写 API')
  }
  const result = await call('openProviderModule', 'generate_text', {
    profile_id: openLlmProfileId.value,
    prompt,
    max_tokens: Math.min(Math.max(Number(wordLimit.value || 200) * 3, 256), 2048),
  })
  const text = String(result?.text || '').trim()
  if (!text) throw new Error('文案 API 没有返回文本')
  return text
}

async function refreshOpenAvatarProfiles() {
  try {
    const list = await call('openProviderModule', 'list_profiles', { kind: 'avatar' })
    openAvatarProfiles.value = list?.profiles || []
    if (!openAvatarProfileId.value && openAvatarProfiles.value.length) {
      openAvatarProfileId.value = openAvatarProfiles.value[0].id
    }
  } catch (error) { console.warn('[open-avatar] refresh failed', error) }
}

async function refreshHeygenProfiles() {
  try {
    const providerModule = isFakeE2E ? 'fakeHeygenModule' : 'heygenProviderModule'
    const status = await call(providerModule, 'get_status', {})
    heygenConfigured.value = !!status.configured
    heygenWebsiteConnected.value = status.connection_mode === 'oauth'
    heygenKeyMasked.value = status.api_key_masked || ''
    const list = await call(providerModule, 'list_avatar_profiles', {})
    const profiles = list?.profiles || []
    heygenProfiles.value = profiles
    if (!heygenProfileId.value && profiles.length) {
      heygenProfileId.value = profiles[0].id
    }
    if (!heygenConfigured.value && !isFakeE2E) {
      message.info('请到「数字人」页配置 HeyGen API Key 和 Avatar/Voice')
    }
  } catch (e) {
    console.warn('[heygen] refresh failed', e)
  }
}

// 防止重复提交 - 已经有 active avatar task 就不让再点
const submittingAvatar = ref(false)
let pollTimer = null

async function submitHeygenFromStep4() {
  if (!scriptText.value || !scriptText.value.trim()) {
    message.warning('请先准备第 2 步的改写文案')
    return
  }
  // Fake 模式:不需要 HeyGen Profile,直接用 fake_avatar_default
  const profile = isFakeE2E
    ? { id: 'fake_profile_default', name: 'Fake 数字人', avatar_id: 'fake_avatar_default', voice_id: '', aspect_ratio: '9:16' }
    : heygenProfiles.value.find(p => p.id === heygenProfileId.value)
  if (!profile) {
    message.warning('请先选一个 HeyGen 数字人(或去数字人页配置)')
    return
  }
  if (!ttsAudio.value) {
    message.warning('请先完成第 3 步声音生成。数字人必须使用这条音频驱动口型。')
    return
  }
  if (!isFakeE2E && !heygenWebsiteConnected.value) {
    message.warning('HeyGen 网页账号未连接。请点“连接 HeyGen 网页账号”完成 OAuth 登录后再提交。', 6)
    return
  }
  if (submittingAvatar.value) return
  submittingAvatar.value = true
  humanGenerating.value = true
  try {
    // R1-D: 防重复提交(已经在 running/queued 就拒绝)
    let activeIds = []
    try {
      const lst = await call('apiQueueModule', 'list_jobs', { limit: 20 })
      activeIds = (lst?.jobs || []).filter(j => ['queued', 'running'].includes(j.status)).map(j => j.task_id)
    } catch {}
    if (hasActiveAvatarTask(workflow.value, activeIds)) {
      message.warning(`已有活动数字人任务 ${workflow.value.avatar_task_id}，请等待完成`)
      humanGenerating.value = false
      return
    }

    const outDir = await getWorkTempDir()
    const feature = 'digital_human_heygen'
    const engine = isFakeE2E ? 'fake_heygen' : 'heygen'
    const submit = await queueSubmit(
      feature,
      {
        script_text: scriptText.value,
        avatar_id: profile.avatar_id,
        voice_id: profile.voice_id || '',
        aspect_ratio: profile.aspect_ratio || '9:16',
        title: (titleH1.value || profile.name || 'HeyGen') + ' - 口播',
        output_dir: outDir,
        audio_file: ttsAudio.value || '',  // R1-E: 把第3步音频传给队列
      },
      engine,
      isFakeE2E ? 0 : 0,  // R1: Fake 不扣分
    )
    const taskId = submit.task_id
    if (!taskId) throw new Error('提交失败：返回里没有 task_id')
    heygenLastTaskId.value = taskId
    syncWorkflow({
      state: transitionOr(workflow.value.state, 'AVATAR_SUBMIT', STATES.AVATAR_QUEUED),
      avatar_task_id: taskId,
      avatar_provider_job_id: '',
      avatar_video_path: '',
    })
    message.success(`数字人任务已提交：${taskId}`)
    maybeAdvance(4)
    startAvatarPolling(taskId)
  } catch (e) {
    syncWorkflow({ state: STATES.FAILED, last_error: String(e.message || e) })
    message.error('提交失败: ' + (e.message || '未知'))
    humanGenerating.value = false
  } finally {
    submittingAvatar.value = false
  }
}

async function submitOpenAvatarFromStep4() {
  if (!scriptText.value.trim()) {
    message.warning('请先准备第 2 步的改写文案')
    return
  }
  if (!openAvatarProfileId.value) {
    message.warning('请先选择开放数字人连接')
    return
  }
  if (!ttsAudio.value) {
    message.warning('请先完成第 3 步声音生成。数字人必须使用这条音频驱动口型。')
    return
  }
  if (submittingAvatar.value) return
  submittingAvatar.value = true
  humanGenerating.value = true
  try {
    const profile = openAvatarProfiles.value.find(item => item.id === openAvatarProfileId.value)
    const submit = await queueSubmit('digital_human_open', {
      open_profile_id: openAvatarProfileId.value,
      script_text: scriptText.value,
      audio_file: ttsAudio.value,
      aspect_ratio: profile?.aspect_ratio || '9:16',
      title: (titleH1.value || profile?.name || '开放数字人') + ' - 口播',
      output_dir: await getWorkTempDir(),
    }, 'open_avatar', 0)
    const taskId = submit.task_id
    if (!taskId) throw new Error('提交失败：返回里没有 task_id')
    heygenLastTaskId.value = taskId
    syncWorkflow({ state: transitionOr(workflow.value.state, 'AVATAR_SUBMIT', STATES.AVATAR_QUEUED), avatar_task_id: taskId, avatar_video_path: '' })
    message.success(`开放数字人任务已提交：${taskId}`)
    maybeAdvance(4)
    startAvatarPolling(taskId)
  } catch (error) {
    syncWorkflow({ state: STATES.FAILED, last_error: String(error.message || error) })
    message.error('提交失败: ' + (error.message || '未知错误'))
    humanGenerating.value = false
  } finally { submittingAvatar.value = false }
}

function startAvatarPolling(taskId) {
  if (pollTimer) clearInterval(pollTimer)
  humanGenerating.value = true
  if (![STATES.AVATAR_QUEUED, STATES.AVATAR_GENERATING].includes(workflow.value.state)) {
    syncWorkflow({ state: STATES.AVATAR_QUEUED })
  }
  pollTimer = setInterval(async () => {
    try {
      const job = await queueStatus(taskId)
      if (!job?.status) throw new Error('队列状态返回为空')
      if (job.status === 'running') {
        syncWorkflow({
          state: transitionOr(workflow.value.state, 'POLL_RUNNING', STATES.AVATAR_GENERATING),
        })
      } else if (job.status === 'succeeded') {
        clearInterval(pollTimer); pollTimer = null
        const result = job.result || {}
        avatarVideo.value = result.output_file || result.outputFile || ''
        if (!avatarVideo.value) throw new Error('数字人任务成功但没有返回视频路径')
        avatarProviderJobId.value = result.provider_job_id || ''
        heygenLastTaskId.value = taskId
        syncWorkflow({
          state: transitionOr(workflow.value.state, 'AVATAR_DONE', STATES.AVATAR_READY),
          avatar_task_id: taskId,
          avatar_provider_job_id: avatarProviderJobId.value,
          avatar_video_path: avatarVideo.value,
          last_error: '',
        })
        humanGenerating.value = false
        message.success(`数字人视频已生成: ${avatarVideo.value}`)
        message.info(`provider_job_id: ${avatarProviderJobId.value || 'n/a'}`)
        if (mode.value === 'auto') {
          await runAutoPipeline()
        } else {
          // 手动模式也不能停在第 4 步：数字人成片后立刻进入剪辑，
          // 并用驱动口型的第 3 步音频生成同时间轴字幕。
          scrollToStep(5)
          if (subtitleEnabled.value) await autoGenerateSubtitles()
        }
      } else if (job.status === 'failed') {
        clearInterval(pollTimer); pollTimer = null
        humanGenerating.value = false
        syncWorkflow({ state: STATES.FAILED, last_error: job.error || '数字人生成失败' })
        message.error('数字人失败: ' + (job.error || ''))
      }
    } catch (e) {
      console.warn('[poll] error', e)
    }
  }, 1000)
}

function transitionOr(currentState, action, fallbackState) {
  try {
    return transition(currentState, action)
  } catch {
    return fallbackState
  }
}

// 页面挂载时:如果已有活动 task,继续轮询同一个 task(防重复提交)
async function resumeFromStorage() {
  sourceText.value = workflow.value.source_text || sourceText.value
  scriptText.value = workflow.value.script_text || scriptText.value
  ttsAudio.value = workflow.value.audio_path || ttsAudio.value
  ttsDuration.value = workflow.value.audio_duration || ttsDuration.value
  avatarVideo.value = workflow.value.avatar_video_path || avatarVideo.value
  avatarProviderJobId.value = workflow.value.avatar_provider_job_id || avatarProviderJobId.value
  finalVideo.value = workflow.value.final_video_path || finalVideo.value
  const plan = resumePlan(workflow.value)
  if (plan.action === 'resume_poll' && plan.task_id) {
    message.info(`检测到未完成任务 ${plan.task_id}，继续轮询...`)
    heygenLastTaskId.value = plan.task_id
    avatarVideo.value = workflow.value.avatar_video_path || ''
    ttsAudio.value = workflow.value.audio_path || ''
    ttsDuration.value = workflow.value.audio_duration || 0
    sourceText.value = workflow.value.source_text || sourceText.value
    scriptText.value = workflow.value.script_text || scriptText.value
    startAvatarPolling(plan.task_id)
  } else if (plan.action === 'compose') {
    avatarVideo.value = plan.avatar_video || ''
    ttsAudio.value = plan.audio_path || ''
    sourceText.value = workflow.value.source_text || sourceText.value
    scriptText.value = workflow.value.script_text || scriptText.value
    message.info('已恢复数字人就绪状态,可直接合成视频')
  } else if (plan.action === 'submit_avatar') {
    ttsAudio.value = workflow.value.audio_path || ''
    scriptText.value = workflow.value.script_text || scriptText.value
    message.info('音频已就绪,可提交数字人')
  }
}

async function handleVisualAction() {
  if (visualMode.value === 'heygen') {
    if (!isFakeE2E && !heygenConfigured.value) {
      goDigitalHuman()
      return
    }
    await submitHeygenFromStep4()
    return
  }
  if (visualMode.value === 'open_avatar') {
    await submitOpenAvatarFromStep4()
    return
  }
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
  if (!finalVideo.value) {
    message.info('暂无可打开的视频')
    return
  }
  if (window.api?.file?.openPath) {
    window.api.file.openPath(finalVideo.value)
    return
  }
  message.info(`视频已生成：${finalVideo.value}`, 8)
}

// R1-E / R1-D: 自动模式真实执行状态机
const autoRunning = ref(false)
async function runAutoPipeline() {
  if (autoRunning.value) return
  // 自动模式前先做前置检查
  if (!sourceText.value || !sourceText.value.trim()) {
    message.warning('自动模式需要原文案,请先在第 1 步粘贴链接或输入文案')
    mode.value = 'manual'
    return
  }
  // Fake 模式跳过 LLM/TTS/HeyGen Key 检查
  if (!isFakeE2E) {
    // 真实模式下检查 LLM/TTS 配置
    try {
      const llmStatus = await call('llmModule', 'get_config', {})
      if (!llmStatus || !llmStatus.api_key) {
        message.error('真实模式缺少 LLM 配置,请先在设置页配置')
        return
      }
    } catch (e) {
      message.error('LLM 配置检查失败: ' + (e.message || '未知'))
      return
    }
    if (!heygenConfigured.value) {
      message.error('真实模式 HeyGen 未连接,请先配置 API Key')
      return
    }
  }

  const ctx = {
    steps: {
      parse: async (s) => {
        // 在第 1 步已经有 sourceText,只需要推进状态
        const baseState = s.state === STATES.FAILED
          ? transition(STATES.FAILED, 'RETRY')
          : s.state
        return {
          state: transition(baseState, 'PARSE_OK'),
          source_text: sourceText.value,
        }
      },
      rewrite: async (s) => {
        await rewriteScript()
        if (!scriptText.value.trim()) throw new Error('改写没有产出文案')
        return {
          state: transition(STATES.TRANSCRIPT_READY, 'REWRITE_OK'),
          script_text: scriptText.value,
        }
      },
      tts: async (s) => {
        await runTTS()
        if (!ttsAudio.value) throw new Error('声音生成没有产出音频')
        return {
          state: transition(STATES.SCRIPT_READY, 'TTS_OK'),
          audio_path: ttsAudio.value,
          audio_duration: ttsDuration.value,
        }
      },
      submitAvatar: async (s) => {
        await submitHeygenFromStep4()
        if (!heygenLastTaskId.value) throw new Error('数字人提交没有返回 task_id')
        return {
          state: transition(STATES.AUDIO_READY, 'AVATAR_SUBMIT'),
          avatar_task_id: heygenLastTaskId.value,
        }
      },
      compose: async (s) => {
        await composeVideo()
        if (!finalVideo.value) throw new Error('合成没有产出最终视频')
        return {
          state: transition(STATES.AVATAR_READY, 'COMPOSE_OK'),
          final_video_path: finalVideo.value,
        }
      },
      export: async (s) => {
        // 第 7 步:成片交付只是导出,不再有 publish
        return { state: transition(STATES.VIDEO_READY, 'EXPORT_OK') }
      },
    },
    onUpdate: (s) => {
      workflow.value = { ...workflow.value, ...s }
    },
  }
  autoRunning.value = true
  try {
    await runPipeline(workflow.value, ctx)
  } catch (e) {
    // runPipeline 已经把状态写到 FAILED
    message.error('自动流程中断: ' + (e.message || '未知错误'))
  } finally {
    autoRunning.value = false
  }
}

function copyFinalPath() {
  if (!finalVideo.value) return
  try {
    navigator.clipboard.writeText(finalVideo.value)
    message.success('视频路径已复制')
  } catch {
    message.error('复制失败')
  }
}

function copyTaskId() {
  if (!workflow.value.avatar_task_id) return
  try {
    navigator.clipboard.writeText(workflow.value.avatar_task_id)
    message.success('task_id 已复制')
  } catch {
    message.error('复制失败')
  }
}

async function publishToDouyin() {
  if (!finalVideo.value) {
    message.warning('请先在第 5 步生成成片')
    return
  }
  if (!titleH1.value.trim() || !description.value.trim()) {
    await generatePublishCopy()
    if (!titleH1.value.trim() || !description.value.trim()) return
  }

  publishing.value = true
  try {
    const topics = normalizeTopics(publishTopics.value)
    publishTopics.value = topics
    const publishText = [titleH1.value.trim(), '', description.value.trim(), topics].filter(Boolean).join('\n')
    await navigator.clipboard.writeText(publishText)

    // 抖音没有接入本项目的官方发布授权。这里完成可自动完成的准备动作，
    // 并把最终上传确认留在用户已登录的抖音创作中心，绝不伪造“已发布”。
    if (window.api?.shell?.showItemInFolder) await window.api.shell.showItemInFolder(finalVideo.value)
    const uploadUrl = 'https://creator.douyin.com/creator-micro/content/upload'
    if (window.api?.file?.openExternal) await window.api.file.openExternal(uploadUrl)
    else window.open(uploadUrl, '_blank', 'noopener')
    currentStep.value = 7
    message.success('已复制标题、介绍和话题，并打开抖音创作中心；上传成片后在抖音确认发布。', 6)
  } catch (error) {
    message.error('打开抖音发布台失败: ' + (error.message || '未知错误'))
  } finally {
    publishing.value = false
  }
}

function goVoiceClone() { router.push('/voice-clone') }
function goDigitalHuman() { router.push('/digital-human') }
function goOpenProviders() { router.push('/open-providers') }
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

.fake-banner {
  max-width: 1200px;
  margin: 0 auto 12px;
  padding: 8px 14px;
  display: flex;
  align-items: center;
  gap: 10px;
  border: 1px solid rgba(245, 158, 11, 0.4);
  border-radius: 8px;
  background: linear-gradient(135deg, rgba(245, 158, 11, 0.18), rgba(217, 70, 239, 0.08));
  color: #fbbf24;
  font-size: 12px;
}

.fake-banner strong {
  color: #f59e0b;
  font-size: 13px;
}

.fake-banner span {
  color: #d7ce5e;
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

.rewrite-card .two-cols {
  grid-template-columns: repeat(3, minmax(0, 1fr));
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

:global(.voice-select-dropdown) {
  z-index: 3000 !important;
}

.human-preview {
  min-height: 170px;
}

.human-preview video {
  width: 100%;
  height: 280px;
  object-fit: contain;
  background: #05070b;
  border-radius: 6px;
}

.compose-blocked-tip {
  margin-top: 8px;
  color: #f59e0b;
  font-size: 12px;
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
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(190px, 292px);
  gap: 12px;
  align-items: start;
}

.edit-card {
  container-type: inline-size;
}

.edit-form {
  min-width: 0;
}

.edit-form .three-cols {
  grid-template-columns: 1fr 1fr;
}

.edit-form .three-cols > :last-child {
  grid-column: 1 / -1;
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
  width: 100%;
  max-width: 292px;
  aspect-ratio: 9 / 16;
  justify-self: center;
  border: 1px dashed rgba(148, 163, 184, 0.42);
  border-radius: 8px;
  overflow: hidden;
  background: #05070d;
}

.video-preview video {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
  background: #05070d;
}

.video-empty {
  height: 100%;
  min-height: 390px;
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

.publish-options .publish-button {
  grid-column: 1 / -1;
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

@media (max-width: 620px) {
  .edit-layout {
    grid-template-columns: 1fr;
  }

  .video-preview {
    width: min(100%, 292px);
  }
}

@container (max-width: 680px) {
  .edit-layout {
    grid-template-columns: 1fr;
  }

  .video-preview {
    width: min(100%, 292px);
  }
}
</style>
