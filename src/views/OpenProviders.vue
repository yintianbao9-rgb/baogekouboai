<template>
  <div class="open-providers">
    <a-page-header title="API 配置" sub-title="直接填写文案、声音、数字人的 API 地址与密钥" />
    <a-alert
      type="info"
      show-icon
      message="同一台 Windows 运行模型时填 127.0.0.1:端口；模型在局域网或云端时填对应 IP:端口。"
      style="margin-bottom:16px"
    />
    <a-row :gutter="16">
      <a-col :span="8">
        <a-card title="文案改写 API" size="small">
          <a-form layout="vertical">
            <a-form-item label="连接名称"><a-input v-model:value="llm.name" placeholder="例如：局域网 Qwen" /></a-form-item>
            <a-form-item label="文案 API 地址"><a-input v-model:value="llm.base_url" placeholder="http://192.168.1.20:8000/v1/chat/completions" /></a-form-item>
            <a-form-item label="API Key"><a-input-password v-model:value="llm.api_key" placeholder="没有可留空" /></a-form-item>
            <a-form-item label="模型 ID"><a-input v-model:value="llm.model_id" placeholder="例如：Qwen2.5-7B-Instruct" /></a-form-item>
          </a-form>
          <a-button type="primary" :loading="savingLlm" @click="save('llm')">保存文案 API</a-button>
          <a-divider>已保存</a-divider>
          <a-list :data-source="llmProfiles" size="small" :locale="{ emptyText: '暂无文案连接' }">
            <template #renderItem="{ item }"><a-list-item><a-list-item-meta :title="item.name" :description="`${item.base_url} · ${item.model_id || 'default'}`" /><template #actions><a-button size="small" @click="test(item)">测试生成</a-button><a-button size="small" danger @click="remove(item)">删除</a-button></template></a-list-item>
            </template>
          </a-list>
        </a-card>
      </a-col>
      <a-col :span="8">
        <a-card title="声音 API" size="small">
          <a-form layout="vertical">
            <a-form-item label="连接名称"><a-input v-model:value="voice.name" placeholder="例如：办公室 CosyVoice" /></a-form-item>
            <a-form-item label="声音 API 地址"><a-input v-model:value="voice.base_url" placeholder="http://127.0.0.1:18180" /></a-form-item>
            <a-form-item label="API Key"><a-input-password v-model:value="voice.api_key" placeholder="没有可留空" /></a-form-item>
            <a-form-item label="默认 voice_id"><a-input v-model:value="voice.model_id" placeholder="已有音色可填；克隆后会返回新的 ID" /></a-form-item>
          </a-form>
          <a-typography-text type="secondary">填写 API 根地址，系统会调用 /v1/tts 与 /v1/voices。</a-typography-text>
          <a-space style="margin-top:8px"><a-button type="primary" :loading="savingVoice" @click="save('voice')">保存声音 API</a-button></a-space>
          <a-divider>已保存</a-divider>
          <a-input v-model:value="cloneName" size="small" placeholder="新克隆音色名称" style="margin-bottom:8px" />
          <a-list :data-source="voiceProfiles" size="small" :locale="{ emptyText: '暂无声音连接' }">
            <template #renderItem="{ item }"><a-list-item><a-list-item-meta :title="item.name" :description="item.base_url" /><template #actions><a-button size="small" @click="clone(item)">克隆声音</a-button><a-button size="small" @click="test(item)">测试</a-button><a-button size="small" danger @click="remove(item)">删除</a-button></template></a-list-item>
            </template>
          </a-list>
        </a-card>
      </a-col>
      <a-col :span="8">
        <a-card title="数字人 API" size="small">
          <a-form layout="vertical">
            <a-form-item label="连接名称"><a-input v-model:value="avatar.name" placeholder="例如：本机 HeyGem 适配器" /></a-form-item>
            <a-form-item label="数字人 API 地址"><a-input v-model:value="avatar.base_url" placeholder="http://127.0.0.1:8383" /></a-form-item>
            <a-form-item label="API Key"><a-input-password v-model:value="avatar.api_key" placeholder="没有可留空" /></a-form-item>
            <a-form-item label="avatar_id"><a-input v-model:value="avatar.avatar_id" placeholder="模型端注册的人物 ID" /></a-form-item>
            <a-form-item label="画面比例"><a-select v-model:value="avatar.aspect_ratio"><a-select-option value="9:16">9:16 竖版</a-select-option><a-select-option value="16:9">16:9 横版</a-select-option></a-select></a-form-item>
          </a-form>
          <a-typography-text type="secondary">填写 API 根地址，系统会提交 /v1/avatar/jobs 并轮询结果。</a-typography-text>
          <a-button type="primary" style="margin-top:8px" :loading="savingAvatar" @click="save('avatar')">保存数字人 API</a-button>
          <a-divider>已保存</a-divider>
          <a-list :data-source="avatarProfiles" size="small" :locale="{ emptyText: '暂无数字人连接' }">
            <template #renderItem="{ item }"><a-list-item><a-list-item-meta :title="item.name" :description="`${item.base_url} · avatar=${item.avatar_id}`" /><template #actions><a-button size="small" @click="test(item)">测试</a-button><a-button size="small" danger @click="remove(item)">删除</a-button></template></a-list-item>
            </template>
          </a-list>
        </a-card>
      </a-col>
    </a-row>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { message } from 'ant-design-vue'
