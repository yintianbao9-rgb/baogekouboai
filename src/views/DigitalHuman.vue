<template>
  <div class="digital-human">
    <a-page-header
      title="数字人生成"
      sub-title="本机 HeyGen 网站账号 · 使用你的 Avatar / Voice"
    />

    <a-row :gutter="16" align="stretch">
      <a-col :span="8">
        <a-card
          v-if="isHeygen"
          id="heygen-config-section"
          title="1. HeyGen 数字人"
          size="small"
          style="height: 100%"
        >
          <a-alert
            v-if="!heygen.configured"
            type="info"
            show-icon
            style="margin-bottom:12px"
            message="尚未连接 HeyGen 网站账号"
            description="连接后可读取你账号内的数字人和声音；不会使用网页 Cookie。"
          />
          <a-alert
            v-else
            type="success"
            show-icon
            style="margin-bottom:12px"
            :message="heygen.connectionMode === 'oauth' ? '已连接 HeyGen 网站账号' : `已连接 HeyGen · Key ${heygen.apiKeyMasked || '已保存'}`"
          />

          <a-space style="margin-top:8px;width:100%" wrap>
            <a-button :loading="heygen.connecting" type="primary" @click="connectHeygenWebsite">
              {{ heygen.connectionMode === 'oauth' ? '检查连接' : '连接 HeyGen 网站账号' }}
            </a-button>
            <a-button :loading="heygen.testing" @click="testHeygen">测试连接</a-button>
          </a-space>

          <a-divider style="margin:12px 0">已保存的数字人</a-divider>
          <a-empty v-if="!heygen.profiles.length" description="还没保存数字人配置" />
          <a-list v-else size="small" :data-source="heygen.profiles">
            <template #renderItem="{ item }">
              <a-list-item
                class="profile-item"
                :class="{ active: heygen.selectedProfileId === item.id }"
                @click="pickProfile(item)"
              >
                <a-list-item-meta
                  :title="item.name"
                  :description="`avatar=${item.avatar_id.slice(0, 12)}… · voice=${item.voice_id ? item.voice_id.slice(0, 12) : '默认'}…`"
                />
                <a-button size="small" type="link" danger @click.stop="deleteProfile(item)">删除</a-button>
              </a-list-item>
            </template>
          </a-list>

          <a-divider style="margin:12px 0">保存当前数字人</a-divider>
          <a-form layout="vertical" size="small">
            <a-form-item label="数字人名称" style="margin-bottom:8px">
              <a-input v-model:value="heygen.profileName" placeholder="比如：宝哥数字人" />
            </a-form-item>
            <a-form-item label="Avatar ID" style="margin-bottom:8px">
              <a-input
                v-model:value="heygen.avatarId"
                placeholder="HeyGen Avatar ID（必填）"
              />
            </a-form-item>
            <a-form-item label="Voice ID" style="margin-bottom:8px">
              <a-input
                v-model:value="heygen.voiceId"
                placeholder="HeyGen Voice ID（必填）"
              />
            </a-form-item>
            <a-form-item label="画面比例" style="margin-bottom:8px">
              <a-select
                v-model:value="heygen.aspectRatio"
                :get-popup-container="(trigger) => trigger.parentNode || document.body"
                style="width:100%"
              >
                <a-select-option value="9:16">9:16 竖版（抖音/视频号）</a-select-option>
                <a-select-option value="16:9">16:9 横版</a-select-option>
                <a-select-option value="1:1">1:1 方版</a-select-option>
              </a-select>
            </a-form-item>
          </a-form>
          <a-space style="margin-top:8px;width:100%" wrap>
            <a-button :loading="heygen.savingProfile" @click="saveProfile">保存为常用</a-button>
            <a-button :loading="heygen.listingAvatars" @click="loadAvatars">拉取 Avatar 列表</a-button>
            <a-button :loading="heygen.listingVoices" @click="loadVoices">拉取 Voice 列表</a-button>
          </a-space>

          <a-collapse v-if="heygen.avatarList.length || heygen.voiceList.length" style="margin-top:12px">
            <a-collapse-panel v-if="heygen.avatarList.length" header="Avatar 候选">
              <div class="avatar-grid">
                <div
                  v-for="av in heygen.avatarList"
                  :key="av.avatar_id"
                  class="avatar-cell"
                  :class="{ active: heygen.avatarId === av.avatar_id }"
                  @click="applyAvatar(av)"
                >
                  <img v-if="av.preview_url" :src="av.preview_url" />
                  <strong>{{ av.name || av.avatar_id }}</strong>
                  <small>{{ av.avatar_id }}</small>
                </div>
              </div>
            </a-collapse-panel>
            <a-collapse-panel v-if="heygen.voiceList.length" header="Voice 候选">
              <a-list size="small" :data-source="heygen.voiceList">
                <template #renderItem="{ item }">
                  <a-list-item
                    class="profile-item"
                    :class="{ active: heygen.voiceId === item.voice_id }"
                    @click="applyVoice(item)"
                  >
                    <a-list-item-meta
                      :title="item.name || item.voice_id"
                      :description="`voice_id=${item.voice_id} · ${item.language || ''}`"
                    />
                  </a-list-item>
                </template>
              </a-list>
            </a-collapse-panel>
          </a-collapse>
        </a-card>

        <a-card v-else title="1. 选择形象" size="small" style="height: 100%">
          <!-- 旧路径：LongCat / 阿里云 / 火山 等本地素材驱动 -->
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
                @click="selectExampleImage(img)">
                <img :src="'file://' + img" class="face-preview" />
              </div>
              <button
                v-for="avatar in selectableAvatars"
                :key="avatar.id"
                class="avatar-card"
                :class="{ active: selectedAvatarId === avatar.id }"
                @click="selectBuiltInAvatar(avatar)"
              >
                <span class="avatar-initial">{{ avatar.name.slice(0, 1) }}</span>
                <strong>{{ avatar.name }}</strong>
                <small>{{ avatar.tags?.slice(0, 2).join(' / ') || (avatar.demo ? '演示素材' : '内置形象') }}</small>
                <em v-if="avatar.demo" class="demo-tag">演示</em>
              </button>
              <!-- R3b 修补: 远端 Provider 数字人单独展示为禁用卡片,提示去 Provider 设置页配置;不可点 -->
              <div
                v-for="avatar in remoteAvatars"
                :key="avatar.id"
                class="avatar-card avatar-card-remote"
                :title="`${avatar.name} 需配置 Provider 后才能使用`"
                :data-remote-id="avatar.id"
              >
                <span class="avatar-initial">{{ avatar.name.slice(0, 1) }}</span>
                <strong>{{ avatar.name }}</strong>
                <small>{{ avatar.tags?.slice(0, 2).join(' / ') || 'Provider 数字人' }}</small>
                <em class="remote-tag">需配置 Provider</em>
                <a class="remote-config-link" @click.stop="scrollToHeygenConfig">去配置 →</a>
              </div>
              <div v-if="!selectableAvatars.length && !remoteAvatars.length" class="empty-avatar-hint">
                <p>暂无内置数字人素材。</p>
                <p style="font-size:12px;color:#888">
                  R3a:无法在无授权情况下生成可识别人物演示形象。请上传你自己的授权照片/视频。
                </p>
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
        </a-card>
      </a-col>

      <a-col :span="8">
        <a-card title="2. 内容" size="small" style="height: 100%">
          <a-tabs v-model:activeKey="contentSource" size="small">
            <a-tab-pane v-if="isHeygen" key="text" tab="口播文本">
              <a-textarea
                v-model:value="heygen.scriptText"
                :rows="6"
                placeholder="输入要说的内容，HeyGen 会用你选的 Voice ID 朗读"
              />
              <a-space style="margin-top:8px;width:100%" wrap>
                <a-checkbox v-model:checked="heygen.usePreviewFromPrev">承接上一步 TTS 文本</a-checkbox>
              </a-space>
            </a-tab-pane>
            <a-tab-pane v-else key="tts" tab="合成语音">
              <a-alert
                v-if="ttsFromPrevious && ttsAudio"
                type="success"
                show-icon
                style="margin-bottom:12px"
                message="已自动加载上一步生成的音频"
                :description="`${ttsDuration}秒${ttsPreviewText ? ' · ' + ttsPreviewText : ''}`"
                closable
                @close="ttsFromPrevious = false"
              />
              <div v-if="ttsAudio" class="tts-ready-box">
                <div class="tts-ready-header">
                  <a-tag color="success" size="large">✅ 音频已就绪</a-tag>
                  <span class="tts-duration">{{ ttsDuration }}秒</span>
                  <a-button v-if="!ttsFromPrevious" size="small" type="link" danger @click="ttsAudio = ''; ttsDuration = 0; ttsFromPrevious = false">清除</a-button>
                </div>
                <audio :src="'file://' + ttsAudio" controls style="width:100%;margin-top:8px" />
              </div>
              <div v-else>
                <a-form layout="vertical" size="small">
                  <a-form-item label="选择声音" style="margin-bottom:8px">
                    <a-select v-model:value="voiceId">
                      <a-select-option v-for="v in voices" :key="v.id" :value="v.id">{{ v.name }}</a-select-option>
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
              </div>
            </a-tab-pane>
            <a-tab-pane v-if="!isHeygen" key="file" tab="上传音频">
              <a-button block @click="uploadAudio">选择音频文件</a-button>
              <input ref="audioInputRef" class="native-file" type="file" accept="audio/wav,audio/mpeg,audio/mp4,audio/x-m4a" @change="onBrowserAudio" />
              <div v-if="uploadedAudio" class="selected-file">{{ uploadedAudio.split('/').pop() }}</div>
            </a-tab-pane>
          </a-tabs>
        </a-card>
      </a-col>

      <a-col :span="8">
        <a-card title="3. 生成" size="small" style="height: 100%">
          <div class="summary">
            <p v-if="isHeygen">引擎：HeyGen · {{ heygen.aspectRatio }}</p>
            <p v-else>形象：{{ activeMediaLabel }}</p>
            <p v-if="!isHeygen">音频：{{ (ttsAudio || uploadedAudio || '未选择').split('/').pop() }}</p>
            <p v-else>文本：{{ (heygen.scriptText || '').slice(0, 40) }}{{ heygen.scriptText && heygen.scriptText.length > 40 ? '...' : '' }}</p>
          </div>
          <a-divider style="margin:8px 0">选择引擎</a-divider>
          <a-radio-group v-model:value="engine" style="width:100%">
            <a-radio value="heygen" style="display:block;margin-bottom:8px">
              <b>HeyGen 商业主线</b> · 文字/Avatar/Voice 驱动 · <a-tag color="success" size="small">推荐</a-tag>
            </a-radio>
            <a-radio value="longcat_cloud" style="display:block;margin-bottom:8px">
              <b>LongCat 云端</b> · 实验引擎（自己测）
            </a-radio>
            <a-radio value="aliyun720" style="display:block;margin-bottom:8px">
              <b>阿里云万相</b> · 720P · ~90秒 · 0.9元/秒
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
            type="warning" show-icon style="margin-top:8px"
          />
          <a-button type="primary" block size="large"
            :loading="generating"
            :disabled="!canSubmit"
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
import { ref, computed, onMounted, nextTick } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { call, queueSubmit, queueStatus } from '../services/backendClient.js'

