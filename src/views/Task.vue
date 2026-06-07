<template>
  <div class="task">
    <a-page-header title="任务管理" sub-title="管理视频生成任务和发布状态" />
    <a-card>
      <a-table :dataSource="tasks" :columns="columns" rowKey="id" size="middle">
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'status'">
            <a-tag :color="statusColor(record.status)">{{ record.status }}</a-tag>
          </template>
          <template v-if="column.key === 'progress'">
            <a-progress :percent="Math.round(record.progress * 100)" size="small" />
          </template>
          <template v-if="column.key === 'action'">
            <a-button type="link" size="small" @click="viewTask(record)">详情</a-button>
            <a-button type="link" danger size="small" @click="deleteTask(record)">删除</a-button>
          </template>
        </template>
      </a-table>
    </a-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { message } from 'ant-design-vue'

const tasks = ref([])
const columns = [
  { title:'标题', key:'title', dataIndex:'title' },
  { title:'模式', key:'mode', dataIndex:'mode', width:100 },
  { title:'状态', key:'status', dataIndex:'status', width:100 },
  { title:'进度', key:'progress', dataIndex:'progress', width:150 },
  { title:'创建时间', key:'created_at', dataIndex:'created_at', width:180 },
  { title:'操作', key:'action', width:120 }
]

onMounted(async () => {
  try { tasks.value = await window.api.db.list('task') } catch {}
})

function statusColor(status) {
  const map = { pending:'default', processing:'processing', completed:'success', failed:'error', cancelled:'warning' }
  return map[status] || 'default'
}

function viewTask(task) { message.info('任务详情: ' + JSON.stringify(JSON.parse(task.pipeline_data || '{}'), null, 2)) }

async function deleteTask(task) {
  await window.api.db.delete('task', task.id, true)
  tasks.value = await window.api.db.list('task')
}
</script>

<style scoped>
.task { max-width: 1200px; margin: 0 auto; }
</style>
