<template>
  <div class="account-page">
    <a-page-header title="账户中心" sub-title="积分充值 · 消费记录 · 个人设置" />

    <!-- 积分总览卡片 -->
    <div class="balance-hero">
      <div class="balance-left">
        <div class="balance-label">我的积分</div>
        <div class="balance-amount">
          <span class="num">{{ balance }}</span>
          <span class="unit">积分</span>
        </div>
        <div class="balance-stats">
          <span class="stat">
            <span class="stat-num" style="color:#22c55e">+{{ totalRecharged }}</span>
            <span class="stat-label">累计充值</span>
          </span>
          <span class="divider">|</span>
          <span class="stat">
            <span class="stat-num" style="color:#ef4444">-{{ totalConsumed }}</span>
            <span class="stat-label">累计消费</span>
          </span>
        </div>
      </div>
      <div class="balance-right">
        <div class="recharge-btn" @click="activeTab = 'recharge'">
          <DollarOutlined class="recharge-icon" />
          <span>立即充值</span>
        </div>
      </div>
    </div>

    <!-- Tab 切换 -->
    <a-tabs v-model:activeKey="activeTab" class="main-tabs">
      <!-- 充值套餐 -->
      <a-tab-pane key="recharge" tab="💰 充值套餐">
        <div class="packages-grid">
          <div
            v-for="pkg in packages"
            :key="pkg.id"
            class="pkg-card"
            :class="{ recommended: pkg.bonus_points > 0 }"
            @click="selectPackage(pkg)"
          >
            <div class="pkg-name">{{ pkg.name }}</div>
            <div class="pkg-points">{{ pkg.total_points.toLocaleString() }}<span class="pkg-unit">积分</span></div>
            <div class="pkg-breakdown">
              <span v-if="pkg.bonus_points > 0" class="bonus">含赠送 {{ pkg.bonus_points }}</span>
              <span class="base">基础 {{ pkg.points.toLocaleString() }}</span>
            </div>
            <div class="pkg-price">¥{{ (pkg.price_yuan).toFixed(0) }}</div>
            <div class="pkg-per">约{{ costPerYuan(pkg) }}积分/元</div>
          </div>
        </div>

        <!-- 选中确认 -->
        <div v-if="selectedPkg" class="recharge-confirm">
          <a-divider>确认充值</a-divider>
          <div class="confirm-info">
            <div class="confirm-row">
              <span class="label">套餐</span>
              <span class="value">{{ selectedPkg.name }}</span>
            </div>
            <div class="confirm-row">
              <span class="label">获得积分</span>
              <span class="value accent">{{ selectedPkg.total_points.toLocaleString() }} 积分</span>
            </div>
            <div class="confirm-row">
              <span class="label">支付金额</span>
              <span class="value accent large">¥{{ (selectedPkg.price_yuan).toFixed(2) }}</span>
            </div>
          </div>

          <!-- 支付方式 -->
          <div class="pay-methods">
            <div class="pay-label">选择支付方式</div>
            <div class="pay-options">
              <div class="pay-option selected" @click="payMethod = 'alipay'">
                <div class="pay-icon alipay">支</div>
                <span>支付宝</span>
              </div>
              <div class="pay-option" @click="payMethod = 'wechat'">
                <div class="pay-icon wechat">微</div>
                <span>微信支付</span>
              </div>
            </div>
          </div>

          <div class="pay-actions">
            <a-button type="primary" size="large" block :loading="paying" @click="doPay">
              确认支付 ¥{{ (selectedPkg.price_yuan).toFixed(2) }}
            </a-button>
            <div class="pay-note">
              支付成功后积分立即到账 · 如有疑问联系客服
            </div>
          </div>
        </div>

        <div v-else class="select-hint">
          点击上方套餐开始充值
        </div>

        <!-- 积分说明 -->
        <div class="cost-table">
          <a-divider>📋 积分消耗说明</a-divider>
          <a-table
            :dataSource="costList"
            :columns="costColumns"
            rowKey="key"
            size="small"
            :pagination="false"
            :scroll="{ x: 600 }"
          >
            <template #bodyCell="{ column, record }">
              <template v-if="column.key === 'points'">
                <span :class="record.points === 0 ? 'free-tag' : 'cost-tag'">
                  {{ record.points === 0 ? '免费' : record.points + '积分/' + record.unit }}
                </span>
              </template>
              <template v-if="column.key === 'action'">
                <a-tag :color="balance >= record.points || record.points === 0 ? 'green' : 'red'" size="small">
                  {{ balance >= record.points || record.points === 0 ? '可用' : '余额不足' }}
                </a-tag>
              </template>
            </template>
          </a-table>
        </div>
      </a-tab-pane>

      <!-- 消费记录 -->
      <a-tab-pane key="history" tab="📜 消费记录">
        <a-table
          :dataSource="history"
          :columns="historyColumns"
          rowKey="id"
          size="small"
          :pagination="{ pageSize: 20 }"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'type'">
              <a-tag :color="typeColor(record.type)">{{ typeLabel(record.type) }}</a-tag>
            </template>
            <template v-if="column.key === 'points'">
              <span :style="{ color: record.points > 0 ? '#22c55e' : '#ef4444', fontWeight: 600 }">
                {{ record.points > 0 ? '+' : '' }}{{ record.points }}
              </span>
            </template>
            <template v-if="column.key === 'balance'">
              <span style="color:#8b949e">{{ record.balance_after }}</span>
            </template>
          </template>
        </a-table>
      </a-tab-pane>

      <!-- 个人设置 -->
      <a-tab-pane key="profile" tab="⚙️ 个人设置">
        <a-row :gutter="16">
          <a-col :span="12">
            <a-card title="个人资料" size="small">
              <a-form layout="vertical">
                <a-form-item label="邮箱">
                  <a-input :value="profile.email" disabled />
                </a-form-item>
                <a-form-item label="昵称">
                  <a-input v-model:value="editForm.username" placeholder="设置昵称" />
                </a-form-item>
                <a-form-item label="注册时间">
                  <a-input :value="profile.created_at" disabled />
                </a-form-item>
                <a-button type="primary" :loading="saving" @click="saveProfile">保存资料</a-button>
              </a-form>
            </a-card>
          </a-col>

          <a-col :span="12">
            <a-card title="修改密码" size="small">
              <a-form layout="vertical">
                <a-form-item label="当前密码">
                  <a-input-password v-model:value="pwdForm.current" placeholder="当前密码" />
                </a-form-item>
                <a-form-item label="新密码" :rules="[{ min: 6, message: '至少 6 位' }]">
                  <a-input-password v-model:value="pwdForm.newPass" placeholder="新密码" />
                </a-form-item>
                <a-form-item label="确认新密码">
                  <a-input-password v-model:value="pwdForm.confirm" placeholder="确认密码" />
                </a-form-item>
                <a-button type="primary" :loading="savingPwd" @click="savePassword">修改密码</a-button>
              </a-form>
            </a-card>
          </a-col>
        </a-row>

        <!-- 登出 -->
        <div style="margin-top: 16px">
          <a-button danger block @click="handleLogout">退出登录</a-button>
        </div>
      </a-tab-pane>
    </a-tabs>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { getAuthenticatedUser } from '../services/authSession'