const exampleImages = ref([])
const builtInAvatars = ref([])
const selectedAvatarId = ref('')

// R3a:按 availability 过滤 — unavailable 不渲染(避免显示'待导入素材');remote 单独标'需配置 Provider'
const selectableAvatars = computed(() => (builtInAvatars.value || []).filter(a => a.availability === 'local'))
const remoteAvatars = computed(() => (builtInAvatars.value || []).filter(a => a.availability === 'remote'))
const selectedImage = ref('')
const customImage = ref('')
const customVideo = ref('')
const imageInputRef = ref(null)
const videoInputRef = ref(null)
const audioInputRef = ref(null)
const isBrowserPreview = computed(() => import.meta.env.DEV && !window.api)

// 内容输入态
const contentSource = ref('text')

// TTS / 上传音频（实验引擎路径）
const ttsFromPrevious = ref(false)
const ttsText = ref('宝哥智能体，让数字人生产视频更简单。')
const ttsSpeed = ref(1.3)
const ttsRunning = ref(false)
const ttsAudio = ref('')
const ttsDuration = ref(0)
const ttsPreviewText = ref('')
const ttsVoiceId = ref('')
const ttsSpeedCached = ref(null)
const voices = ref([])
const voiceId = ref('male-qn-qingse')
const uploadedAudio = ref('')

