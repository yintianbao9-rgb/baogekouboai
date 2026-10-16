<template>
  <!-- 登录页独立渲染 -->
  <div v-if="!authChecked" class="app-boot" aria-label="正在检查登录状态" />
  <router-view v-else-if="!isLoggedIn" @login-success="onLoginSuccess" />

  <!-- 主应用 -->
  <div v-else class="app-shell" :class="{ 'macos-titlebar': isMacOS }">
    <!-- 顶部标题栏 -->
    <header class="app-header">
      <div class="header-left">
        <div class="app-logo">
          <img v-if="appLogo" :src="appLogo" class="logo-img" />
          <span class="logo-text">宝哥智能体</span>
        </div>
      </div>

      <div v-if="!LOCAL_ONLY_MODE" class="header-center">
        <!-- 积分余额 -->
        <div class="points-indicator" @click="goAccount" :class="{ low: pointsBalance > 0 && pointsBalance < 10 }">
          <DollarOutlined class="points-icon" />
          <span class="points-label">{{ pointsBalance.toLocaleString() }} 积分</span>
        </div>
      </div>

      <div class="header-right">
        <!-- 用户信息 -->
        <a-dropdown>
          <div class="user-section">
            <div class="user-avatar">{{ avatarLetter }}</div>
            <span class="user-name">{{ user.username || user.email }}</span>
            <DownOutlined class="dropdown-icon" />
          </div>
          <template #overlay>
            <a-menu>
              <a-menu-item v-if="!LOCAL_ONLY_MODE" key="account" @click="goAccount">
                <UserOutlined /> 账号设置
              </a-menu-item>
              <a-menu-item key="settings" @click="goSettings">
                <SettingOutlined /> 系统设置
              </a-menu-item>
              <a-menu-divider v-if="!LOCAL_ONLY_MODE" />
              <a-menu-item v-if="!LOCAL_ONLY_MODE" key="logout" @click="handleLogout" danger>
                <LogoutOutlined /> 退出登录
              </a-menu-item>
              <a-menu-item v-else key="close" @click="close">
                关闭应用
              </a-menu-item>
            </a-menu>
          </template>
        </a-dropdown>

        <!-- 窗口控制 -->
        <div class="window-controls">
          <button class="ctrl-btn" @click="minimize" title="最小化">─</button>
          <button class="ctrl-btn" @click="maximize" title="最大化">☐</button>
          <button class="ctrl-btn close" @click="close" title="关闭">✕</button>
        </div>
      </div>
    </header>

    <!-- 主体区域 -->
    <div class="app-body">
      <!-- 侧边栏 -->
      <nav class="app-sider">
        <div
          v-for="item in navItems"
          :key="item.path"
          class="nav-item"
          :class="{ active: currentRoute === item.path }"
          @click="router.push(item.path)"
          :title="item.label"
        >
          <component :is="item.icon" class="nav-icon" />
          <span class="nav-label">{{ item.label }}</span>
        </div>

        <div class="nav-spacer" />

        <!-- 底部固定 -->
        <div class="nav-bottom">
          <div
            v-if="!LOCAL_ONLY_MODE"
            class="nav-item"
            :class="{ active: currentRoute === '/settings' }"
            @click="goSettings"
            title="设置"
          >
            <SettingOutlined class="nav-icon" />
          </div>
          <div
            class="nav-item"
            @click="goAccount"
            title="账号"
          >
            <UserOutlined class="nav-icon" />
          </div>
        </div>
      </nav>

      <!-- 内容区 -->
      <main class="app-content">
        <router-view />
      </main>
    </div>

    <!-- 新手引导（首次登录显示一次） -->
    <GuideTour v-if="showGuide" @done="showGuide = false" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import GuideTour from './views/GuideTour.vue'
const showGuide = ref(false)
import { useRouter, useRoute } from 'vue-router'
import {
  CrownOutlined, DownOutlined, UserOutlined, SettingOutlined, LogoutOutlined,
  DollarOutlined,
  HomeOutlined, VideoCameraOutlined, AudioOutlined, RobotOutlined,
  FolderOutlined, PlaySquareOutlined, ThunderboltOutlined, ApiOutlined
} from '@ant-design/icons-vue'
import { Modal, message } from 'ant-design-vue'
import { getAuthenticatedUser } from './services/authSession'
import { LOCAL_DESKTOP_USER, LOCAL_ONLY_MODE } from './config/runtimeMode'

const router = useRouter()
const route = useRoute()

const isLoggedIn = ref(false)
const authChecked = ref(false)
// Electron uses native traffic-light buttons on macOS; reserve their title-bar area.
const isMacOS = /Macintosh|Mac OS X/.test(navigator.userAgent)
const user = ref({ id: '', email: '', username: '', is_vip: false, vip_expire_at: null })
const pointsBalance = ref(0)