import { message, Modal } from 'ant-design-vue'
import { DollarOutlined } from '@ant-design/icons-vue'

const emit = defineEmits(['logout'])

const activeTab = ref('recharge')
const balance = ref(0)
const totalRecharged = ref(0)
const totalConsumed = ref(0)
const packages = ref([])
const selectedPkg = ref(null)
const payMethod = ref('alipay')
const paying = ref(false)
const saving = ref(false)
const savingPwd = ref(false)
const history = ref([])
const costList = ref([])

const editForm = reactive({ username: '' })
const pwdForm = reactive({ current: '', newPass: '', confirm: '' })
const profile = reactive({ id: '', email: '', created_at: '' })

const costColumns = [
  { title: '功能', dataIndex: 'name', key: 'name', width: 180 },
  { title: '扣点', key: 'points', width: 120 },
  { title: '单位', dataIndex: 'unit', key: 'unit', width: 80 },
  { title: '状态', key: 'action', width: 100 },
]

const historyColumns = [
  { title: '类型', key: 'type', width: 90 },
  { title: '积分', key: 'points', width: 90 },
  { title: '余额', key: 'balance', width: 90 },
  { title: '说明', dataIndex: 'description', key: 'description' },
  { title: '时间', dataIndex: 'created_at', key: 'created_at', width: 170 },
]

onMounted(loadData)

async function loadData() {
  await Promise.all([loadBalance(), loadPackages(), loadCostConfig(), loadHistory(), loadProfile()])
}

async function loadBalance() {
  try {
    const r = await window.api.points.getBalance()
    if (r.success) {
      balance.value = r.balance
      totalRecharged.value = r.total_recharged
      totalConsumed.value = r.total_consumed
    }
  } catch {}
}

async function loadPackages() {
  try {
    const r = await window.api.points.getPackages()
    if (r && r.length > 0) packages.value = r
  } catch {}
}

async function loadCostConfig() {
  try {
    const r = await window.api.points.getCostConfig()
    if (r) {
      costList.value = Object.entries(r).map(([k, v]) => ({ key: k, ...v }))
    }
  } catch {}
}