// HeyGen 状态
const engine = ref('heygen')
const isHeygen = computed(() => engine.value === 'heygen')

const heygen = ref({
  configured: false,
  connectionMode: '',
  connecting: false,
  apiKeyMasked: '',
  apiKeyInput: '',
  saving: false,
  testing: false,
  profileName: '宝哥数字人',
  avatarId: '',
  voiceId: '',
  aspectRatio: '9:16',
  profiles: [],
  selectedProfileId: '',
  savingProfile: false,
  listingAvatars: false,
  listingVoices: false,
  avatarList: [],
  voiceList: [],
  scriptText: '宝哥智能体，让数字人生产视频更简单。',
  usePreviewFromPrev: true,
})

const generating = ref(false)
const outputVideo = ref('')
const taskId = ref('')
const progress = ref(0)
const progressMsg = ref('')

const activeAudio = computed(() => ttsAudio.value || uploadedAudio.value)
const activeMedia = computed(() =>
  customVideo.value || customImage.value || selectedImage.value
)
const activeMediaLabel = computed(() => {
  if (customVideo.value || customImage.value || selectedImage.value) {
    return (customVideo.value || customImage.value || selectedImage.value).split('/').pop()
  }
  const avatar = builtInAvatars.value.find(item => item.id === selectedAvatarId.value)
  if (avatar) return avatar.exists ? avatar.name : `${avatar.name}（素材待导入）`
  return '未选择'
})
const generatingText = computed(() => {
  if (engine.value === 'volcengine_dh') return '火山引擎正在生成，请稍候...'
  if (engine.value === 'longcat_cloud') return 'LongCat 云端正在生成，请稍候...'
  if (engine.value === 'heygen') return 'HeyGen 商业主线正在生成，请稍候...'
  return '阿里云万相正在生成，请稍候...'
})
const engineLabel = computed(() => ({
  longcat_cloud: 'LongCat 云端',
  aliyun720: '阿里云万相 720P',
  aliyun480: '阿里云万相 480P',
  volcengine_dh: '火山引擎数字人',
  heygen: 'HeyGen',
}[engine.value] || '该引擎'))

