<template>
  <div class="settings">
    <a-page-header title="设置" sub-title="API 配置和应用设置" />

    <div class="cards">
      <!-- 账号快捷 -->
      <a-card class="svc-card" size="small">
        <template #title>👤 账号</template>
        <div class="status-line">
          <span class="status-label">状态：</span>
          <a-tag color="success">已登录</a-tag>
        </div>
        <div class="status-line">
          <span class="status-label">会员：</span>
          <a-tag :color="isVip ? 'warning' : 'default'">
            {{ isVip ? `VIP · ${vipDays}天` : '普通用户' }}
          </a-tag>
        </div>
        <a-space style="margin-top:10px">
          <a-button size="small" @click="goAccount">账号设置</a-button>
          <a-button size="small" type="primary" @click="goAccount">开通会员</a-button>
        </a-space>
      </a-card>

      <!-- MiniMax 语音 -->
      <a-card class="svc-card" size="small">
        <template #title>🎙️ MiniMax 语音</template>
        <a-form layout="vertical" size="small">
          <a-form-item label="API Key">
            <a-input-password v-model:value="minimaxKey" placeholder="输入 MiniMax API Key" />
          </a-form-item>
          <a-form-item label="默认声音">
            <a-select v-model:value="minimaxVoice">
              <a-select-option value="moss_audio_c3f3f096-58af-11f1-9fc0-0e79d69db2c1">宝哥（克隆音色）</a-select-option>
              <a-select-option value="male-qn-qingse">青涩青年音</a-select-option>
              <a-select-option value="male-qn-jingying">精英青年音</a-select-option>
              <a-select-option value="female-shaonv">少女音</a-select-option>
              <a-select-option value="female-yujie">御姐音</a-select-option>
              <a-select-option value="presenter_male">男性主持人</a-select-option>
              <a-select-option value="presenter_female">女性主持人</a-select-option>
            </a-select>
          </a-form-item>
          <a-space>
            <a-button type="primary" size="small" @click="saveVoice">保存</a-button>
            <a-button size="small" @click="testVoice" :loading="testingVoice">试听</a-button>
          </a-space>
        </a-form>
      </a-card>

      <!-- LLM 文案 -->
      <a-card class="svc-card wide" size="small">
        <template #title>🤖 LLM 文案</template>
        <a-form layout="vertical" size="small">
          <a-form-item label="API 地址">
            <a-input v-model:value="llmUrl" :placeholder="llmPlaceholder" />
          </a-form-item>
          <a-form-item label="API Key">
            <a-input-password v-model:value="llmKey" placeholder="输入 API Key" />
          </a-form-item>
          <a-form-item label="模型">
            <a-input v-model:value="llmModel" :placeholder="modelPlaceholder" />
          </a-form-item>
          <a-space>
            <a-button type="primary" size="small" @click="saveLLM">保存</a-button>
            <a-button size="small" @click="testLLM" :loading="testingLLM">测试</a-button>
          </a-space>
        </a-form>
      </a-card>

      <!-- 火山引擎（语音识别 + LLM） -->
      <a-card class="svc-card" size="small">
        <template #title>🔥 火山引擎（豆包）</template>
        <a-form layout="vertical" size="small">
          <a-form-item label="API Key">
            <a-input-password v-model:value="huoshanKey" placeholder="火山引擎 API Key（豆包 LLM / 语音识别）" />
          </a-form-item>
          <a-form-item label="使用场景">
            <a-checkbox-group v-model:value="huoshanScenarios">
              <a-checkbox value="llm">LLM 文案生成</a-checkbox>
              <a-checkbox value="asr">语音识别（ASR）</a-checkbox>
            </a-checkbox-group>
          </a-form-item>
          <a-space>
            <a-button type="primary" size="small" @click="saveHuoshan">保存</a-button>
            <a-button size="small" @click="testHuoshan" :loading="testingHuoshan">测试连接</a-button>
          </a-space>
        </a-form>
      </a-card>

      <!-- 抖音登录态 -->
      <a-card class="svc-card wide" size="small">
        <template #title>🍪 抖音 Cookie（异常兜底）</template>
        <a-alert
          type="info"
          show-icon
          class="cookie-alert"
          message="多数公开视频会优先走无 Cookie 解析；只有平台拦截或私密/登录态内容时，才需要配置 Cookie。"
        />
        <a-alert
          type="warning"
          show-icon
          class="cookie-alert"
          message="只导入你自己账号的登录态。Cookie 等同临时登录凭证，别外发给别人。"
        />
        <a-form layout="vertical" size="small">
          <a-form-item label="Cookie 来源">
            <a-radio-group v-model:value="douyinCookieMode" button-style="solid" size="small">
              <a-radio-button value="browser">自动读取浏览器</a-radio-button>
              <a-radio-button value="manual">手动粘贴</a-radio-button>
              <a-radio-button value="none">关闭</a-radio-button>
            </a-radio-group>
          </a-form-item>
          <template v-if="douyinCookieMode === 'browser'">
            <a-form-item label="浏览器">
              <a-select v-model:value="douyinCookieBrowser">
                <a-select-option value="auto">自动尝试 Chrome / Edge / Safari / Firefox</a-select-option>
                <a-select-option value="chrome">Chrome</a-select-option>
                <a-select-option value="edge">Microsoft Edge</a-select-option>
                <a-select-option value="safari">Safari</a-select-option>
                <a-select-option value="firefox">Firefox</a-select-option>
                <a-select-option value="chromium">Chromium</a-select-option>
              </a-select>
            </a-form-item>
            <a-form-item label="浏览器 Profile（可选）">
              <a-input v-model:value="douyinCookieProfile" placeholder="例如：Default / Profile 1；不懂就留空" />
            </a-form-item>
          </template>
          <template v-if="douyinCookieMode === 'manual'">
            <a-form-item label="Cookie">
              <a-textarea
                v-model:value="douyinCookieRaw"
                :rows="3"
                placeholder="从已登录抖音网页版请求里复制 Cookie；本地加密能力完善前，不建议填别人的账号"
              />
            </a-form-item>
          </template>
          <div class="status-line">
            <span class="status-label">当前：</span>
            <a-tag :color="douyinCookieMode === 'none' ? 'default' : 'processing'">{{ douyinCookieStatusText }}</a-tag>
          </div>
          <a-space>
            <a-button type="primary" size="small" @click="saveDouyinCookie">保存</a-button>
            <a-button size="small" @click="refreshDouyinCookieStatus" :loading="checkingDouyinCookie">检查状态</a-button>
          </a-space>
        </a-form>
      </a-card>

      <!-- InfiniteTalk（本地 GPU，开源免费） -->
      <a-card class="svc-card" size="small">
        <template #title>🤖 InfiniteTalk（开源数字人）</template>
        <div class="status-line">
          <span class="status-label">GPU：</span>
          <a-tag :color="itGpuOk ? 'success' : 'error'">
            {{ itGpuOk ? `${itVram}GB 可用` : '未检测到 GPU' }}
          </a-tag>
        </div>
        <div class="status-line">
          <span class="status-label">权重：</span>
          <a-tag :color="itWeights ? 'success' : 'warning'">
            {{ itWeights ? '已下载' : '未下载（首次生成时自动下载）' }}
          </a-tag>
        </div>
        <div class="status-line">
          <span class="status-label">服务：</span>
          <a-tag :color="itService ? 'success' : 'default'">
            {{ itService ? '运行中' : '未启动' }}
          </a-tag>
        </div>
        <p class="it-req">
          ⚠️ 需要 NVIDIA GPU（推荐 40GB+ VRAM，如 A100 或 4090×2）
        </p>
        <a-space style="margin-top:8px">
          <a-button size="small" @click="checkITStatus" :loading="checkingIT">检查状态</a-button>
          <a-button size="small" @click="installIT" :loading="installingIT">安装 & 启动</a-button>
        </a-space>
      </a-card>

      <!-- 阿里云（通义万相 S2V / 达摩 ASR） -->
      <a-card class="svc-card" size="small">
        <template #title>☁️ 阿里云（DashScope）</template>
        <a-form layout="vertical" size="small">
          <a-form-item label="API Key">
            <a-input-password v-model:value="aliyunKey" placeholder="阿里云 DashScope API Key" />
          </a-form-item>
          <a-form-item label="使用场景">
            <a-checkbox-group v-model:value="aliyunScenarios">
              <a-checkbox value="s2v">数字人（S2V）</a-checkbox>
              <a-checkbox value="asr">语音识别（ASR）</a-checkbox>
            </a-checkbox-group>
          </a-form-item>
          <a-space>
            <a-button type="primary" size="small" @click="saveAliyun">保存</a-button>
            <a-button size="small" @click="testAliyun" :loading="testingAliyun">测试连接</a-button>
          </a-space>
        </a-form>
      </a-card>

      <!-- 火山引擎数字人（备份通道） -->
      <a-card class="svc-card" size="small">
        <template #title>🌋 火山引擎数字人（备份）</template>
        <a-form layout="vertical" size="small">
          <a-form-item label="AccessKey (AK)">
            <a-input-password v-model:value="volcAk" placeholder="火山引擎 AccessKey ID" />
          </a-form-item>
          <a-form-item label="SecretKey (SK)">
            <a-input-password v-model:value="volcSk" placeholder="火山引擎 Secret AccessKey" />
          </a-form-item>
          <a-space>
            <a-button type="primary" size="small" @click="saveVolc">保存</a-button>
            <a-button size="small" @click="testVolc" :loading="testingVolc">检查配置</a-button>
          </a-space>
          <p class="it-req" style="margin-top:8px">
            ⚠️ 数字人 API 需在火山控制台单独开通；如未开通，提交时会自动切阿里云
          </p>
        </a-form>
      </a-card>

      <!-- 虎皮椒支付 -->
      <a-card class="svc-card" size="small">
        <template #title>💰 虎皮椒支付</template>
        <a-form layout="vertical" size="small">
          <a-form-item label="APPID">
            <a-input v-model:value="hupijiaoAppid" placeholder="虎皮椒 APPID" />
          </a-form-item>
          <a-form-item label="APPKEY">
            <a-input-password v-model:value="hupijiaoAppkey" placeholder="虎皮椒 APPKEY" />
          </a-form-item>
          <a-form-item label="回调地址">
            <a-input v-model:value="hupijiaoNotifyUrl" placeholder="https://your-domain.com/payment/notify" />
          </a-form-item>
          <a-space>
            <a-button type="primary" size="small" @click="saveHupijiao">保存</a-button>
            <a-button size="small" @click="goHupijiao">注册虎皮椒</a-button>
          </a-space>
        </a-form>
      </a-card>

      <!-- 服务 -->
      <a-card class="svc-card" size="small">
        <template #title>⚙️ 服务</template>
        <div class="status-line">
          <span class="status-label">Python AI：</span>
          <a-tag :color="pyReady ? 'success' : 'error'">{{ pyReady ? '运行中' : '离线' }}</a-tag>
        </div>
        <div class="status-line">
          <span class="status-label">模块：</span>
          <a-tag v-for="m in modules" :key="m" color="processing" size="small">{{ m }}</a-tag>
        </div>
        <a-space style="margin-top:12px">
          <a-button size="small" @click="refreshStatus">刷新</a-button>
          <a-button size="small" @click="restartPython">重启</a-button>
        </a-space>
      </a-card>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { getAuthenticatedUser } from '../services/authSession'
