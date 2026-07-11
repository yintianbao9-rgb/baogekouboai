/**
 * Backend Client - 统一调用契约 (C1)
 *
 * 浏览器/Electron 都走同一个入口：
 *   await backendClient.call('moduleName', 'functionName', params)
 *
 * 旧实现里,前端代码各自解析 result.data.data / result.success / 嵌套结构,
 * 经常出现 "成功传输 + 业务失败" 被误判成 "连接成功" 的情况。
 *
 * 新规则:
 *   - 成功:直接返回 Python 模块的业务结果(已归一化去掉成功包装)
 *   - 失败:抛 BackendError(error.message, error.status, error.code)
 *
 * 兼容三种旧返回:
 *   { success: true, data: payload }
 *   { success: true, task_id: '...' }  (顶层有业务字段)
 *   payload                             (裸 payload)
 *
 * 业务 payload 里若出现 { success: false, error: '...' }, 也按失败处理。
 */
import axios from 'axios'

export class BackendError extends Error {
  constructor(message, status = 0, code = '') {
    super(message || 'Backend call failed')
    this.name = 'BackendError'
    this.status = Number(status) || 0
    this.code = String(code || '')
  }
  toString() {
    const code = this.code ? ` [${this.code}]` : ''
    return `${this.message}${code}`
  }
}

const PYTHON_BASE = 'http://127.0.0.1:15888'

function makeUnwrap() {
  /**
   * 把 Python 返回的任意结构归一化成 payload,
   * 同时识别业务 success=false。
   */
  return function unwrap(raw) {
    if (raw == null) return {}
    // 直接的 HTTPException: { detail: '...' }
    if (typeof raw === 'object' && raw.detail && !('success' in raw) && !('data' in raw)) {
      throw new BackendError(String(raw.detail), 0, 'fastapi_detail')
    }
    // 业务 success=false 不管包装层在哪都按失败处理
    if (typeof raw === 'object' && raw.success === false) {
      throw new BackendError(
        String(raw.error || raw.message || '后端业务失败'),
        0,
        'business_error'
      )
    }
    if (typeof raw === 'object' && raw.success === true) {
      // 旧形状: { success: true, data: payload }
      if ('data' in raw && raw.data !== undefined) {
        // 如果 data 自己也是一个 {success, data/task_id/...} 就再剥一层
        return unwrap(raw.data)
      }
      // 形状: { success: true, task_id: '...' } → 直接返回整对象,去掉 success 标志
      const out = { ...raw }
      delete out.success
      return out
    }
    // 裸 payload (没 success 字段)
    return raw
  }
}

const unwrap = makeUnwrap()

/**
 * Browser 直接走 Python HTTP 服务。
 * Electron 走 IPC,需要把 IPC 返回结构也归一化。
 */
function isElectron() {
  return typeof window !== 'undefined' && !!window.api?.python?.call
}

/**
 * 主入口 - 所有业务 Python 调用都通过这里
 */
export async function call(moduleName, functionName, params = {}) {
  if (!moduleName || !functionName) {
    throw new BackendError('moduleName / functionName 不能为空', 0, 'bad_args')
  }
  let raw
  try {
    if (isElectron()) {
      // Electron: 通过 IPC,preload 已经返回 { success, data } 或 { success, error }
      raw = await window.api.python.call(moduleName, functionName, params || {})
    } else {
      // Browser: 直接 HTTP
      const resp = await axios.post(
        `${PYTHON_BASE}/call`,
        { moduleName, functionName, params: params || {} },
        { timeout: 60_000 }
      )
      raw = resp.data
    }
  } catch (e) {
    // axios / IPC 错误
    const status = e?.response?.status || 0
    const detail = e?.response?.data?.detail || e?.response?.data?.error || e?.message
    throw new BackendError(String(detail || '后端不可达'), status, 'network_error')
  }

  // Electron IPC 形状: { success: true, data: <payload> } 或 { success: false, error: '...' }
  if (isElectron()) {
    if (raw && raw.success === false) {
      throw new BackendError(String(raw.error || 'IPC 失败'), raw.status || 0, 'ipc_error')
    }
    if (raw && raw.success === true && 'data' in raw) {
      return unwrap(raw.data)
    }
    // IPC 没包 success,直接当 payload
    return unwrap(raw)
  }
  return unwrap(raw)
}

/**
 * 直接拿到 task_id 队列接口(不走 /call)。
 * 队列有自己的 HTTP 端点 + IPC channel。
 */
export async function queueSubmit(feature, params, primaryEngine = '', costPoints = 0) {
  if (isElectron()) {
    const r = await window.api.queue.submit(feature, params, primaryEngine, costPoints)
    if (!r?.success) throw new BackendError(String(r?.error || '提交失败'))
    return r
  }
  const resp = await axios.post(`${PYTHON_BASE}/queue/submit`, {
    feature, params, primary_engine: primaryEngine, cost_points: costPoints,
  }, { timeout: 30_000 })
  return resp.data
}

export async function queueStatus(taskId) {
  if (isElectron()) {
    const r = await window.api.queue.status(taskId)
    return r || null
  }
  const resp = await axios.get(`${PYTHON_BASE}/queue/status/${encodeURIComponent(taskId)}`, {
    timeout: 15_000,
  })
  return resp.data
}

export async function queueList(userId = null, limit = 50) {
  if (isElectron()) {
    return window.api.queue.list(userId, limit)
  }
  const resp = await axios.get(`${PYTHON_BASE}/queue/list`, {
    params: { user_id: userId, limit },
    timeout: 15_000,
  })
  return resp.data
}

export default { call, queueSubmit, queueStatus, queueList, BackendError }