const canSubmit = computed(() => {
  if (isHeygen.value) {
    return !!heygen.value.avatarId && !!heygen.value.voiceId && !!heygen.value.scriptText.trim()
  }
  return !!(activeAudio.value && activeMedia.value)
})

const needsApiKey = ref(false)

onMounted(async () => {
  // 检测示例图 / 内置形象 / 声音 等资源
  try {
    const res = await window.api?.resources?.list?.('avatars')
    builtInAvatars.value = res?.items || builtInAvatars.value
  } catch {}

  // 加载 HeyGen 状态
  await refreshHeygenStatus()
  await loadHeygenProfiles()

  // 实验引擎 / 历史声音
  try {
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
  } catch {}

  try {
    const r = await call('voiceCloneModule', 'listVoices', {})
    const list = Array.isArray(r) ? r : (r?.voices || [])
    if (list.length) {
      voices.value = list
      if (voices.value.length && !voices.value.find(v => v.id === voiceId.value)) {
        voiceId.value = voices.value[0].id
      }
    }
  } catch {}

  try {
    const cached = localStorage.getItem('qingyu_last_tts')
    if (cached) {
      const data = JSON.parse(cached)
      if (Date.now() - data.created_at < 3600 * 1000) {
        ttsAudio.value = data.path
        ttsDuration.value = data.duration || 0
        ttsPreviewText.value = data.text || ''
        ttsVoiceId.value = data.voice_id || ''
        ttsSpeedCached.value = data.speed || null
        ttsFromPrevious.value = true
        if (heygen.value.usePreviewFromPrev) {
          heygen.value.scriptText = data.text || heygen.value.scriptText
        }
        message.success(`✅ 已自动加载上一步生成的声音（${data.duration || '?'}秒）`)
      } else {
        localStorage.removeItem('qingyu_last_tts')
      }
    }
  } catch {}
})

// ─── HeyGen 状态/配置 ───────────────────────────────────────
async function refreshHeygenStatus() {
  try {
    const r = await call('heygenProviderModule', 'get_status', {})
    if (r && r.success !== false) {
      const data = r.data || r
      heygen.value.configured = !!data.configured
      heygen.value.connectionMode = data.connection_mode || ''
      heygen.value.apiKeyMasked = data.api_key_masked || ''
      if (Array.isArray(data.saved_profiles)) {
        heygen.value.profiles = data.saved_profiles
      }
    }
  } catch (e) {
    console.warn('[heygen] status error', e)
  }
}

async function connectHeygenWebsite() {
  heygen.value.connecting = true
  try {
    if (heygen.value.connectionMode !== 'oauth') {
      const r = await call('heygenProviderModule', 'begin_oauth_login', {})
      if (!r?.success) throw new Error(r?.error || '无法打开登录页')
      message.info('已打开 HeyGen 网站。完成登录后，再点击“检查连接”。')
    } else {
      await refreshHeygenStatus()
      message.success('HeyGen 网站账号连接正常')
    }
  } catch (e) {
    message.error(e.message || '连接失败')
  }
  heygen.value.connecting = false
}

async function loadHeygenProfiles() {
  try {
    const r = await call('heygenProviderModule', 'list_avatar_profiles', {})
    heygen.value.profiles = r?.profiles || []
  } catch {}
}