const appLogo = null

const navItems = [
  { path: '/', label: '创作台', icon: HomeOutlined },
  { path: '/digital-human', label: '数字人', icon: RobotOutlined },
  { path: '/voice-clone', label: '声音克隆', icon: AudioOutlined },
  { path: '/open-providers', label: '开放接口', icon: ApiOutlined },
  { path: '/video-compose', label: '视频合成', icon: PlaySquareOutlined },
  { path: '/material', label: '素材管理', icon: FolderOutlined },
  { path: '/task', label: '任务中心', icon: ThunderboltOutlined },
]

const currentRoute = computed(() => route.path)

const avatarLetter = computed(() => {
  const name = user.value.username || user.value.email || 'U'
  return name.charAt(0).toUpperCase()
})


onMounted(checkLogin)

async function checkLogin() {
  if (LOCAL_ONLY_MODE) {
    user.value = LOCAL_DESKTOP_USER
    isLoggedIn.value = true
    authChecked.value = true
    document.documentElement.dataset.qingyuAuthState = 'local'
    if (route.path === '/login') router.replace('/')
    return
  }
  if (import.meta.env.DEV && !window.api) {
    user.value = { id: 'dev-preview', email: 'preview@local.dev', username: '预览用户', is_vip: true }
    pointsBalance.value = 9999
    isLoggedIn.value = true
    authChecked.value = true
    document.documentElement.dataset.qingyuAuthState = 'authenticated'
    if (route.path === '/login') router.replace('/')
    return
  }

  try {
    const r = await window.api.user.getProfile()
    const authenticatedUser = getAuthenticatedUser(r)
    isLoggedIn.value = !!authenticatedUser
    if (authenticatedUser) {
      user.value = authenticatedUser
      // 检查是否首次使用（从未看过引导）
      const seenGuide = await window.api.config.get('seen_guide')
      if (!seenGuide) {
        showGuide.value = true
        await window.api.config.set('seen_guide', 'true')
      }
    } else {
      await window.api.user.logout()
      if (route.path !== '/login') router.replace('/login')
    }
  } catch {
    isLoggedIn.value = false
    if (route.path !== '/login') router.replace('/login')
  } finally {
    authChecked.value = true
    document.documentElement.dataset.qingyuAuthState = isLoggedIn.value ? 'authenticated' : 'login'
  }
}

function onLoginSuccess(userData) {
  user.value = userData
  isLoggedIn.value = true
  authChecked.value = true
  document.documentElement.dataset.qingyuAuthState = 'authenticated'
  router.push('/')
  loadPoints()
}

async function loadPoints() {
  try {
    const r = await window.api.points.getBalance()
    if (r.success) pointsBalance.value = r.balance
  } catch {}
}

function goAccount() { router.push('/account') }
function goSettings() { router.push('/settings') }

async function handleLogout() {
  Modal.confirm({
    title: '确认退出登录？',
    okText: '退出', okType: 'danger',
    onOk: async () => {
      await window.api.user.logout()
      isLoggedIn.value = false
      document.documentElement.dataset.qingyuAuthState = 'login'
      user.value = {}
      pointsBalance.value = 0
      router.push('/login')
    }
  })
}

async function minimize() { window.api.window.minimize() }
async function maximize() { window.api.window.maximize() }
async function close() { window.api.window.close() }
</script>

<style>
:root {
  --header-h: 52px;
  --sider-w: 64px;
  --bg-primary: #0d1117;
  --bg-secondary: #161b22;
  --bg-card: #1c2128;
  --text-primary: #e6edf3;
  --text-secondary: #8b949e;
  --border: rgba(255,255,255,0.08);
  --purple: #9333ea;
  --purple-glow: rgba(147,51,234,0.25);
  --green: #22c55e;
}

* { margin: 0; padding: 0; box-sizing: border-box; }

body {
  background: var(--bg-primary);
  color: var(--text-primary);
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
  overflow: hidden;
  user-select: none;
}

.app-shell {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: var(--bg-primary);
}

.app-boot {
  height: 100vh;
  background: var(--bg-primary);
}

/* ─── Header ─────────────────────────────── */
.app-header {
  height: var(--header-h);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 12px;
  background: var(--bg-secondary);
  border-bottom: 1px solid var(--border);
  -webkit-app-region: drag;
  flex-shrink: 0;
}

/* `hiddenInset` leaves the macOS traffic lights over web content. */
.macos-titlebar .app-header {
  padding-left: 86px;
}

