/**
 * Workflow State Machine (C2)
 *
 * 主工作台状态机 - 与 3.3 节对应:
 *   idle
 *   parsing
 *   transcript_ready
 *   rewriting
 *   script_ready
 *   synthesizing
 *   audio_ready
 *   avatar_submitting
 *   avatar_queued
 *   avatar_generating
 *   avatar_ready
 *   composing
 *   video_ready
 *   exported
 *   failed
 *
 * 提供:
 *   - getInitialState() / STATES 列表
 *   - transition(state, action) - 状态推进
 *   - saveWorkflow(state) / loadWorkflow() - localStorage 持久化(刷新页面可恢复)
 *   - hasActiveAvatarTask(state) - 防止重复提交
 *   - runPipeline() - 自动模式真实执行下一步
 *
 * 注意:本文件是 *纯逻辑*, 不直接调用 IPC;具体执行步骤由 VideoParser.vue 注入。
 */
import { call, queueSubmit, queueStatus, queueList, BackendError } from './backendClient.js'

export const STATES = Object.freeze({
  IDLE: 'idle',
  PARSING: 'parsing',
  TRANSCRIPT_READY: 'transcript_ready',
  REWRITING: 'rewriting',
  SCRIPT_READY: 'script_ready',
  SYNTHESIZING: 'synthesizing',
  AUDIO_READY: 'audio_ready',
  AVATAR_SUBMITTING: 'avatar_submitting',
  AVATAR_QUEUED: 'avatar_queued',
  AVATAR_GENERATING: 'avatar_generating',
  AVATAR_READY: 'avatar_ready',
  COMPOSING: 'composing',
  VIDEO_READY: 'video_ready',
  EXPORTED: 'exported',
  FAILED: 'failed',
})

export const STEP_ORDER = [
  STATES.IDLE,
  STATES.TRANSCRIPT_READY,
  STATES.SCRIPT_READY,
  STATES.AUDIO_READY,
  STATES.AVATAR_READY,
  STATES.VIDEO_READY,
  STATES.EXPORTED,
]

const STORAGE_KEY = 'qingyu_workflow_state_v1'

export function getInitialState() {
  return {
    state: STATES.IDLE,
    project_id: '',
    source_text: '',
    script_text: '',
    audio_path: '',
    audio_duration: 0,
    avatar_task_id: '',     // 关键:同一时间只能有一个活动 task
    avatar_provider_job_id: '',
    avatar_video_path: '',
    final_video_path: '',
    last_error: '',
    updated_at: new Date().toISOString(),
  }
}

/**
 * transition: 给定当前 state 和 action,返回下一个 state。
 * 简单表驱动;若 action 不允许则抛错。
 */
const TRANSITIONS = {
  [STATES.IDLE]: {
    PARSE_OK: STATES.TRANSCRIPT_READY,
    FAIL: STATES.FAILED,
  },
  [STATES.TRANSCRIPT_READY]: {
    REWRITE_OK: STATES.SCRIPT_READY,
    FAIL: STATES.FAILED,
  },
  [STATES.SCRIPT_READY]: {
    TTS_OK: STATES.AUDIO_READY,
    FAIL: STATES.FAILED,
  },
  [STATES.AUDIO_READY]: {
    AVATAR_SUBMIT: STATES.AVATAR_QUEUED,
    FAIL: STATES.FAILED,
  },
  [STATES.AVATAR_QUEUED]: {
    POLL_RUNNING: STATES.AVATAR_GENERATING,
    AVATAR_DONE: STATES.AVATAR_READY,
    FAIL: STATES.FAILED,
  },
  [STATES.AVATAR_GENERATING]: {
    AVATAR_DONE: STATES.AVATAR_READY,
    FAIL: STATES.FAILED,
  },
  [STATES.AVATAR_READY]: {
    COMPOSE_OK: STATES.VIDEO_READY,
    FAIL: STATES.FAILED,
  },
  [STATES.VIDEO_READY]: {
    EXPORT_OK: STATES.EXPORTED,
  },
  [STATES.FAILED]: {
    RETRY: STATES.IDLE,
  },
}

export function transition(current, action) {
  const next = TRANSITIONS[current]?.[action]
  if (!next) {
    throw new Error(`Illegal transition: ${current} + ${action}`)
  }
  return next
}