async function saveHeygenKey() {
  if (!heygen.value.apiKeyInput) {
    message.warning('请输入 API Key')
    return
  }
  heygen.value.saving = true
  try {
    const r = await call('heygenProviderModule', 'save_account', {
      api_key: heygen.value.apiKeyInput,
      account_name: 'HeyGen',
    })
    heygen.value.apiKeyMasked = r.api_key_masked || ''
    heygen.value.apiKeyInput = ''
    heygen.value.configured = true
    message.success('保存成功')
  } catch (e) {
    message.error(e.message || '保存失败')
  }
  heygen.value.saving = false
}

async function testHeygen() {
  heygen.value.testing = true
  try {
    const r = await call('heygenProviderModule', 'test_connection', {
      api_key: heygen.value.apiKeyInput || '',
    })
    const quota = r.remaining_quota == null ? '' : ` · 余额 ${r.remaining_quota}`
    message.success(`连接正常${quota}`)
  } catch (e) {
    message.error(e.message || '测试失败')
  }
  heygen.value.testing = false
}

async function clearHeygenKey() {
  Modal.confirm({
    title: '清除已保存的 HeyGen API Key？',
    content: '清除后需要重新填写才能用 HeyGen。',
    okType: 'danger',
    onOk: async () => {
      try {
        // C1:清除必须调用后端删除接口,不能只清前端内存
        const r = await call('heygenProviderModule', 'delete_account', {})
        heygen.value.apiKeyInput = ''
        heygen.value.configured = false
        heygen.value.apiKeyMasked = ''
        heygen.value.profiles = []
        message.success(`已清除后端保存的 HeyGen Key（删除 ${r.deleted || 0} 条）`)
      } catch (e) {
        message.error(e.message || '清除失败')
      }
    },
  })
}

async function saveProfile() {
  const name = heygen.value.profileName || ''
  if (!name) {
    message.warning('请输入数字人名称')
    return
  }
  if (!heygen.value.avatarId || !heygen.value.voiceId) {
    message.warning('请先填写 Avatar ID 和 Voice ID')
    return
  }
  heygen.value.savingProfile = true
  try {
    const r = await call('heygenProviderModule', 'save_avatar_profile', {
      name,
      avatar_id: heygen.value.avatarId,
      voice_id: heygen.value.voiceId,
      aspect_ratio: heygen.value.aspectRatio,
    })
    if (!r?.id) throw new Error('保存成功但没有返回配置 ID')
    message.success('数字人配置已保存')
    await loadHeygenProfiles()
  } catch (e) {
    message.error(e.message || '保存失败')
  }
  heygen.value.savingProfile = false
}

function pickProfile(p) {
  heygen.value.selectedProfileId = p.id
  heygen.value.profileName = p.name
  heygen.value.avatarId = p.avatar_id
  heygen.value.voiceId = p.voice_id
  heygen.value.aspectRatio = p.aspect_ratio || '9:16'
  message.success(`已选择数字人「${p.name}」`)
}

async function deleteProfile(p) {
  Modal.confirm({
    title: '删除数字人配置？',
    content: `删除「${p.name}」后无法恢复`,
    okType: 'danger',
    onOk: async () => {
      try {
        const r = await call('heygenProviderModule', 'delete_avatar_profile', {
          profile_id: p.id,
        })
        message.success(`已删除 ${r.deleted || 0} 条配置`)
        await loadHeygenProfiles()
      } catch (e) {
        message.error(e.message || '删除失败')
      }
    },
  })
}

async function loadAvatars() {
  if (!heygen.value.configured) {
    message.warning('请先连接 HeyGen 网站账号')
    return
  }
  heygen.value.listingAvatars = true
  try {
    const r = await call('heygenProviderModule', 'list_avatars', {})
    heygen.value.avatarList = r?.avatars || []
    message.success(`已加载 ${heygen.value.avatarList.length} 个 Avatar`)
  } catch (e) {
    message.error(e.message || '拉取失败')
  }
  heygen.value.listingAvatars = false
}

async function loadVoices() {
  if (!heygen.value.configured) {
    message.warning('请先连接 HeyGen 网站账号')
    return
  }
  heygen.value.listingVoices = true
  try {
    const r = await call('heygenProviderModule', 'list_voices', {})
    heygen.value.voiceList = r?.voices || []
    message.success(`已加载 ${heygen.value.voiceList.length} 个 Voice`)
  } catch (e) {
    message.error(e.message || '拉取失败')
  }
  heygen.value.listingVoices = false
}

