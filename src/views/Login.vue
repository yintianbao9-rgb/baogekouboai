<template>
  <div class="login-page">
    <!-- 背景动效 -->
    <div class="bg-gradient"></div>

    <div class="login-card">
      <!-- Logo -->
      <div class="login-logo">
        <img v-if="appLogo" :src="appLogo" class="logo-img" />
        <div v-else class="logo-text">{{ appName }}</div>
      </div>

      <!-- Tab 切换 -->
      <div class="tab-bar">
        <button
          class="tab-btn"
          :class="{ active: activeTab === 'login' }"
          @click="activeTab = 'login'"
        >登录</button>
        <button
          class="tab-btn"
          :class="{ active: activeTab === 'register' }"
          @click="activeTab = 'register'"
        >注册</button>
      </div>

      <!-- 登录表单 -->
      <a-form v-if="activeTab === 'login'" layout="vertical" @finish="handleLogin">
        <a-form-item name="email" :rules="[{ required: true, message: '请输入邮箱' }]">
          <a-input v-model:value="loginForm.email" placeholder="邮箱地址" size="large">
            <template #prefix><MailOutlined /></template>
          </a-input>
        </a-form-item>
        <a-form-item name="password" :rules="[{ required: true, message: '请输入密码' }]">
          <a-input-password v-model:value="loginForm.password" placeholder="密码" size="large">
            <template #prefix><LockOutlined /></template>
          </a-input-password>
        </a-form-item>

        <div class="forgot-row">
          <a-button type="link" size="small" @click="activeTab = 'reset'" class="forgot-link">
            忘记密码？
          </a-button>
        </div>

        <a-button type="primary" html-type="submit" size="large" block :loading="loading">
          登录
        </a-button>
      </a-form>

      <!-- 注册表单 -->
      <a-form v-else layout="vertical" @finish="handleRegister">
        <a-form-item name="email" :rules="emailRules">
          <a-input v-model:value="regForm.email" placeholder="邮箱地址（作为账号）" size="large">
            <template #prefix><MailOutlined /></template>
          </a-input>
        </a-form-item>
        <a-form-item name="username">
          <a-input v-model:value="regForm.username" placeholder="昵称（选填）" size="large">
            <template #prefix><UserOutlined /></template>
          </a-input>
        </a-form-item>
        <a-form-item name="password" :rules="[{ required: true, min: 6, message: '密码至少 6 位' }]">
          <a-input-password v-model:value="regForm.password" placeholder="设置密码（至少6位）" size="large">
            <template #prefix><LockOutlined /></template>
          </a-input-password>
        </a-form-item>
        <a-form-item name="confirm" :rules="[{ validator: validateConfirm }]">
          <a-input-password v-model:value="regForm.confirm" placeholder="确认密码" size="large">
            <template #prefix><LockOutlined /></template>
          </a-input-password>
        </a-form-item>

        <a-button type="primary" html-type="submit" size="large" block :loading="loading">
          注册并登录
        </a-button>
      </a-form>

      <!-- 激活码激活（所有 Tab 可见） -->
      <div class="activate-section">
        <div class="activate-divider">
          <span>或激活会员</span>
        </div>
        <a-form layout="vertical" @finish="handleActivate">
          <a-form-item>
            <a-input
              v-model:value="activateCode"
              placeholder="激活码（XXXX-XXXX-XXXX-XXXX）"
              allow-clear
              size="large"
            >
              <template #prefix><GiftOutlined /></template>
            </a-input>
          </a-form-item>
          <a-button block :loading="activating" :disabled="!isLoggedIn">
            {{ isLoggedIn ? '激活会员' : '登录后激活' }}
          </a-button>
          <div v-if="!isLoggedIn" class="activate-hint">
            请先登录后再激活，或先注册账号
          </div>
        </a-form>
      </div>

      <!-- 错误提示 -->
      <a-alert v-if="errorMsg" :message="errorMsg" type="error" show-icon closable class="mt-16" />
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { getAuthenticatedUser } from '../services/authSession'
import { message } from 'ant-design-vue'
import { MailOutlined, LockOutlined, UserOutlined, GiftOutlined } from '@ant-design/icons-vue'

const emit = defineEmits(['login-success'])

const activeTab = ref('login')
const loading = ref(false)
const activating = ref(false)
const errorMsg = ref('')
const activateCode = ref('')
const isLoggedIn = ref(false)

const loginForm = reactive({ email: '', password: '' })
const regForm = reactive({ email: '', username: '', password: '', confirm: '' })

const appName = '宝哥智能体'
const appLogo = null  // 可替换为 logo 路径

const emailRules = [
  { required: true, message: '请输入邮箱' },
  { type: 'email', message: '请输入有效邮箱' }
]

onMounted(async () => {
  try {
    const profile = await window.api.user.getProfile()
    if (getAuthenticatedUser(profile)) {
      isLoggedIn.value = true
    }
  } catch {}
})

function validateConfirm(rule, value) {
  if (value !== regForm.password) {
    return Promise.reject('两次密码不一致')
  }
  return Promise.resolve()
}

async function handleLogin() {
  errorMsg.value = ''
  loading.value = true
  try {
    const r = await window.api.user.login(loginForm.email, loginForm.password)
    if (r.success && r.data?.success) {
      message.success('登录成功')
      emit('login-success', r.data.user)
    } else {
      errorMsg.value = r.data?.error || '登录失败'
    }
  } catch (e) {
    errorMsg.value = e.message
  }
  loading.value = false
}

