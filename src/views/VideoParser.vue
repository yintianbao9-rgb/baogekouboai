<template>
  <div class="video-parser">
    <a-page-header title="视频解析" sub-title="粘贴抖音/快手链接，提取视频和文案" />

    <a-row :gutter="16">
      <a-col :span="12">
        <a-card title="📎 粘贴链接" size="small">
          <a-input v-model:value="shareUrl" placeholder="粘贴抖音/快手/小红书/B站分享链接..." size="large" @pressEnter="startParse">
            <template #prefix><link-outlined /></template>
            <template #suffix>
              <a-button type="primary" size="small" :loading="parsing" @click="startParse">
                解析
              </a-button>
            </template>
          </a-input>

          <a-divider>历史记录</a-divider>
          <a-list :data-source="history" size="small">
            <template #renderItem="{ item }">
              <a-list-item @click="shareUrl = item.url; startParse()">
                <a-list-item-meta>
                  <template #title>{{ item.title?.slice(0, 30) }}</template>
                  <template #description>{{ item.platform }} · {{ item.created_at }}</template>
                </a-list-item-meta>
              </a-list-item>
            </template>
          </a-list>
        </a-card>
      </a-col>

      <a-col :span="12">
        <a-card title="📊 解析结果" size="small">
          <a-spin :spinning="parsing">
            <div v-if="!parseResult && !parsing" class="empty-hint">
              <p>粘贴链接，点「解析」或按回车</p>
              <div class="supported-platforms">
                <a-tag v-for="p in platforms" :key="p" color="processing">{{ p }}</a-tag>
              </div>
            </div>

            <div v-if="parseResult" class="result">
              <div class="result-cover" v-if="parseResult.cover">
                <img :src="parseResult.cover" />
              </div>
              <a-descriptions :column="1" size="small" bordered>
                <a-descriptions-item label="标题">{{ parseResult.title }}</a-descriptions-item>
                <a-descriptions-item label="作者">{{ parseResult.author || '未知' }}</a-descriptions-item>
                <a-descriptions-item label="平台"><a-tag>{{ parseResult.platform }}</a-tag></a-descriptions-item>
                <a-descriptions-item label="时长" v-if="parseResult.duration">{{ parseResult.duration }}秒</a-descriptions-item>
              </a-descriptions>

              <a-space style="margin-top:12px">
                <a-button type="primary" @click="useAsReference">
                  📝 用作文案参考
                </a-button>
                <a-button @click="extractAudio">
                  🎵 提取配音
                </a-button>
                <a-button @click="copyInfo">
                  📋 复制信息
                </a-button>
              </a-space>
            </div>
          </a-spin>
        </a-card>
      </a-col>
    </a-row>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { message } from 'ant-design-vue'
import { LinkOutlined } from '@ant-design/icons-vue'

const shareUrl = ref('')
const parsing = ref(false)
const parseResult = ref(null)
const history = ref([])
const platforms = ['抖音', '快手', '小红书', 'B站', 'YouTube']

onMounted(async () => {
  try { history.value = await window.api.db.search('draft', '', [], { orderBy: 'created_at', limit: 10 }) } catch {}
})

async function startParse() {
  if (!shareUrl.value) { message.warn('请输入链接'); return }
  parsing.value = true; parseResult.value = null

  try {
    const valid = await window.api.videoParser.validateUrl(shareUrl.value)
    if (!valid) { message.warning('暂不支持此链接格式'); parsing.value = false; return }

    const result = await window.api.videoParser.parse(shareUrl.value)
    if (result.success) {
      parseResult.value = result.data
      message.success('解析成功')

      // 保存历史
      await window.api.db.create('draft', {
        id: `parse_${Date.now()}`,
        title: result.data.title,
        template_id: 'parse',
        content: JSON.stringify(result.data)
      })
    } else {
      message.error('解析失败: ' + (result.error || '未知'))
    }
  } catch (e) { message.error(e.message) }
  parsing.value = false
}

function useAsReference() {
  if (parseResult.value) {
    message.success('文案已复制到草稿，去「草稿编辑」查看')
    window.api.db.create('draft', {
      id: `ref_${Date.now()}`,
      title: '参考-' + (parseResult.value.title || '').slice(0, 20),
      content: JSON.stringify({
        text: parseResult.value.description || parseResult.value.title,
        source: shareUrl.value,
        platform: parseResult.value.platform
      })
    })
  }
}

function extractAudio() {
  message.info('请先将视频下载到本地，然后在语音克隆页面上传音频')
}

function copyInfo() {
  if (parseResult.value) {
    const text = `标题：${parseResult.value.title}\n作者：${parseResult.value.author}\n链接：${shareUrl.value}`
    navigator.clipboard.writeText(text).then(() => message.success('已复制'))
  }
}
</script>

<style scoped>
.video-parser { max-width: 1000px; margin: 0 auto; }
.empty-hint { text-align: center; padding: 40px 0; color: var(--text-secondary); }
.supported-platforms { margin-top: 16px; display: flex; gap: 8px; justify-content: center; }
.result-cover { margin-bottom: 12px; border-radius: 8px; overflow: hidden; }
.result-cover img { width: 100%; max-height: 300px; object-fit: cover; }
.result { margin-top: 8px; }
</style>
