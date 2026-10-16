import { createRouter, createWebHashHistory } from 'vue-router'
import { getAuthenticatedUser } from '../services/authSession'
import { LOCAL_ONLY_MODE } from '../config/runtimeMode'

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
    path: '/open-providers',
    name: 'OpenProviders',
    component: () => import('../views/OpenProviders.vue'),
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

async function clearInvalidSession() {
  try { await window.api.user.logout() } catch {}
}

router.beforeEach(async (to) => {
  // Local desktop usage must not depend on an account service or activation.
  if (LOCAL_ONLY_MODE) return true
  if (import.meta.env.DEV && !window.api) return true
  if (to.meta.requiresAuth) {
    try {
      const profile = await window.api.user.getProfile()
      if (!getAuthenticatedUser(profile)) {
        await clearInvalidSession()
        return { name: 'Login' }
      }
      try {
        const r = await window.api.points.getBalance()
        if (r.success) {
          await window.api.config.set('cache_points_balance', String(r.balance))
        }
      } catch {}
    } catch {
      await clearInvalidSession()
      return { name: 'Login' }
    }
  }
})

export default router
