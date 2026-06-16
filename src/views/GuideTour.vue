<template>
  <div class="tour-overlay" v-if="visible">
    <div class="tour-mask" />
    <div class="tour-content" :style="spotStyle">
      <div class="tour-title">{{ currentStep.title }}</div>
      <div class="tour-desc">{{ currentStep.desc }}</div>
      <div class="tour-controls">
        <span class="step-indicator">
          {{ step + 1 }} / {{ steps.length }}
        </span>
        <a-button size="small" @click="skip">跳过</a-button>
        <a-button v-if="step > 0" size="small" @click="prev">上一步</a-button>
        <a-button
          v-if="step < steps.length - 1"
          type="primary" size="small"
          @click="next"
        >
          下一步
        </a-button>
        <a-button
          v-else
          type="primary" size="small"
          @click="finish"
        >
          开始使用
        </a-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'

const emit = defineEmits(['done'])

const visible = ref(true)
const step = ref(0)

const steps = [
  {
    title: '欢迎使用宝哥智能体',
    desc: 'AI 口播视频量产工具，支持文案提取、改写、声音克隆和数字人生成',
  },
  {
    title: '步骤 1 · 提取文案',
    desc: '粘贴抖音视频链接或上传本地视频，自动提取逐字稿',
  },
  {
    title: '步骤 2 · 改写文案',
    desc: '选择文案风格（口播/带货/知识分享），AI 一键改写',
  },
  {
    title: '步骤 3 · 声音克隆',
    desc: '上传 30 秒音频样本，克隆专属音色，TTS 合成配音',
  },
  {
    title: '步骤 4 · 数字人生成',
    desc: '上传人物照片，AI 驱动唇形动画，支持阿里云万相和 SadTalker',
  },
  {
    title: '步骤 5 · 视频合成',
    desc: '字幕叠加、背景音乐、封面生成，一键导出竖版视频',
  },
  {
    title: '会员特权',
    desc: '开通会员解锁无限批量任务、多平台一键发布等高级功能',
  },
]

const currentStep = computed(() => steps[step.value])

const spotStyle = computed(() => ({
  top: '40%',
  left: '50%',
  transform: 'translate(-50%, -50%)',
}))

function next() {
  if (step.value < steps.length - 1) step.value++
}
function prev() {
  if (step.value > 0) step.value--
}
function skip() { emit('done') }
function finish() { emit('done') }
</script>

<style scoped>
.tour-overlay {
  position: fixed;
  inset: 0;
  z-index: 9999;
  display: flex;
  align-items: center;
  justify-content: center;
}

.tour-mask {
  position: absolute;
  inset: 0;
  background: rgba(0,0,0,0.7);
  backdrop-filter: blur(2px);
}

.tour-content {
  position: relative;
  background: #1c2128;
  border: 1px solid rgba(255,255,255,0.1);
  border-radius: 16px;
  padding: 28px 32px;
  max-width: 380px;
  width: 90%;
  box-shadow: 0 24px 64px rgba(0,0,0,0.6), 0 0 0 1px rgba(147,51,234,0.2);
}

.tour-title {
  font-size: 17px;
  font-weight: 700;
  color: #fff;
  margin-bottom: 10px;
}

.tour-desc {
  font-size: 14px;
  color: #8b949e;
  line-height: 1.6;
  margin-bottom: 20px;
}

.tour-controls {
  display: flex;
  align-items: center;
  gap: 8px;
}

.step-indicator {
  font-size: 12px;
  color: #6e7681;
  flex: 1;
}
</style>