async function loadHistory() {
  try {
    const r = await window.api.points.getHistory(50, 0)
    if (r.success) history.value = r.history
  } catch {}
}

async function loadProfile() {
  try {
    const r = await window.api.user.getProfile()
    const user = getAuthenticatedUser(r)
    if (user) {
      Object.assign(profile, user)
      editForm.username = profile.username || ''
    }
  } catch {}
}

function selectPackage(pkg) {
  selectedPkg.value = selectedPkg.value?.id === pkg.id ? null : pkg
}

function costPerYuan(pkg) {
  return pkg.price_yuan > 0 ? Math.round(pkg.total_points / pkg.price_yuan) : 0
}

async function doPay() {
  if (!selectedPkg.value) return
  paying.value = true
  try {
    // 调用支付模块创建订单
    const r = await window.api.python.call('paymentModule', 'create_hupijiao_order', {
      package_id: selectedPkg.value.id,
      pay_type: payMethod.value,
      user_id: profile.id || null,
    })
    if (!r.success) {
      message.error(r.error || '创建订单失败')
      paying.value = false
      return
    }
    const order = r.data
    message.success(`订单已创建：${order.order_id}，正在打开支付页面...`)
    // 打开支付链接（Electron 走外部浏览器，浏览器预览直接 window.open）
    if (window.api?.file?.openExternal) {
      await window.api.file.openExternal(order.pay_url)
    } else {
      window.open(order.pay_url, '_blank')
    }
    // 轮询订单状态（虎皮椒支付通常 30 秒内完成）
    const finalOrderId = order.order_id
    let pollCount = 0
    const pollTimer = setInterval(async () => {
      pollCount++
      if (pollCount > 60) {  // 最多轮询 3 分钟
        clearInterval(pollTimer)
        message.warning('支付超时，请到历史记录中查看')
        paying.value = false
        return
      }
      try {
        const q = await window.api.python.call('paymentModule', 'query_order', { order_id: finalOrderId })
        if (q.success && q.data?.data?.status === 'OD') {
          clearInterval(pollTimer)
          message.success('支付成功！积分已到账')
          selectedPkg.value = null
          await loadBalance()
          await loadHistory()
          paying.value = false
        }
      } catch {}
    }, 3000)
  } catch (e) {
    message.error(e.message)
    paying.value = false
  }
}

async function saveProfile() {
  saving.value = true
  try {
    const r = await window.api.user.updateProfile({ username: editForm.username })
    if (r.success) {
      profile.username = editForm.username
      message.success('资料已保存')
    } else {
      message.error(r.error || '保存失败')
    }
  } catch (e) { message.error(e.message) }
  saving.value = false
}

async function savePassword() {
  if (pwdForm.newPass !== pwdForm.confirm) {
    message.warning('两次密码不一致')
    return
  }
  savingPwd.value = true
  try {
    const r = await window.api.user.updatePassword({
      currentPassword: pwdForm.current,
      newPassword: pwdForm.newPass,
    })
    if (r.success) {
      message.success('密码已修改')
      pwdForm.current = ''
      pwdForm.newPass = ''
      pwdForm.confirm = ''
    } else {
      message.error(r.data?.error || '修改失败')
    }
  } catch (e) { message.error(e.message) }
  savingPwd.value = false
}

async function handleLogout() {
  Modal.confirm({
    title: '确认退出登录？',
    okText: '退出', okType: 'danger',
    onOk: async () => {
      await window.api.user.logout()
      emit('logout')
    }
  })
}

function typeColor(t) {
  return { recharge: 'green', consume: 'red', refund: 'orange', bonus: 'purple' }[t] || 'default'
}
function typeLabel(t) {
  return { recharge: '充值', consume: '消费', refund: '退款', bonus: '赠送' }[t] || t
}
</script>

<style scoped>
.account-page { max-width: 960px; margin: 0 auto; }

/* ─── 积分英雄卡片 ─── */
.balance-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: linear-gradient(135deg, #1a0a2e, #0d1b2a);
  border: 1px solid rgba(147,51,234,0.3);
  border-radius: 16px;
  padding: 28px 32px;
  margin-bottom: 20px;
}

