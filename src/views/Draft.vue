<template>
  <div class="draft">
    <a-page-header title="草稿编辑" sub-title="精细化编辑视频文案和字幕" />
    <a-card>
      <a-tabs v-model:activeKey="activeTab">
        <a-tab-pane key="text" tab="文案编辑">
          <a-textarea v-model:value="draftContent" :rows="12" placeholder="在这里编辑你的口播文案..." />
          <a-button type="primary" @click="saveDraft" style="margin-top:12px">保存草稿</a-button>
          <a-button @click="aiPolish" style="margin-top:12px;margin-left:8px">AI 润色</a-button>
        </a-tab-pane>
        <a-tab-pane key="subtitles" tab="字幕编辑">
          <a-button @click="addSubtitle" style="margin-bottom:12px">+ 添加字幕</a-button>
          <a-table :dataSource="subtitles" :columns="subColumns" size="small" rowKey="index">
            <template #bodyCell="{ column, record }">
              <template v-if="column.key === 'start'">
                <a-input v-model:value="record.start" size="small" />
              </template>
              <template v-if="column.key === 'end'">
                <a-input v-model:value="record.end" size="small" />
              </template>
              <template v-if="column.key === 'text'">
                <a-input v-model:value="record.text" size="small" />
              </template>
              <template v-if="column.key === 'action'">
                <a-button type="link" danger size="small" @click="removeSub(record.index)">删除</a-button>
              </template>
            </template>
          </a-table>
        </a-tab-pane>
        <a-tab-pane key="preview" tab="预览">
          <div class="preview-area" :style="previewStyle">
            <div class="preview-h1" v-if="draftH1">{{ draftH1 }}</div>
            <div class="preview-h2" v-if="draftH2">{{ draftH2 }}</div>
            <div class="preview-sub">字幕预览区域</div>
          </div>
        </a-tab-pane>
      </a-tabs>
    </a-card>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { message } from 'ant-design-vue'

const activeTab = ref('text')
const draftContent = ref('')
const draftH1 = ref('')
const draftH2 = ref('')
const subtitles = ref([])

const subColumns = [
  { title:'序号', key:'index', width:60 },
  { title:'开始(s)', key:'start', width:100 },
  { title:'结束(s)', key:'end', width:100 },
  { title:'字幕文本', key:'text' },
  { title:'操作', key:'action', width:80 }
]

const previewStyle = {
  width: '360px', height: '640px', margin: '0 auto',
  background: '#000', borderRadius: '8px',
  display: 'flex', flexDirection: 'column', alignItems: 'center',
  justifyContent: 'center', color: '#fff', gap: '12px'
}

async function saveDraft() {
  await window.api.db.create('draft', {
    id: `draft_${Date.now()}`, title: '草稿-' + new Date().toLocaleDateString(),
    content: JSON.stringify({ text: draftContent.value, subtitles: subtitles.value })
  })
  message.success('草稿已保存')
}

async function aiPolish() {
  try {
    const result = await window.api.llm.sendMessage(
      `请润色以下口播文案，使其更有感染力和口语化，保持原意：\n\n${draftContent.value}`
    )
    draftContent.value = result
    message.success('AI 润色完成')
  } catch (e) { message.error('润色失败: ' + e.message) }
}

function addSubtitle() {
  subtitles.value.push({ index: subtitles.value.length, start: 0, end: 0, text: '' })
}
function removeSub(idx) { subtitles.value = subtitles.value.filter(s => s.index !== idx) }
</script>

<style scoped>
.draft { max-width: 1000px; margin: 0 auto; }
.preview-area { position: relative; overflow: hidden; }
.preview-h1 { font-size: 28px; font-weight: bold; color: #F6EE7C; text-shadow: 0 2px 4px rgba(0,0,0,0.8); }
.preview-h2 { font-size: 24px; color: #fff; text-shadow: 0 2px 4px rgba(0,0,0,0.8); }
.preview-sub { font-size: 18px; color: rgba(255,255,255,0.5); margin-top: 40px; }
</style>
