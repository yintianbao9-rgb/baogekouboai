<template>
  <div class="task-history">
    <a-page-header title="任务历史" sub-title="所有数字人/视频生成任务，含状态、引擎、重试记录">
      <template #extra>
        <a-space>
          <a-statistic title="总任务" :value="stats.total" :value-style="{fontSize:'20px'}" />
          <a-statistic title="成功" :value="stats.succeeded" :value-style="{color:'#22c55e',fontSize:'20px'}" />
          <a-statistic title="失败" :value="stats.failed" :value-style="{color:'#ef4444',fontSize:'20px'}" />
          <a-statistic title="积分退还" :value="stats.refunded" :value-style="{color:'#f59e0b',fontSize:'20px'}" />
          <a-button @click="refresh" :loading="loading">刷新</a-button>
        </a-space>
      </template>
    </a-page-header>

    <a-card>
      <a-table
        :dataSource="jobs"
        :columns="columns"
        rowKey="task_id"
        size="middle"
        :pagination="{pageSize:20}"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'status'">
            <a-tag :color="statusColor(record.status)">{{ statusText(record.status) }}</a-tag>
          </template>
          <template v-if="column.key === 'progress'">
            <a-progress :percent="record.progress || 0" size="small" :status="record.status==='failed' ? 'exception' : (record.progress>=100?'success':'active')" />
          </template>
          <template v-if="column.key === 'provider'">
            <a-tag :color="record.engine === 'heygen' ? 'success' : 'default'" size="small">
              {{ record.engine === 'heygen' ? 'HeyGen' : record.engine }}
            </a-tag>
            <span v-if="record.result?.provider_job_id" style="color:#888;font-size:11px;margin-left:4px">
              #{{ String(record.result.provider_job_id).slice(0, 8) }}
            </span>
          </template>
          <template v-if="column.key === 'cost'">
            <span v-if="record.cost_points">{{ record.cost_points }} 积分</span>
            <span v-else style="color:#22c55e;font-size:11px">BYOK</span>
          </template>
          <template v-if="column.key === 'engines'">
            <a-space wrap>
              <a-tag v-for="e in (record.engines_tried || [])" :key="e" size="small"
                :color="e === record.engine ? 'blue' : 'default'">{{ e }}</a-tag>
            </a-space>
          </template>
          <template v-if="column.key === 'output'">
            <span v-if="record.result?.output_file" class="file-link" @click="revealInFinder(record.result.output_file)">
              📁 {{ record.result.output_file.split('/').pop() }}
            </span>
            <span v-else style="color:#888">—</span>
          </template>
          <template v-if="column.key === 'error'">
            <a-tooltip v-if="record.error" :title="formatError(record)">
              <span style="color:#ef4444;cursor:help">{{ friendlyError(record) }}</span>
            </a-tooltip>
            <a-tag v-if="record.refunded" color="orange" size="small" style="margin-left:6px">已退</a-tag>
          </template>
          <template v-if="column.key === 'time'">
            <div>{{ formatTime(record.created_at) }}</div>
            <div style="color:#888;font-size:11px">⏱ {{ durationStr(record) }}</div>
          </template>
          <template v-if="column.key === 'action'">
            <a-button type="link" size="small" @click="showDetail(record)">详情</a-button>
            <a-button type="link" size="small" danger @click="deleteJob(record)">删除</a-button>
          </template>
        </template>
      </a-table>
    </a-card>

    <!-- 详情弹窗 -->
    <a-modal v-model:open="detailVisible" title="任务详情" :footer="null" width="700px">
      <a-descriptions v-if="currentJob" :column="1" bordered size="small">
        <a-descriptions-item label="任务ID">{{ currentJob.task_id || currentJob.id }}</a-descriptions-item>
        <a-descriptions-item label="功能">{{ currentJob.feature }}</a-descriptions-item>
        <a-descriptions-item label="状态">
          <a-tag :color="statusColor(currentJob.status)">{{ statusText(currentJob.status) }}</a-tag>
        </a-descriptions-item>
        <a-descriptions-item label="当前引擎">{{ currentJob.engine }}</a-descriptions-item>
        <a-descriptions-item v-if="currentJob.result?.provider_job_id" label="Provider Job ID">
          {{ currentJob.result.provider_job_id }}
        </a-descriptions-item>
        <a-descriptions-item label="试过的引擎">
          <a-space wrap>
            <a-tag v-for="e in currentJob.engines_tried || []" :key="e" size="small">{{ e }}</a-tag>
          </a-space>
        </a-descriptions-item>
        <a-descriptions-item label="进度">{{ currentJob.progress || 0 }}% · {{ currentJob.progress_msg }}</a-descriptions-item>
        <a-descriptions-item label="积分">
          <span>{{ currentJob.cost_points }} 积分</span>
          <a-tag v-if="currentJob.refunded" color="orange" size="small" style="margin-left:8px">已退</a-tag>
        </a-descriptions-item>
        <a-descriptions-item label="开始">{{ currentJob.created_at }}</a-descriptions-item>
        <a-descriptions-item label="结束">{{ currentJob.finished_at || '—' }}</a-descriptions-item>
        <a-descriptions-item v-if="currentJob.result?.output_file" label="输出文件">
          <span class="file-link" @click="revealInFinder(currentJob.result.output_file)">{{ currentJob.result.output_file }}</span>
        </a-descriptions-item>
        <a-descriptions-item v-if="currentJob.error" label="错误信息">
          <pre style="color:#ef4444;white-space:pre-wrap;word-break:break-all;margin:0">{{ formatError(currentJob) }}</pre>
        </a-descriptions-item>
      </a-descriptions>
    </a-modal>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { queueList } from '../services/backendClient.js'

