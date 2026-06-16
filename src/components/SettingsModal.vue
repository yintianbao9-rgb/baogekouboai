<template>
  <a-modal :open="true" title="设置" width="800px" :footer="null" @cancel="$emit('close')">
    <div class="cards">
      <a-card size="small" title="🎙️ MiniMax 语音">
        <a-form layout="vertical" size="small">
          <a-form-item label="API Key"><a-input-password v-model:value="mmKey" /></a-form-item>
          <a-form-item label="默认声音">
            <a-select v-model:value="mmVoice">
              <a-select-option value="moss_audio_c3f3f096-58af-11f1-9fc0-0e79d69db2c1">宝哥</a-select-option>
              <a-select-option value="male-qn-qingse">青涩青年</a-select-option>
              <a-select-option value="female-shaonv">少女</a-select-option>
              <a-select-option value="female-yujie">御姐</a-select-option>
            </a-select>
          </a-form-item>
          <a-button type="primary" size="small" @click="save('minimax')">保存</a-button>
        </a-form>
      </a-card>

      <a-card size="small" title="🤖 LLM 文案">
        <a-form layout="vertical" size="small">
          <a-form-item label="API 地址"><a-input v-model:value="llmUrl" /></a-form-item>
          <a-form-item label="API Key"><a-input-password v-model:value="llmKey" /></a-form-item>
          <a-form-item label="模型"><a-input v-model:value="llmModel" /></a-form-item>
          <a-button type="primary" size="small" @click="save('llm')">保存</a-button>
        </a-form>
      </a-card>

      <a-card size="small" title="👤 数字人">
        <a-form layout="vertical" size="small">
          <a-form-item label="阿里云百炼 Key"><a-input-password v-model:value="aliKey" /></a-form-item>
          <a-button type="primary" size="small" @click="save('aliyun')">保存</a-button>
        </a-form>
      </a-card>

      <a-card size="small" title="🎤 语音识别(逐字稿)">
        <a-form layout="vertical" size="small">
          <a-form-item label="火山引擎 App Key">
            <a-input-password v-model:value="volcSpeechKey" placeholder="控制台→语音技术→应用管理→App Key"/>
          </a-form-item>
          <a-form-item label="识别引擎">
            <a-tag color="processing">本地 faster-whisper (免费)</a-tag>
            <span style="font-size:10px;color:#888;margin-left:4px">无需配置即可使用</span>
          </a-form-item>
          <a-button type="primary" size="small" @click="save('speech')">保存</a-button>
        </a-form>
      </a-card>
    </div>
    <div class="py-status" style="margin-top:12px">
      <a-tag :color="pyReady?'success':'error'">{{ pyReady?'AI 运行中':'离线' }}</a-tag>
      <span v-for="m in modules" :key="m" style="margin:0 2px"><a-tag color="processing">{{ m }}</a-tag></span>
    </div>
  </a-modal>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { message } from 'ant-design-vue'

const emit = defineEmits(['close'])
const mmKey = ref(''); const mmVoice = ref('moss_audio_c3f3f096-58af-11f1-9fc0-0e79d69db2c1')
const llmUrl = ref(''); const llmKey = ref(''); const llmModel = ref('')
const aliKey = ref(''); const volcSpeechKey = ref('')
const pyReady = ref(false); const modules = ref([])

onMounted(async () => {
  try {
    const cfg = await window.api.config.getAll()
    mmKey.value = cfg.minimax_api_key || ''; mmVoice.value = cfg.minimax_voice || mmVoice.value
    llmUrl.value = cfg.llm_base_url || ''; llmKey.value = cfg.llm_api_key || cfg.huoshan_api_key || ''
    llmModel.value = cfg.llm_model || ''; aliKey.value = cfg.aliyun_api_key || ''
    volcSpeechKey.value = cfg.volc_speech_app_key || cfg.huoshan_api_key || ''
    const s = await window.api.python.getStatus(); pyReady.value = s.ready
    const ml = ['voiceCloneModule','llmModule','humanModule','asrModule','videoComposeModule']
    const results = await Promise.all(ml.map(m => window.api.python.checkModule(m)))
    modules.value = ml.filter((_,i) => results[i])
  } catch {}
})

async function save(type) {
  if (type === 'minimax') await window.api.config.updateCategory('minimax', { minimax_api_key: mmKey.value, minimax_voice: mmVoice.value })
  if (type === 'llm') await window.api.config.updateCategory('llm', { llm_base_url: llmUrl.value, llm_api_key: llmKey.value, llm_model: llmModel.value })
  if (type === 'aliyun') await window.api.config.updateCategory('aliyun', { aliyun_api_key: aliKey.value })
  if (type === 'speech') await window.api.config.updateCategory('huoshan', { volc_speech_app_key: volcSpeechKey.value })
  message.success('已保存')
}
</script>

<style scoped>
.cards { display:grid; grid-template-columns:1fr 1fr 1fr; gap:12px; }
</style>
