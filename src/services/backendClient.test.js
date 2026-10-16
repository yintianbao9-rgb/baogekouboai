/**
 * backendClient.js 真实 JS 测试 - R1-B 任务书 §4.2
 *
 * 覆盖:
 *  - direct payload
 *  - {success:true, data: ...}
 *  - {success:true, task_id: '...'} (顶层有业务字段)
 *  - 双层嵌套返回
 *  - 内层 success:false 必须抛 BackendError
 *  - FastAPI HTTPException({detail}) 必须抛 BackendError
 *  - 网络错误 → BackendError
 *  - queueSubmit/queueStatus/queueList 走 axios
 *  - Electron 路径走 window.api
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'

// axios 必须 mock - backendClient.js 用 axios 而非 fetch
const mockAxios = {
  post: vi.fn(),
  get: vi.fn(),
}
vi.mock('axios', () => ({
  default: mockAxios,
  __esModule: true,
}))

// 必须先 mock 才能 import backendClient
const { call, queueSubmit, queueStatus, queueList, BackendError } = await import('./backendClient.js')


describe('backendClient.call - Browser path', () => {
  beforeEach(() => {
    delete window.api
    mockAxios.post.mockReset()
    mockAxios.get.mockReset()
  })

  it('returns direct payload as-is', async () => {
    mockAxios.post.mockResolvedValueOnce({ data: { x: 1, y: 2 } })
    const out = await call('foo', 'bar')
    expect(out).toEqual({ x: 1, y: 2 })
  })

  it('unwraps {success:true, data: payload}', async () => {
    mockAxios.post.mockResolvedValueOnce({ data: { success: true, data: { a: 1 } } })
    const out = await call('foo', 'bar')
    expect(out).toEqual({ a: 1 })
  })

  it('keeps task_id at top level when no data', async () => {
    mockAxios.post.mockResolvedValueOnce({ data: { success: true, task_id: 'job_abc' } })
    const out = await call('foo', 'bar')
    expect(out.task_id).toBe('job_abc')
    expect('success' in out).toBe(false)
  })

  it('unwraps double-nested {success:true, data:{success:true, data:...}}', async () => {
    mockAxios.post.mockResolvedValueOnce({
      data: { success: true, data: { success: true, data: { real: 1 } } },
    })
    const out = await call('foo', 'bar')
    expect(out).toEqual({ real: 1 })
  })

  it('throws BackendError when inner success:false', async () => {
    mockAxios.post.mockResolvedValueOnce({
      data: { success: true, data: { success: false, error: 'biz fail' } },
    })
    await expect(call('foo', 'bar')).rejects.toThrow(BackendError)
  })

  it('throws BackendError on top-level success:false', async () => {
    mockAxios.post.mockResolvedValueOnce({ data: { success: false, error: 'top fail' } })
    await expect(call('foo', 'bar')).rejects.toThrow(/top fail/)
  })

  it('throws BackendError on FastAPI HTTPException shape {detail}', async () => {
    mockAxios.post.mockResolvedValueOnce({ data: { detail: 'module not found' } })
    await expect(call('foo', 'bar')).rejects.toThrow(/module not found/)
  })

  it('throws BackendError on network error (axios reject)', async () => {
    mockAxios.post.mockRejectedValueOnce(new Error('ECONNREFUSED'))
    await expect(call('foo', 'bar')).rejects.toThrow(/ECONNREFUSED/)
  })

  it('throws on empty module/function name', async () => {
    await expect(call('', '')).rejects.toThrow(/不能为空/)
    await expect(call('mod', '')).rejects.toThrow(/不能为空/)
  })
})

describe('backendClient.call - Electron path', () => {
  beforeEach(() => {
    mockAxios.post.mockReset()
    mockAxios.get.mockReset()
    window.api = {
      python: {
        call: vi.fn(async () => ({ success: true, data: { hello: 'electron' } })),
      },
    }
  })

  it('uses window.api.python.call and unwraps', async () => {
    const out = await call('foo', 'bar', { x: 1 })
    expect(out).toEqual({ hello: 'electron' })
    expect(window.api.python.call).toHaveBeenCalledWith('foo', 'bar', { x: 1 })
  })

  it('propagates IPC success:false as BackendError', async () => {
    window.api.python.call = vi.fn(async () => ({ success: false, error: 'ipc fail' }))
    await expect(call('foo', 'bar')).rejects.toThrow(/ipc fail/)
  })

  it('treats raw payload as success when no success flag', async () => {
    window.api.python.call = vi.fn(async () => ({ result: 7 }))
    const out = await call('foo', 'bar')
    expect(out).toEqual({ result: 7 })
  })
})

describe('backendClient.queue*', () => {
  beforeEach(() => {
    delete window.api
    mockAxios.post.mockReset()
    mockAxios.get.mockReset()
  })

  it('queueSubmit POSTs to /queue/submit', async () => {
    mockAxios.post.mockResolvedValueOnce({ data: { success: true, task_id: 'job_1' } })
    const out = await queueSubmit('digital_human_heygen', { a: 1 }, 'fake_heygen', 0)
    expect(out.task_id).toBe('job_1')
    expect(mockAxios.post).toHaveBeenCalledWith(
      'http://127.0.0.1:15888/queue/submit',
      expect.objectContaining({
        feature: 'digital_human_heygen',
        params: { a: 1 },
        primary_engine: 'fake_heygen',
        cost_points: 0,
      }),
      expect.objectContaining({ timeout: expect.any(Number) }),
    )
  })

  it('queueStatus GETs /queue/status/{id}', async () => {
    mockAxios.get.mockResolvedValueOnce({ data: { success: true, status: 'running' } })
    const out = await queueStatus('job_x')
    expect(out.status).toBe('running')
    expect(mockAxios.get.mock.calls[0][0]).toContain('/queue/status/job_x')
  })

  it('queueList GETs /queue/list with params', async () => {
    mockAxios.get.mockResolvedValueOnce({ data: { success: true, jobs: [] } })
    const out = await queueList(null, 50)
    expect(out.jobs).toEqual([])
  })

  it('queueStatus on Electron uses window.api.queue.status', async () => {
    // isElectron() checks window.api.python.call 存在;需要同时设置 python.call 才会走 Electron 分支
    window.api = {
      python: { call: vi.fn() },  // 仅用于触发 isElectron()=true
      queue: { status: vi.fn(async (id) => ({ success: true, status: 'succeeded', task_id: id })) },
    }
    const out = await queueStatus('job_z')
    expect(out.status).toBe('succeeded')
    expect(window.api.queue.status).toHaveBeenCalledWith('job_z')
  })

  it('unwraps the Electron queue IPC envelope for submit, status and list', async () => {
    window.api = {
      python: { call: vi.fn() },
      queue: {
        submit: vi.fn(async () => ({ success: true, data: { success: true, task_id: 'job_wrapped' } })),
        status: vi.fn(async () => ({ success: true, data: { success: true, status: 'succeeded', result: { output_file: '/tmp/a.mp4' } } })),
        list: vi.fn(async () => ({ success: true, data: { success: true, jobs: [] } })),
      },
    }
    await expect(queueSubmit('digital_human_heygen', {})).resolves.toMatchObject({ task_id: 'job_wrapped' })
    await expect(queueStatus('job_wrapped')).resolves.toMatchObject({ status: 'succeeded', result: { output_file: '/tmp/a.mp4' } })
    await expect(queueList()).resolves.toMatchObject({ jobs: [] })
  })
})

describe('BackendError', () => {
  it('captures message, status, code', () => {
    const e = new BackendError('oops', 503, 'svc_down')
    expect(e.message).toBe('oops')
    expect(e.status).toBe(503)
    expect(e.code).toBe('svc_down')
    expect(e.toString()).toContain('[svc_down]')
  })
  it('default message if empty', () => {
    const e = new BackendError('')
    expect(e.message).toBe('Backend call failed')
  })
})