import { message } from 'ant-design-vue'

const minimaxKey = ref('')
const minimaxVoice = ref('moss_audio_c3f3f096-58af-11f1-9fc0-0e79d69db2c1')
const testingVoice = ref(false)

const llmUrl = ref('')
const llmKey = ref('')
const llmModel = ref('')
const testingLLM = ref(false)

const pyReady = ref(false)
const modules = ref([])

const huoshanKey = ref('')
const huoshanScenarios = ref(['llm', 'asr'])
const testingHuoshan = ref(false)

const aliyunKey = ref('')
const aliyunScenarios = ref(['s2v', 'asr'])
const testingAliyun = ref(false)

const douyinCookieMode = ref('browser')
const douyinCookieBrowser = ref('auto')
const douyinCookieProfile = ref('')
const douyinCookieRaw = ref('')
const douyinCookieStatusText = ref('未检查')
const checkingDouyinCookie = ref(false)

const itGpuOk = ref(false)
const itVram = ref(0)
const itWeights = ref(false)
const itService = ref(false)
const checkingIT = ref(false)
const installingIT = ref(false)

const isVip = ref(false)
const vipDays = ref(0)

function goAccount() {
  window.location.hash = '#/account'
}

const llmPlaceholder = computed(() => llmUrl.value?.includes('deepseek') ? 'https://api.deepseek.com/v1' : 'https://ark.cn-beijing.volces.com/api/v3/responses')
const modelPlaceholder = computed(() => llmUrl.value?.includes('deepseek') ? 'deepseek-chat' : 'doubao-seed-2-0-pro-260215')