.header-left, .header-center, .header-right {
  display: flex;
  align-items: center;
  gap: 12px;
  -webkit-app-region: no-drag;
}

.app-logo {
  display: flex;
  align-items: center;
  gap: 8px;
}
.logo-img { width: 28px; height: 28px; border-radius: 6px; }
.logo-text {
  font-size: 14px;
  font-weight: 700;
  background: linear-gradient(135deg, #9333ea, #3b82f6);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
}

.points-indicator {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 12px;
  border-radius: 20px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  border: 1px solid rgba(255,255,255,0.1);
  color: var(--text-secondary);
  transition: all 0.2s;
}
.vip-indicator:hover { border-color: #f59e0b; color: #f59e0b; }
.points-indicator.low {
  background: rgba(245, 158, 11, 0.1);
  border-color: rgba(245, 158, 11, 0.3);
  color: #f59e0b;
}
.vip-label { }
.vip-label.free { color: var(--text-secondary); }

.user-section {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 10px;
  border-radius: 8px;
  cursor: pointer;
  transition: background 0.2s;
}
.user-section:hover { background: rgba(255,255,255,0.06); }

.user-avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  font-weight: 700;
  background: linear-gradient(135deg, var(--purple), #3b82f6);
  color: #fff;
  flex-shrink: 0;
}

.user-name {
  font-size: 13px;
  color: var(--text-primary);
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.dropdown-icon { font-size: 10px; color: var(--text-secondary); }

.window-controls { display: flex; gap: 2px; margin-left: 8px; }
.ctrl-btn {
  width: 32px; height: 28px;
  border: none; background: transparent;
  color: var(--text-secondary);
  font-size: 11px; cursor: pointer;
  border-radius: 4px; transition: all 0.15s;
  display: flex; align-items: center; justify-content: center;
}
.ctrl-btn:hover { background: rgba(255,255,255,0.1); color: var(--text-primary); }
.ctrl-btn.close:hover { background: #ef4444; color: #fff; }

/* ─── Body ──────────────────────────────── */
.app-body {
  display: flex;
  flex: 1;
  overflow: hidden;
}

/* ─── Sider ────────────────────────────── */
.app-sider {
  width: var(--sider-w);
  background: var(--bg-secondary);
  border-right: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 12px 0;
  flex-shrink: 0;
  overflow-y: auto;
}

.nav-item {
  width: 48px;
  height: 48px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 3px;
  border-radius: 12px;
  cursor: pointer;
  transition: all 0.2s cubic-bezier(0.4,0,0.2,1);
  color: var(--text-secondary);
  margin-bottom: 4px;
  position: relative;
}

.nav-item:hover {
  background: rgba(147,51,234,0.15);
  color: var(--text-primary);
  transform: scale(1.05);
}

.nav-item.active {
  background: linear-gradient(135deg, rgba(147,51,234,0.3), rgba(59,130,246,0.2));
  color: var(--text-primary);
  box-shadow: 0 2px 12px var(--purple-glow);
}

.nav-item.active::before {
  content: '';
  position: absolute;
  left: -8px;
  top: 50%;
  transform: translateY(-50%);
  width: 3px;
  height: 60%;
  background: linear-gradient(180deg, var(--purple), #3b82f6);
  border-radius: 0 3px 3px 0;
}

.nav-icon { font-size: 20px; }
.nav-label {
  font-size: 9px;
  font-weight: 500;
  text-align: center;
  line-height: 1;
  max-width: 44px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.nav-spacer { flex: 1; }
.nav-bottom { display: flex; flex-direction: column; gap: 4px; }

/* ─── Content ────────────────────────────── */
.app-content {
  flex: 1;
  overflow-y: auto;
  background: var(--bg-primary);
  padding: 0;
}

/* Scrollbar */
.app-content::-webkit-scrollbar { width: 5px; }
.app-content::-webkit-scrollbar-track { background: transparent; }
.app-content::-webkit-scrollbar-thumb {
  background: linear-gradient(180deg, var(--purple), #3b82f6);
  border-radius: 3px;
}

/* Ant overrides */
.ant-dropdown-menu {
  background: var(--bg-card) !important;
  border: 1px solid var(--border) !important;
  border-radius: 10px !important;
  box-shadow: 0 8px 32px rgba(0,0,0,0.4) !important;
  padding: 6px !important;
}
.ant-dropdown-menu-item {
  border-radius: 6px !important;
  font-size: 13px !important;
  color: var(--text-primary) !important;
  padding: 10px 14px !important;
}
.ant-dropdown-menu-item:hover {
  background: rgba(147,51,234,0.15) !important;
}
.ant-dropdown-menu-item-danger { color: #ef4444 !important; }
</style>