function applyAvatar(av) {
  heygen.value.avatarId = av.avatar_id
  if (!heygen.value.voiceId && av.default_voice_id) heygen.value.voiceId = av.default_voice_id
  message.success(`已选 Avatar: ${av.name || av.avatar_id}`)
}
function applyVoice(v) {
  heygen.value.voiceId = v.voice_id
  message.success(`已选 Voice: ${v.name || v.voice_id}`)
}

// ─── 实验引擎：图像/视频上传 ─────────────────────────────────
function selectExampleImage(img) {
  selectedImage.value = img
  selectedAvatarId.value = ''
}
function scrollToHeygenConfig() {
  if (engine.value !== 'heygen') engine.value = 'heygen'
  // 双重 nextTick: 第一拍让 Vue 把 a-card (v-if=isHeygen) 重新挂载到 DOM;
  // 第二拍再 querySelector + scrollIntoView,确保 #heygen-config-section 已存在
  nextTick(() => {
    nextTick(() => {
      const el = document.getElementById('heygen-config-section')
      if (el && typeof el.scrollIntoView === 'function') el.scrollIntoView({ behavior: 'smooth', block: 'start' })
    })
  })
}
function selectBuiltInAvatar(avatar) {
  selectedAvatarId.value = avatar.id
  customImage.value = ''
  customVideo.value = ''
  // R3a:本地视频走 customVideo(不写入 selectedImage);
  // 本地图片走 customImage。availability=remote 时不允许选(unavailable 时显示上传入口)。
  if (avatar.availability === 'local' && avatar.file_path) {
    if (avatar.media_type === 'video' || /\.mp4$/i.test(avatar.file_path)) {
      customVideo.value = avatar.file_path
      message.success(`已选演示视频: ${avatar.name}`)
    } else {
      customImage.value = avatar.file_path
      message.success(`已选演示图片: ${avatar.name}`)
    }
    return
  }
  message.info('内置数字人素材暂未提供(需用户授权素材);请上传自己的照片或视频。')
}
async function uploadImage() {
  if (!window.api) {
    imageInputRef.value?.click()
    return
  }
  const file = await window.api.file.selectFile({
    filters: [{ name: 'Images', extensions: ['png', 'jpg', 'jpeg'] }],
  })
  if (file) {
    customImage.value = file
    customVideo.value = ''
    selectedAvatarId.value = ''
    selectedImage.value = ''
  }
}
async function uploadVideo() {
  if (!window.api) {
    videoInputRef.value?.click()
    return
  }
  const file = await window.api.file.selectFile({
    filters: [{ name: 'Video', extensions: ['mp4', 'mov', 'webm'] }],
  })
  if (file) {
    customVideo.value = file
    customImage.value = ''
    selectedAvatarId.value = ''
    selectedImage.value = ''
  }
}
async function uploadAudio() {
  if (!window.api) {
    audioInputRef.value?.click()
    return
  }
  const file = await window.api.file.selectFile({
    filters: [{ name: 'Audio', extensions: ['wav', 'mp3', 'm4a'] }],
  })
  if (file) uploadedAudio.value = file
}
function onBrowserImage(event) {
  const file = event.target.files?.[0]
  if (!file) return
  customImage.value = file.name
  customVideo.value = ''
  selectedImage.value = ''
  selectedAvatarId.value = ''
  message.success(`已选择照片：${file.name}`)
}
function onBrowserVideo(event) {
  const file = event.target.files?.[0]
  if (!file) return
  customVideo.value = file.name
  customImage.value = ''
  selectedImage.value = ''
  selectedAvatarId.value = ''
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
  ttsRunning.value = true
  try {
    const outDir = window.api?.file?.getTempDir
      ? await window.api.file.getTempDir()
      : '/tmp/qingyu-clone/digital-human'
    const outPath = window.api?.path?.join
      ? await window.api.path.join(outDir, `dh_tts_${Date.now()}.mp3`)
      : `${outDir}/dh_tts_${Date.now()}.mp3`
    const res = await call('voiceCloneModule', 'soundClone', {
      text: ttsText.value,
      voice_id: voiceId.value,
      output_path: outPath,
      speed: ttsSpeed.value,
      model: 'speech-02-turbo',
    })
    // R1-C: backendClient 已 unwrap;data 可能在 res.output_path 或 res.data.output_path(兼容旧模块)
    const audioData = res?.output_path ? res : (res?.data || {})
    if (audioData.output_path) {
      ttsAudio.value = audioData.output_path
      ttsDuration.value = Math.round(audioData.duration || 0)
      message.success(`配音完成 ${ttsDuration.value}秒`)
    } else {
      throw new Error('配音失败: 返回里没有音频路径')
    }
  } catch (e) { message.error(e.message || '配音失败') }
  ttsRunning.value = false
}