onMounted(async () => {
  try {
    const cfg = await window.api.config.getAll()
    minimaxKey.value = cfg.minimax_api_key || ''
    minimaxVoice.value = cfg.minimax_voice || 'moss_audio_c3f3f096-58af-11f1-9fc0-0e79d69db2c1'
    llmKey.value = cfg.llm_api_key || cfg.huoshan_api_key || ''
    llmUrl.value = cfg.llm_base_url || ''
    llmModel.value = cfg.llm_model || ''
    huoshanKey.value = cfg.huoshan_api_key || ''
    aliyunKey.value = cfg.aliyun_api_key || ''
    douyinCookieMode.value = cfg.douyin_cookie_mode || 'browser'
    douyinCookieBrowser.value = cfg.douyin_cookie_browser || 'auto'
    douyinCookieProfile.value = cfg.douyin_cookie_profile || ''
    douyinCookieRaw.value = cfg.douyin_cookie_raw || ''
    await refreshDouyinCookieStatus()
    await refreshStatus()
    // 检查 VIP 状态
    try {
      const profile = await window.api.user.getProfile()
      const user = getAuthenticatedUser(profile)
      if (user) {
        isVip.value = user.is_vip
        if (user.vip_expire_at) {
          const diff = new Date(user.vip_expire_at) - new Date()
          vipDays.value = Math.max(0, Math.floor(diff / 86400000))
        }
      }
    } catch {}
  } catch {}
})

