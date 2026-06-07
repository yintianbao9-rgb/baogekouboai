<template>
  <a-tour v-model:current="current" :open="open" :steps="steps" @close="close" @finish="finish"
    placement="bottom" type="primary" />
</template>

<script setup>
import { ref, computed } from 'vue'

const emit = defineEmits(['done'])
const open = ref(true)
const current = ref(0)

const steps = computed(() => [
  {
    title: '👋 欢迎使用宝哥智能体',
    description: '接下来用 1 分钟带你了解完整流程。点击「下一步」开始。',
    cover: null,
    target: () => document.querySelector('.titlebar'),
    placement: 'bottom',
  },
  {
    title: '1️⃣ 先配 API Key',
    description: '打开「设置」页面，填入 MiniMax 和火山引擎的 API Key。已经配好了就不用管。',
    target: () => document.querySelector('.menu [href="/settings"]') || document.querySelector('.ant-menu-item[title="设置"]'),
    placement: 'right',
  },
  {
    title: '2️⃣ 生成文案',
    description: '输入一个主题，AI 自动帮你写出爆款口播文案。不会写？直接说"帮我写一段XX的文案"。',
    target: () => document.querySelector('.menu [href="/draft"]') || document.querySelector('.menu .ant-menu-item:nth-child(1)'),
    placement: 'right',
  },
  {
    title: '3️⃣ 克隆你的声音',
    description: '上传一段你说话的音频，或者直接用预设音色。输入文字就能生成你的配音。',
    target: () => document.querySelector('.menu [href="/voice-clone"]') || document.querySelector('.menu .ant-menu-item:nth-child(2)'),
    placement: 'right',
  },
  {
    title: '4️⃣ 数字人出镜（可选）',
    description: '上传一张照片或一段视频，AI 让你的形象开口说话。选阿里云万相最快 90 秒出片。',
    target: () => document.querySelector('.menu [href="/digital-human"]') || document.querySelector('.menu .ant-menu-item:nth-child(3)'),
    placement: 'right',
  },
  {
    title: '5️⃣ 合成最终视频',
    description: '把文案、配音、字幕、背景音乐合在一起，一键生成口播视频。',
    target: () => document.querySelector('.menu [href="/video-compose"]') || document.querySelector('.menu .ant-menu-item:nth-child(4)'),
    placement: 'right',
  },
  {
    title: '🎬 搞定了！',
    description: '最短路径：打开「视频合成」→ 输入主题 → 等几秒 → 视频就出来了。试试吧！',
    target: () => document.querySelector('.titlebar'),
    placement: 'bottom',
  },
])

function close() { open.value = false; emit('done') }
function finish() { open.value = false; emit('done') }
</script>
