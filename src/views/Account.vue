<template>
  <div class="account">
    <a-page-header title="账号管理" sub-title="管理社交媒体平台账号" />
    <a-card>
      <a-row :gutter="16">
        <a-col :span="6" v-for="acc in accounts" :key="acc.id">
          <a-card hoverable class="acc-card" size="small">
            <a-card-meta :title="acc.display_name || acc.account_name" :description="acc.platform" />
            <a-tag :color="acc.status === 'active' ? 'success' : 'default'">{{ acc.status }}</a-tag>
            <template #actions>
              <edit-outlined @click="editAccount(acc)" />
              <delete-outlined @click="deleteAccount(acc)" />
            </template>
          </a-card>
        </a-col>
        <a-col :span="6">
          <a-card class="acc-card add-card" @click="addAccount" size="small">
            <plus-outlined :style="{fontSize:36,color:'#666'}" />
            <p>添加账号</p>
          </a-card>
        </a-col>
      </a-row>
    </a-card>

    <a-modal v-model:open="showAddModal" title="添加平台账号" @ok="saveAccount" :confirm-loading="saving">
      <a-form layout="vertical">
        <a-form-item label="平台">
          <a-select v-model:value="newAccount.platform" placeholder="选择平台">
            <a-select-option value="douyin">抖音</a-select-option>
            <a-select-option value="kuaishou">快手</a-select-option>
            <a-select-option value="xiaohongshu">小红书</a-select-option>
            <a-select-option value="youtube">YouTube</a-select-option>
            <a-select-option value="tiktok">TikTok</a-select-option>
          </a-select>
        </a-form-item>
        <a-form-item label="账号名称">
          <a-input v-model:value="newAccount.account_name" placeholder="平台账号名" />
        </a-form-item>
        <a-form-item label="显示名称">
          <a-input v-model:value="newAccount.display_name" placeholder="显示名称" />
        </a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { message } from 'ant-design-vue'
import { PlusOutlined, EditOutlined, DeleteOutlined } from '@ant-design/icons-vue'

const accounts = ref([])
const showAddModal = ref(false)
const saving = ref(false)
const newAccount = ref({ platform:'douyin', account_name:'', display_name:'' })

onMounted(async () => {
  try { accounts.value = await window.api.db.list('account') } catch {}
})

function addAccount() {
  newAccount.value = { platform:'douyin', account_name:'', display_name:'' }
  showAddModal.value = true
}

async function saveAccount() {
  saving.value = true
  await window.api.db.create('account', {
    id: `acc_${Date.now()}`, ...newAccount.value, status: 'inactive'
  })
  accounts.value = await window.api.db.list('account')
  saving.value = false; showAddModal.value = false
  message.success('账号已添加')
}

function editAccount(acc) { message.info('编辑账号: ' + acc.account_name) }

async function deleteAccount(acc) {
  await window.api.db.delete('account', acc.id, true)
  accounts.value = await window.api.db.list('account')
}
</script>

<style scoped>
.account { max-width: 1200px; margin: 0 auto; }
.acc-card { text-align: center; min-height: 160px; display: flex; flex-direction: column; justify-content: center; }
.add-card { cursor: pointer; border-style: dashed; }
.add-card:hover { border-color: var(--primary); }
</style>