async function handleRegister() {
  errorMsg.value = ''
  loading.value = true
  try {
    const r = await window.api.user.register(
      regForm.email,
      regForm.password,
      regForm.username
    )
    if (r.success && r.data?.success) {
      message.success('注册成功，已自动登录')
      emit('login-success', r.data.user)
    } else {
      errorMsg.value = r.data?.error || '注册失败'
    }
  } catch (e) {
    errorMsg.value = e.message
  }
  loading.value = false
}

async function handleActivate() {
  if (!activateCode.value.trim()) {
    message.warning('请输入激活码')
    return
  }
  activating.value = true
  try {
    const r = await window.api.user.activate(activateCode.value.trim())
    if (r.success && r.data?.success) {
      const { plan_name, days, expire_at } = r.data
      message.success(`激活成功！${plan_name} ${days}天，到期 ${expire_at}`)
      activateCode.value = ''
      // 刷新登录状态
      const profile = await window.api.user.getProfile()
      const user = getAuthenticatedUser(profile)
      if (user) {
        emit('login-success', user)
      }
    } else {
      message.error(r.data?.error || '激活失败')
    }
  } catch (e) {
    message.error(e.message)
  }
  activating.value = false
}
</script>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--bg-primary, #0d1117);
  position: relative;
  overflow: hidden;
}

.bg-gradient {
  position: absolute;
  inset: 0;
  background:
    radial-gradient(ellipse at 20% 50%, rgba(147, 51, 234, 0.15) 0%, transparent 50%),
    radial-gradient(ellipse at 80% 20%, rgba(59, 130, 246, 0.1) 0%, transparent 50%),
    radial-gradient(ellipse at 50% 80%, rgba(236, 72, 153, 0.08) 0%, transparent 50%);
  pointer-events: none;
}

.login-card {
  width: 100%;
  max-width: 400px;
  background: rgba(22, 27, 34, 0.95);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 16px;
  padding: 40px 36px;
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.4);
  position: relative;
  z-index: 1;
  backdrop-filter: blur(10px);
}

.login-logo {
  text-align: center;
  margin-bottom: 28px;
}

.logo-img {
  width: 64px;
  height: 64px;
  object-fit: contain;
  border-radius: 12px;
}

.logo-text {
  font-size: 22px;
  font-weight: 700;
  background: linear-gradient(135deg, #9333ea, #3b82f6);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
}

.tab-bar {
  display: flex;
  background: rgba(255, 255, 255, 0.05);
  border-radius: 10px;
  padding: 4px;
  margin-bottom: 24px;
}

.tab-btn {
  flex: 1;
  padding: 10px;
  border: none;
  background: transparent;
  color: rgba(255, 255, 255, 0.5);
  font-size: 15px;
  font-weight: 500;
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.2s;
}

.tab-btn.active {
  background: rgba(147, 51, 234, 0.3);
  color: #fff;
  box-shadow: 0 2px 8px rgba(147, 51, 234, 0.3);
}

.forgot-row {
  text-align: right;
  margin-bottom: 16px;
}

.forgot-link {
  color: rgba(255, 255, 255, 0.4) !important;
  font-size: 13px !important;
  padding: 0 !important;
}

.forgot-link:hover {
  color: #9333ea !important;
}

.activate-section {
  margin-top: 24px;
}

.activate-divider {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
  color: rgba(255, 255, 255, 0.35);
  font-size: 12px;
}

.activate-divider::before,
.activate-divider::after {
  content: '';
  flex: 1;
  height: 1px;
  background: rgba(255, 255, 255, 0.08);
}

.activate-hint {
  text-align: center;
  font-size: 11px;
  color: rgba(255, 255, 255, 0.3);
  margin-top: 6px;
}

.mt-16 {
  margin-top: 16px;
}

/* Ant Design overrides */
:deep(.ant-input-affix-wrapper),
:deep(.ant-input) {
  background: rgba(255, 255, 255, 0.05) !important;
  border-color: rgba(255, 255, 255, 0.1) !important;
  color: #fff !important;
  border-radius: 10px !important;
  font-size: 14px !important;
}

:deep(.ant-input-affix-wrapper .ant-input) {
  height: auto !important;
  padding: 0 !important;
  border: 0 !important;
  border-radius: 0 !important;
  background: transparent !important;
  box-shadow: none !important;
}

:deep(.ant-input:focus),
:deep(.ant-input-affix-wrapper-focused) {
  border-color: #9333ea !important;
  box-shadow: 0 0 0 2px rgba(147, 51, 234, 0.15) !important;
}

:deep(.ant-input-affix-wrapper-focused .ant-input) {
  box-shadow: none !important;
}

:deep(.ant-input-prefix) {
  color: rgba(255, 255, 255, 0.35) !important;
  margin-right: 8px !important;
}

:deep(.ant-btn-primary) {
  background: linear-gradient(135deg, #9333ea, #7c3aed) !important;
  border: none !important;
  border-radius: 10px !important;
  font-size: 15px !important;
  height: 44px !important;
  font-weight: 600 !important;
  transition: all 0.2s !important;
}

:deep(.ant-btn-primary:hover) {
  opacity: 0.9 !important;
  transform: translateY(-1px) !important;
  box-shadow: 0 4px 16px rgba(147, 51, 234, 0.4) !important;
}

:deep(.ant-form-item) {
  margin-bottom: 16px !important;
}

:deep(.ant-alert-error) {
  background: rgba(239, 68, 68, 0.1) !important;
  border-color: rgba(239, 68, 68, 0.3) !important;
  border-radius: 10px !important;
}
</style>