const jobs = ref([])
const loading = ref(false)
const detailVisible = ref(false)
const currentJob = ref(null)

const columns = [
  { title: '任务ID', key: 'task_id', dataIndex: 'task_id', width: 180, ellipsis: true },
  { title: '功能', key: 'feature', dataIndex: 'feature', width: 180, ellipsis: true },
  { title: '状态', key: 'status', dataIndex: 'status', width: 90 },
  { title: '进度', key: 'progress', dataIndex: 'progress', width: 130 },
  { title: '引擎/Provider', key: 'provider', width: 160 },
  { title: '积分', key: 'cost', width: 80 },
  { title: '输出文件', key: 'output', width: 220 },
  { title: '异常', key: 'error', width: 220 },
  { title: '时间', key: 'time', width: 160 },
  { title: '操作', key: 'action', width: 110, fixed: 'right' },
]

const stats = computed(() => {
  const s = { total: jobs.value.length, succeeded: 0, failed: 0, refunded: 0 }
  for (const j of jobs.value) {
    if (j.status === 'succeeded') s.succeeded++
    if (j.status === 'failed') s.failed++
    if (j.refunded) s.refunded++
  }
  return s
})

function statusText(s) {
  return { queued: '排队中', running: '运行中', succeeded: '已完成', failed: '失败' }[s] || s
}
function statusColor(s) {
  return { queued: 'default', running: 'processing', succeeded: 'success', failed: 'error' }[s] || 'default'
}

// 故障 → 用户可读的中文短句。priority order matters。
function friendlyError(record) {
  const raw = (record?.error || '').toString()
  if (!raw) return '失败'
  if (/401|unauthor|invalid api key|api key/i.test(raw)) return '⚠️ API Key 无效'
  if (/avatar.*not found|avatar.*invalid|invalid.*avatar/i.test(raw)) return '⚠️ Avatar ID 无效'
  if (/voice.*not found|voice.*invalid|invalid.*voice/i.test(raw)) return '⚠️ Voice ID 无效'
  if (/quota|balance|insufficient|exhausted/i.test(raw)) return '⚠️ HeyGen 余额/积分不足'
  if (/concurrency|parallel|rate limit|too many/i.test(raw)) return '⚠️ HeyGen 并发限制'
  if (/timeout|timed out|deadline/i.test(raw)) return '⚠️ 生成超时'
  if (/network|connect|unreachable/i.test(raw)) return '⚠️ 网络错误'
  return '⚠️ 失败'
}

// 详情弹窗里显示完整、原始错误栈，便于排查。
function formatError(record) {
  return record?.error || ''
}

function formatTime(s) {
  if (!s) return '—'
  return s.replace('T', ' ').slice(0, 19)
}
function durationStr(j) {
  if (!j.created_at || !j.finished_at) return '进行中'
  const a = new Date(j.created_at + (j.created_at.endsWith('Z') ? '' : 'Z')).getTime()
  const b = new Date(j.finished_at + (j.finished_at.endsWith('Z') ? '' : 'Z')).getTime()
  const sec = Math.max(0, Math.round((b - a) / 1000))
  if (sec < 60) return sec + '秒'
  return Math.floor(sec / 60) + '分' + (sec % 60) + '秒'
}

async function refresh() {
  loading.value = true
  try {
    // C1:统一调用契约。Electron 走 window.api.queue,Browser 走 backendClient.queueList。
    const r = window.api?.queue?.list
      ? await window.api.queue.list(null, 100)
      : await queueList(null, 100)
    if (r?.success) jobs.value = r.jobs || []
  } catch (e) { message.error('加载失败: ' + e.message) }
  loading.value = false
}

function showDetail(job) {
  currentJob.value = job
  detailVisible.value = true
}

async function revealInFinder(path) {
  if (window.api?.shell?.showItemInFolder) {
    await window.api.shell.showItemInFolder(path)
  }
}

async function deleteJob(job) {
  Modal.confirm({
    title: '删除任务记录？',
    content: `任务 ${job.task_id || job.id} 将从历史中删除（视频文件不会被删除）`,
    okType: 'danger',
    onOk: () => { message.info('API 暂未支持删除，后续补'); refresh() }
  })
}

onMounted(refresh)
</script>

<style scoped>
.task-history { max-width: 1400px; margin: 0 auto; }
.file-link { color: #22c55e; cursor: pointer; text-decoration: underline; }
.file-link:hover { color: #16a34a; }
</style>