.balance-label { font-size: 13px; color: rgba(255,255,255,0.4); margin-bottom: 6px; }
.balance-amount { display: flex; align-items: baseline; gap: 6px; margin-bottom: 8px; }
.balance-amount .num { font-size: 42px; font-weight: 800; color: #fff; line-height: 1; }
.balance-amount .unit { font-size: 16px; color: rgba(255,255,255,0.5); }

.balance-stats { display: flex; align-items: center; gap: 12px; }
.stat { display: flex; align-items: center; gap: 4px; }
.stat-num { font-size: 14px; font-weight: 700; }
.stat-label { font-size: 12px; color: rgba(255,255,255,0.35); }
.divider { color: rgba(255,255,255,0.15); }

.recharge-btn {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 16px 28px;
  background: linear-gradient(135deg, #9333ea, #7c3aed);
  border-radius: 12px;
  cursor: pointer;
  transition: all 0.2s;
  color: #fff;
  font-size: 14px;
  font-weight: 600;
}
.recharge-btn:hover { transform: translateY(-2px); box-shadow: 0 8px 24px rgba(147,51,234,0.5); }
.recharge-icon { font-size: 24px; }

/* ─── 套餐卡片 ─── */
.packages-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
  gap: 12px;
  margin-bottom: 20px;
}

.pkg-card {
  background: rgba(255,255,255,0.04);
  border: 1px solid rgba(255,255,255,0.08);
  border-radius: 12px;
  padding: 20px 16px;
  text-align: center;
  cursor: pointer;
  transition: all 0.2s;
  position: relative;
}
.pkg-card:hover { border-color: #9333ea; background: rgba(147,51,234,0.08); transform: translateY(-2px); }
.pkg-card.recommended { border-color: #9333ea; background: rgba(147,51,234,0.12); }
.pkg-card.recommended::after {
  content: '推荐';
  position: absolute; top: -1px; right: 12px;
  background: #9333ea; color: #fff;
  font-size: 10px; font-weight: 700;
  padding: 2px 8px; border-radius: 0 0 6px 6px;
}

.pkg-name { font-size: 12px; color: rgba(255,255,255,0.4); margin-bottom: 8px; }
.pkg-points { font-size: 22px; font-weight: 800; color: #fff; margin-bottom: 4px; }
.pkg-unit { font-size: 12px; color: rgba(255,255,255,0.4); font-weight: 400; margin-left: 2px; }
.pkg-breakdown { font-size: 11px; color: rgba(255,255,255,0.3); margin-bottom: 8px; display: flex; flex-direction: column; gap: 2px; }
.pkg-breakdown .bonus { color: #22c55e; }
.pkg-price { font-size: 16px; font-weight: 700; color: #fff; }
.pkg-per { font-size: 10px; color: rgba(255,255,255,0.3); }

/* ─── 充值确认 ─── */
.recharge-confirm {
  background: rgba(255,255,255,0.03);
  border: 1px solid rgba(255,255,255,0.06);
  border-radius: 12px;
  padding: 20px;
  margin-bottom: 20px;
}
.confirm-info { margin-bottom: 20px; }
.confirm-row {
  display: flex; justify-content: space-between; align-items: center;
  padding: 10px 0;
  border-bottom: 1px solid rgba(255,255,255,0.05);
}
.confirm-row .label { color: rgba(255,255,255,0.5); font-size: 13px; }
.confirm-row .value { color: #fff; font-size: 14px; font-weight: 500; }
.confirm-row .value.accent { color: #9333ea; font-weight: 700; }
.confirm-row .value.large { font-size: 20px; }

.pay-methods { margin-bottom: 20px; }
.pay-label { font-size: 13px; color: rgba(255,255,255,0.5); margin-bottom: 10px; }
.pay-options { display: flex; gap: 12px; }
.pay-option {
  flex: 1; display: flex; align-items: center; gap: 8px;
  padding: 12px 16px; border-radius: 8px;
  cursor: pointer; border: 1px solid rgba(255,255,255,0.1);
  background: rgba(255,255,255,0.03); transition: all 0.2s;
}
.pay-option:hover { border-color: #9333ea; }
.pay-option.selected { border-color: #9333ea; background: rgba(147,51,234,0.1); }
.pay-icon { width: 28px; height: 28px; border-radius: 6px; display: flex; align-items: center; justify-content: center; font-size: 13px; font-weight: 700; color: #fff; }
.pay-icon.alipay { background: #1677ff; }
.pay-icon.wechat { background: #07c160; }
.pay-option span { font-size: 13px; color: #fff; }

.pay-actions {}
.pay-note { text-align: center; font-size: 12px; color: rgba(255,255,255,0.3); margin-top: 10px; }
.select-hint { text-align: center; color: rgba(255,255,255,0.3); padding: 40px; font-size: 14px; }

/* ─── 扣点表格 ─── */
.cost-table { margin-top: 8px; }
.cost-tag { color: #f59e0b; font-weight: 600; }
.free-tag { color: #22c55e; font-weight: 600; }

/* ─── Tabs ─── */
.main-tabs :deep(.ant-tabs-nav) { margin-bottom: 16px !important; }
.main-tabs :deep(.ant-tabs-tab) { font-size: 14px !important; }
</style>