/**
 * 持久化(浏览器侧 localStorage;Electron 侧同样用 localStorage 也兼容)。
 */
export function saveWorkflow(state) {
  try {
    const toSave = { ...state, updated_at: new Date().toISOString() }
    localStorage.setItem(STORAGE_KEY, JSON.stringify(toSave))
    return true
  } catch {
    return false
  }
}

export function loadWorkflow() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object') return null
    return parsed
  } catch {
    return null
  }
}

export function clearWorkflow() {
  try { localStorage.removeItem(STORAGE_KEY) } catch {}
}

/**
 * C2 验收:同一项目最多只有一个活动 HeyGen task_id。
 * 入参 activeTaskIds 是当前在 running/queued 的 task 列表(从 queue.list 拿)。
 */
export function hasActiveAvatarTask(state, activeTaskIds = []) {
  if (!state.avatar_task_id) return false
  return activeTaskIds.includes(state.avatar_task_id)
}

/**
 * 恢复策略:刷新页面后,根据持久化 state 自动决定:
 *   - AVATAR_QUEUED / AVATAR_GENERATING → 继续轮询
 *   - AVATAR_READY → 不重提,直接进入合成
 *   - AUDIO_READY → 不重跑 TTS
 *   - SCRIPT_READY → 不重提 LLM
 */
export function resumePlan(state) {
  if (!state || state.state === STATES.IDLE) return { action: 'noop' }
  switch (state.state) {
    case STATES.AVATAR_QUEUED:
    case STATES.AVATAR_GENERATING:
      return { action: 'resume_poll', task_id: state.avatar_task_id }
    case STATES.AVATAR_READY:
      return { action: 'compose', audio_path: state.audio_path, avatar_video: state.avatar_video_path }
    case STATES.AUDIO_READY:
      return { action: 'submit_avatar' }
    default:
      return { action: 'noop' }
  }
}

/**
 * runPipeline - 自动模式真实执行下一步 (C2 验收 #2)
 *
 * 入参 steps 是一组命名函数(step1..step7),它们返回更新后的 state。
 * pipeline 顺序执行,失败就停在 FAILED,允许从失败步骤重试。
 *
 * @param {object} state 当前 workflow state
 * @param {object} ctx   { steps: { parse, rewrite, tts, submitAvatar, compose, export }, onUpdate }
 */
export async function runPipeline(state, ctx) {
  const { steps, onUpdate } = ctx
  let cur = { ...state }
  async function go(label, fn) {
    if (onUpdate) onUpdate({ ...cur, last_error: '', state: `running:${label}` })
    try {
      const patch = await fn(cur)
      cur = { ...cur, ...patch, last_error: '' }
      saveWorkflow(cur)
      if (onUpdate) onUpdate(cur)
      return cur
    } catch (e) {
      cur = { ...cur, state: STATES.FAILED, last_error: e.message || String(e) }
      saveWorkflow(cur)
      if (onUpdate) onUpdate(cur)
      throw e
    }
  }

  // 跳过已完成步骤,从下一步开始
  if (cur.state === STATES.IDLE || cur.state === STATES.FAILED) {
    cur = await go('parse', steps.parse)
  }
  if (cur.state === STATES.TRANSCRIPT_READY) {
    cur = await go('rewrite', steps.rewrite)
  }
  if (cur.state === STATES.SCRIPT_READY) {
    cur = await go('tts', steps.tts)
  }
  if (cur.state === STATES.AUDIO_READY) {
    cur = await go('submitAvatar', steps.submitAvatar)
  }
  if (cur.state === STATES.AVATAR_QUEUED || cur.state === STATES.AVATAR_GENERATING) {
    // 这里只标记状态,真正轮询由 VideoParser 触发;不阻塞 pipeline
    return cur
  }
  if (cur.state === STATES.AVATAR_READY) {
    cur = await go('compose', steps.compose)
  }
  if (cur.state === STATES.VIDEO_READY) {
    cur = await go('export', steps.export)
  }
  return cur
}

export default {
  STATES, STEP_ORDER, getInitialState, transition,
  saveWorkflow, loadWorkflow, clearWorkflow,
  hasActiveAvatarTask, resumePlan, runPipeline,
}