import { call } from '../services/backendClient.js'

const voiceProfiles = ref([])
const avatarProfiles = ref([])
const llmProfiles = ref([])
const savingVoice = ref(false)
const savingAvatar = ref(false)
const savingLlm = ref(false)
const cloning = ref(false)
const cloneName = ref('我的克隆音色')
const voice = ref({ name: '', base_url: '', api_key: '', model_id: '' })
const avatar = ref({ name: '', base_url: '', api_key: '', avatar_id: '', aspect_ratio: '9:16' })
const llm = ref({ name: '', base_url: '', api_key: '', model_id: '' })

async function load() {
  try { llmProfiles.value = (await call('openProviderModule', 'list_profiles', { kind: 'llm' })).profiles || [] } catch {}
  try { voiceProfiles.value = (await call('openProviderModule', 'list_profiles', { kind: 'voice' })).profiles || [] } catch {}
  try { avatarProfiles.value = (await call('openProviderModule', 'list_profiles', { kind: 'avatar' })).profiles || [] } catch {}
}

async function save(kind) {
  const source = kind === 'llm' ? llm : (kind === 'voice' ? voice : avatar)
  const loading = kind === 'llm' ? savingLlm : (kind === 'voice' ? savingVoice : savingAvatar)
  loading.value = true
  try {
    await call('openProviderModule', 'save_profile', { kind, ...source.value })
    source.value = kind === 'llm'
      ? { name: '', base_url: '', api_key: '', model_id: '' }
      : (kind === 'voice'
        ? { name: '', base_url: '', api_key: '', model_id: '' }
        : { name: '', base_url: '', api_key: '', avatar_id: '', aspect_ratio: '9:16' })
    await load()
    message.success('连接已保存')
  } catch (error) { message.error(error.message || '保存失败') }
  loading.value = false
}

async function test(profile) {
  try {
    const result = await call('openProviderModule', 'test_connection', { profile_id: profile.id })
    if (!result.success) throw new Error(result.error || '连接失败')
    message.success(`${profile.name} 连接正常`)
  } catch (error) { message.error(error.message || '连接失败') }
}

async function clone(profile) {
  if (!window.api?.file?.selectFile) { message.warning('请在桌面端进行声音克隆'); return }
  const file = await window.api.file.selectFile({ filters: [{ name: 'Audio', extensions: ['wav', 'mp3', 'm4a', 'aac'] }] })
  if (!file) return
  cloning.value = true
  try {
    const result = await call('openProviderModule', 'clone_voice', { profile_id: profile.id, audio_path: file, voice_name: cloneName.value || '我的克隆音色' })
    await load()
    message.success(`克隆成功：${result.remote_voice_id}`)
  } catch (error) { message.error(error.message || '克隆失败') }
  cloning.value = false
}

async function remove(profile) {
  try { await call('openProviderModule', 'delete_profile', { profile_id: profile.id }); await load(); message.success('已删除') } catch (error) { message.error(error.message || '删除失败') }
}

onMounted(load)
</script>

<style scoped>
.open-providers { max-width: 1180px; margin: 0 auto; }
</style>