async function saveVoice() {
  await window.api.config.updateCategory('minimax', { minimax_api_key: minimaxKey.value, minimax_voice: minimaxVoice.value })
  message.success('已保存')
}
async function testVoice() {
  testingVoice.value = true
  try {
    const outDir = await window.api.file.getTempDir()
    const out = await window.api.path.join(outDir, 'test.mp3')
    const r = await window.api.python.call('voiceCloneModule', 'soundClone', {
      text: '宝哥智能体测试', voice_id: minimaxVoice.value, output_path: out, speed: 1.3, model: 'speech-02-turbo'
    })
    r.success ? message.success('试听成功') : message.error(r.error || '失败')
  } catch (e) { message.error(e.message) }
  testingVoice.value = false
}

async function saveLLM() {
  await window.api.config.updateCategory('llm', { llm_base_url: llmUrl.value, llm_api_key: llmKey.value, llm_model: llmModel.value })
  message.success('已保存')
}
async function testLLM() {
  testingLLM.value = true
  const r = await window.api.python.call('llmModule', 'sendMessage', { prompt: '回复OK' })
  testingLLM.value = false
  r.success ? message.success('连接成功') : message.error(r.error || '失败')
}

async function refreshStatus() {
  try {
    const s = await window.api.python.getStatus()
    pyReady.value = s.ready
    const ml = ['voiceCloneModule','llmModule','humanModule','hdModule','asrModule','videoComposeModule','videoParserModule']
    const results = await Promise.all(ml.map(m => window.api.python.checkModule(m)))
    modules.value = ml.filter((_, i) => results[i])
  } catch {}
}
async function restartPython() {
  await window.api.python.control('all', 'restart')
  message.success('已重启')
}
async function checkITStatus() {
  checkingIT.value = true
  try {
    const r = await window.api.python.call('infinitetalkModule', 'get_status', {})
    if (r.success) {
      itGpuOk.value = r.data.gpu_available
      itVram.value = r.data.vram_gb
      itWeights.value = r.data.weights_present
      itService.value = r.data.service_running
      const recommended = r.data.recommended
      if (recommended) {
        message.success(`InfiniteTalk 就绪！VRAM ${itVram.value}GB 满足要求`)
      } else if (itGpuOk.value) {
        message.warning(`GPU ${itVram.value}GB 低于推荐值 40GB，建议使用阿里云万相`)
      } else {
        message.error('未检测到 NVIDIA GPU，InfiniteTalk 需要 GPU 运行')
      }
    } else {
      message.error(r.error || '状态检查失败')
    }
  } catch (e) { message.error(e.message) }
  checkingIT.value = false
}
async function installIT() {
  installingIT.value = true
  message.loading('正在安装 InfiniteTalk（首次需下载 ~30GB 权重，请耐心等待）...', 3)
  try {
    const r = await window.api.python.call('infinitetalkModule', 'ensure_ready', {})
    if (r.success && r.data.status === 'ready') {
      itService.value = true
      message.success('InfiniteTalk 安装并启动成功！')
    } else {
      message.error(r.data?.reason || '安装失败')
    }
  } catch (e) { message.error(e.message) }
  installingIT.value = false
}
async function saveHuoshan() {
  await window.api.config.updateCategory('huoshan', {
    huoshan_api_key: huoshanKey.value,
  })
  message.success('火山引擎配置已保存')
}
async function testHuoshan() {
  testingHuoshan.value = true
  const r = await window.api.python.call('llmModule', 'sendMessage', { prompt: '回复OK' })
  testingHuoshan.value = false
  r.success ? message.success('连接成功') : message.error(r.error || '测试失败')
}
async function saveAliyun() {
  await window.api.config.updateCategory('aliyun', {
    aliyun_api_key: aliyunKey.value,
  })
  message.success('阿里云配置已保存')
}
async function testAliyun() {
  testingAliyun.value = true
  try {
    // 用一次最便宜的方式试连通（提交 5s 任务然后取消 - aliyun 暂不支持，先 ping）
    const r = await window.api.python.call('humanModule', 'get_status', { engine: 'aliyun720' })
    // get_status 暂未实现，下面用最简探测
    message.success(r?.success ? '阿里云连通' : '请直接用真实任务测试')
  } catch (e) { message.error(e.message) }
  testingAliyun.value = false
}