// ─── 提交生成 ────────────────────────────────────────────
async function generateDigitalHuman() {
  const devMode = window.api?.config?.get
    ? await window.api.config.get('dev_mode')
    : '0'
  // BYOK：HeyGen 不扣积分配额；其他实验引擎按既定规则
  let cost = 0
  if (!isHeygen.value) {
    const costMap = { longcat_cloud: 0, aliyun720: 60, aliyun480: 30, volcengine_dh: 50, cloud_gpu: 0 }
    cost = costMap[engine.value] || 0
  }
  if (devMode === '1') cost = 0
  if (cost > 0 && window.api?.points?.getBalance) {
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
    const outDir = window.api?.file?.getTempDir
      ? await window.api.file.getTempDir()
      : '/tmp/qingyu-clone/digital-human'
    let params, feature
    if (isHeygen.value) {
      feature = 'digital_human_heygen'
      params = {
        script_text: heygen.value.scriptText || '',
        avatar_id: heygen.value.avatarId || '',
        voice_id: heygen.value.voiceId || '',
        aspect_ratio: heygen.value.aspectRatio || '9:16',
        title: (heygen.value.profileName || 'HeyGen数字人') + ' - 口播',
        output_dir: outDir,
      }
    } else {
      feature = 'digital_human_' + (engine.value || 'aliyun720')
      params = {
        audio_file: ttsAudio.value || uploadedAudio.value,
        image_or_video: activeMedia.value,
        output_dir: outDir,
      }
    }

    const submit = await queueSubmit(feature, params, engine.value, cost)

    // R1-C: backendClient 已 unwrap
    if (!submit?.task_id) {
      message.error('提交失败: ' + (submit?.error || '返回里没有 task_id'))
      generating.value = false
      return
    }

    taskId.value = submit.task_id
    progressMsg.value = `任务已提交 (${submit.engine})，排队中...`
    message.success(`任务已提交：${submit.task_id}`)
    startPolling(submit.task_id)
  } catch (e) {
    message.error(e.message || '提交失败')
    generating.value = false
  }
}

let pollTimer = null
function startPolling(task_id) {
  if (pollTimer) clearInterval(pollTimer)
  pollTimer = setInterval(async () => {
    try {
      // R1-C: 用 queueStatus 统一队列轮询
      const job = await queueStatus(task_id)
      if (!job?.status) return
      progress.value = job.progress || 0
      progressMsg.value = job.progress_msg || job.status
      if (job.status === 'succeeded') {
        clearInterval(pollTimer)
        pollTimer = null
        generating.value = false
        outputVideo.value = job.result?.output_file || ''
        message.success(`生成完成 (${job.engine})！`)
      } else if (job.status === 'failed') {
        clearInterval(pollTimer)
        pollTimer = null
        generating.value = false
        message.error(formatError(job.error || '未知错误'))
      }
    } catch {}
  }, 3000)
}

function formatError(err) {
  if (!err) return '失败：未知'
  if (/401|unauthor|invalid api key/i.test(err)) return 'API Key 无效，请检查 HeyGen API Key'
  if (/avatar/i.test(err) && /not found|invalid/i.test(err)) return 'Avatar ID 不存在或无权访问'
  if (/voice/i.test(err) && /not found|invalid/i.test(err)) return 'Voice ID 不存在或无权访问'
  if (/quota|balance|insufficient/i.test(err)) return 'HeyGen 余额不足或并发超限'
  if (/timeout/i.test(err)) return '生成超时，可稍后重试'
  return '失败：' + err
}

