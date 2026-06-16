import { createRouter, createWebHashHistory } from 'vue-router'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/Login.vue'),
  },
  {
    path: '/',
    name: 'Home',
    component: () => import('../views/VideoParser.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/digital-human',
    name: 'DigitalHuman',
    component: () => import('../views/DigitalHuman.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/voice-clone',
    name: 'VoiceClone',
    component: () => import('../views/VoiceClone.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/video-compose',
    name: 'VideoCompose',
    component: () => import('../views/VideoCompose.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/material',
    name: 'Material',
    component: () => import('../views/Material.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/task',
    name: 'Task',
    component: () => import('../views/TaskHistory.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/task-old',
    name: 'TaskOld',
    component: () => import('../views/Task.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/account',
    name: 'Account',
    component: () => import('../views/Account.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/settings',
    name: 'Settings',
    component: () => import('../views/Settings.vue'),
    meta: { requiresAuth: true },
  },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
})

// 路由守卫：检查登录状态
router.beforeEach(async (to, from) => {
  if (import.meta.env.DEV && !window.api) return true

  if (to.meta.requiresAuth) {
    try {
      const profile = await window.api.user.getProfile()
      if (!profile.success) {
        return { name: 'Login' }
      }
      // 刷新积分余额
      try {
        const r = await window.api.points.getBalance()
        if (r.success) {
          // 通过 provide/inject 或 store 共享，这里用 config 临时存储
          await window.api.config.set('cache_points_balance', String(r.balance))
        }
      } catch {}
    } catch {
      return { name: 'Login' }
    }
  }
})

export default router