async function saveDouyinCookie() {
  await window.api.config.updateCategory('douyin', {
    douyin_cookie_mode: douyinCookieMode.value,
    douyin_cookie_browser: douyinCookieBrowser.value,
    douyin_cookie_profile: douyinCookieProfile.value,
    douyin_cookie_raw: douyinCookieMode.value === 'manual' ? douyinCookieRaw.value : douyinCookieRaw.value,
  })
  message.success('抖音 Cookie 配置已保存')
  await refreshDouyinCookieStatus()
}

async function refreshDouyinCookieStatus() {
  checkingDouyinCookie.value = true
  try {
    const r = await window.api.python.call('videoParserModule', 'get_douyin_cookie_status', {})
    const data = r?.data || r || {}
    if (r?.success === false) {
      douyinCookieStatusText.value = r.error || '检查失败'
      message.error(r.error || '检查失败')
    } else {
      douyinCookieStatusText.value = data.message || '已检查'
      if (data.mode && data.mode !== douyinCookieMode.value) douyinCookieMode.value = data.mode
      if (data.browser && data.browser !== douyinCookieBrowser.value) douyinCookieBrowser.value = data.browser
      if (typeof data.profile === 'string') douyinCookieProfile.value = data.profile
    }
  } catch (e) {
    douyinCookieStatusText.value = e.message || '检查失败'
  }
  checkingDouyinCookie.value = false
}

const volcAk = ref('')
const volcSk = ref('')
const testingVolc = ref(false)
async function saveVolc() {
  await window.api.config.updateCategory('volcengine', {
    volcengine_ak: volcAk.value,
    volcengine_sk: volcSk.value,
  })
  message.success('火山引擎配置已保存')
}
async function testVolc() {
  testingVolc.value = true
  try {
    const r = await window.api.python.call('volcengineDhModule', 'get_status', {})
    if (r.success && r.data.ready) {
      message.success('火山引擎 AK/SK 已就绪')
    } else {
      message.warning('AK 或 SK 未配置')
    }
  } catch (e) { message.error(e.message) }
  testingVolc.value = false
}

const hupijiaoAppid = ref('')
const hupijiaoAppkey = ref('')
const hupijiaoNotifyUrl = ref('')
async function saveHupijiao() {
  await window.api.config.updateCategory('hupijiao', {
    hupijiao_appid: hupijiaoAppid.value,
    hupijiao_appkey: hupijiaoAppkey.value,
    hupijiao_notify_url: hupijiaoNotifyUrl.value,
  })
  message.success('虎皮椒配置已保存')
}
function goHupijiao() {
  window.open('https://www.xunhupay.com', '_blank')
}

// 加载新加的配置
onMounted(async () => {
  try {
    const cfg = await window.api.config.getAll()
    volcAk.value = cfg.volcengine_ak || ''
    volcSk.value = cfg.volcengine_sk || ''
    hupijiaoAppid.value = cfg.hupijiao_appid || ''
    hupijiaoAppkey.value = cfg.hupijiao_appkey || ''
    hupijiaoNotifyUrl.value = cfg.hupijiao_notify_url || ''
  } catch {}
})
</script>

<style scoped>
.settings { max-width: 1000px; margin: 0 auto; }

.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 16px; }

.svc-card {
  background: var(--bg-card) !important;
  border: 1px solid var(--border) !important;
  border-radius: 8px !important;
}
.svc-card :deep(.ant-card-head) { min-height: 40px !important; padding: 0 16px !important; }
.svc-card :deep(.ant-card-head-title) { font-size: 13px !important; }
.svc-card :deep(.ant-card-body) { padding: 12px 16px !important; }
.svc-card.wide { grid-column: span 2; }
.cookie-alert { margin-bottom: 10px; }

.status-line { margin-bottom: 6px; }
.status-label { color: var(--text-secondary); font-size: 12px; margin-right: 4px; }

@media (max-width: 760px) {
  .svc-card.wide { grid-column: span 1; }
}
</style>