function openVideo() { if (outputVideo.value) window.api.file.openPath(outputVideo.value) }
function playVideo() { if (outputVideo.value) window.api.file.openExternal('file://' + outputVideo.value) }
async function revealInFinder() {
  if (!outputVideo.value) return
  if (window.api?.shell?.showItemInFolder) {
    await window.api.shell.showItemInFolder(outputVideo.value)
  } else {
    await window.api.file.openPath(outputVideo.value)
  }
}
async function copyVideoPath() {
  if (!outputVideo.value) return
  try {
    await navigator.clipboard.writeText(outputVideo.value)
    message.success('路径已复制')
  } catch {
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
/* 数字人页有多个 a-form + 折叠面板，a-select 的下拉必须能脱离容器 stacking。
   否则收起 Select 时会被上层同级元素盖住。
*/
:deep(.ant-select-dropdown) {
  z-index: 1100;
}
.field-label {
  display: block;
  margin: 10px 0 6px;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 600;
}
.native-file { display: none; }
.image-grid { display: flex; flex-wrap: wrap; gap: 8px; max-height: 300px; overflow-y: auto; }
.image-item { width: 90px; height: 90px; border-radius: 8px; overflow: hidden; cursor: pointer; border: 2px solid transparent; }
.image-item:hover, .image-item.active { border-color: var(--primary); }
.face-preview { width: 100%; height: 100%; object-fit: cover; }
.avatar-card {
  width: 120px;
  min-height: 98px;
  padding: 9px 8px;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  color: var(--text-secondary);
  background: rgba(255,255,255,0.03);
  cursor: pointer;
}
.avatar-card:hover, .avatar-card.active {
  border-color: var(--primary);
  background: rgba(147,51,234,0.1);
  color: var(--text-primary);
}
.avatar-initial {
  width: 34px; height: 34px; border-radius: 50%;
  display: inline-flex; align-items: center; justify-content: center;
  color: #fff; background: linear-gradient(135deg, #2563eb, #d946ef);
  font-weight: 700;
}
.avatar-card strong { font-size: 12px; color: inherit; }
.avatar-card small, .avatar-card em { max-width: 100%; overflow: hidden; font-size: 10px; white-space: nowrap; text-overflow: ellipsis; }
.avatar-card em { color: #f59e0b; font-style: normal; }
.selected-file { margin-top: 8px; padding: 8px; background: rgba(42,42,42,0.5); border-radius: 6px; font-size: 12px; }
.custom-upload-preview { margin-bottom: 12px; padding: 10px; border: 2px solid rgba(147,51,234,0.6); border-radius: 8px; background: rgba(147,51,234,0.06); text-align: center; }
.active-upload { border-color: #22c55e; background: rgba(34,197,94,0.08); }
.upload-label { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.uploaded-thumb { max-width: 100%; max-height: 220px; border-radius: 6px; object-fit: cover; }
.upload-name { font-size: 11px; color: var(--text-secondary); margin-top: 6px; word-break: break-all; }
.hint-text { font-size: 12px; color: var(--text-secondary); margin-bottom: 8px; }
.tts-ready-box { padding: 12px; background: linear-gradient(135deg, rgba(34,197,94,0.12), rgba(34,197,94,0.04)); border: 1.5px solid rgba(34,197,94,0.5); border-radius: 8px; }
.tts-ready-header { display: flex; align-items: center; gap: 10px; }
.tts-duration { font-weight: 700; color: #22c55e; font-size: 14px; }
.tts-preview { font-size: 12px; color: var(--text-secondary); margin: 8px 0 0; font-style: italic; }
.summary { padding: 12px; background: rgba(42,42,42,0.5); border-radius: 8px; }
.summary p { margin-bottom: 4px; font-size: 13px; }
.preview-note { margin: 8px 0 0; color: var(--text-secondary); font-size: 11px; }
.result-box { text-align: center; padding: 16px; background: rgba(38,222,129,0.05); border-radius: 8px; border: 1px solid rgba(38,222,129,0.2); }
.result-file { font-size: 13px; color: var(--text); margin-top: 8px; }
.result-path { font-size: 11px; color: var(--text-tertiary); margin: 4px 0 0; word-break: break-all; opacity: 0.6; }

.profile-item { cursor: pointer; border-radius: 6px; }
.profile-item:hover { background: rgba(147,51,234,0.08); }
.profile-item.active { background: rgba(147,51,234,0.18); border-left: 3px solid #9333ea; }

.avatar-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(110px, 1fr));
  gap: 8px;
  max-height: 280px;
  overflow-y: auto;
}
.avatar-cell {
  border: 1px solid var(--border-light);
  border-radius: 6px;
  padding: 6px;
  text-align: center;
  cursor: pointer;
  background: rgba(255,255,255,0.02);
}
.avatar-cell:hover, .avatar-cell.active {
  border-color: rgba(147,51,234,0.6);
  background: rgba(147,51,234,0.08);
}
.avatar-cell img {
  width: 100%;
  height: 80px;
  object-fit: cover;
  border-radius: 4px;
  background: #222;
}
.avatar-cell strong { display: block; font-size: 11px; margin-top: 4px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.avatar-cell small { font-size: 9px; color: var(--text-tertiary); display: block; overflow: hidden; text-overflow: ellipsis; }
</style>
