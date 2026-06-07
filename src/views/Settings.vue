<template>
  <div class="settings">
    <a-page-header title="设置" sub-title="API 配置和应用设置" />

    <div class="cards">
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
    await refreshStatus()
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
</script>

<style scoped>
.settings { max-width: 1000px; margin: 0 auto; }

.cards { display: grid; grid-template-columns: 1fr 1.3fr 0.8fr; gap: 16px; }

.svc-card {
  background: var(--bg-card) !important;
  border: 1px solid var(--border) !important;
  border-radius: 8px !important;
}
.svc-card :deep(.ant-card-head) { min-height: 40px !important; padding: 0 16px !important; }
.svc-card :deep(.ant-card-head-title) { font-size: 13px !important; }
.svc-card :deep(.ant-card-body) { padding: 12px 16px !important; }

.status-line { margin-bottom: 6px; }
.status-label { color: var(--text-secondary); font-size: 12px; margin-right: 4px; }
</style>
