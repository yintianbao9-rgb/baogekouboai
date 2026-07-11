/**
 * workflowState.js 真实 JS 测试 - R1-B 任务书 §4.2
 *
 * 覆盖:
 *  - 完整状态转换
 *  - 非法转换报错
 *  - saveWorkflow/loadWorkflow 刷新恢复
 *  - hasActiveAvatarTask 防重复提交
 *  - resumePlan 对 queued/generating/avatar_ready/audio_ready/script_ready/idle 的行为
 */
import { describe, it, expect, beforeEach } from 'vitest'

const {
  STATES,
  STEP_ORDER,
  getInitialState,
  transition,
  saveWorkflow,
  loadWorkflow,
  clearWorkflow,
  hasActiveAvatarTask,
  resumePlan,
  runPipeline,
} = await import('./workflowState.js')

describe('STATES 与初始状态', () => {
  it('包含 13 个状态字段', () => {
    const keys = Object.keys(STATES)
    expect(keys.length).toBeGreaterThanOrEqual(13)
    expect(STATES.IDLE).toBe('idle')
    expect(STATES.AVATAR_READY).toBe('avatar_ready')
    expect(STATES.VIDEO_READY).toBe('video_ready')
  })

  it('getInitialState 返回完整 schema', () => {
    const s = getInitialState()
    for (const k of [
      'state', 'project_id', 'source_text', 'script_text',
      'audio_path', 'audio_duration', 'avatar_task_id',
      'avatar_provider_job_id', 'avatar_video_path', 'final_video_path', 'last_error',
      'updated_at',
    ]) {
      expect(k in s).toBe(true)
    }
    expect(s.state).toBe(STATES.IDLE)
    expect(s.avatar_task_id).toBe('')
  })
})

describe('transition - 状态机推进', () => {
  it('完整流程: IDLE → transcript_ready → script_ready → audio_ready → avatar_queued → avatar_generating → avatar_ready → video_ready → exported', () => {
    let cur = STATES.IDLE
    cur = transition(cur, 'PARSE_OK');     expect(cur).toBe(STATES.TRANSCRIPT_READY)
    cur = transition(cur, 'REWRITE_OK');   expect(cur).toBe(STATES.SCRIPT_READY)
    cur = transition(cur, 'TTS_OK');       expect(cur).toBe(STATES.AUDIO_READY)
    cur = transition(cur, 'AVATAR_SUBMIT'); expect(cur).toBe(STATES.AVATAR_QUEUED)
    cur = transition(cur, 'POLL_RUNNING'); expect(cur).toBe(STATES.AVATAR_GENERATING)
    cur = transition(cur, 'AVATAR_DONE');  expect(cur).toBe(STATES.AVATAR_READY)
    cur = transition(cur, 'COMPOSE_OK');   expect(cur).toBe(STATES.VIDEO_READY)
    cur = transition(cur, 'EXPORT_OK');    expect(cur).toBe(STATES.EXPORTED)
  })

  it('AVATAR_QUEUED 也可以直接 AVATAR_DONE(本地 fake 同步生成)', () => {
    let cur = STATES.AVATAR_QUEUED
    cur = transition(cur, 'AVATAR_DONE')
    expect(cur).toBe(STATES.AVATAR_READY)
  })

  it('失败路径:任意状态 + FAIL → FAILED', () => {
    expect(transition(STATES.TRANSCRIPT_READY, 'FAIL')).toBe(STATES.FAILED)
    expect(transition(STATES.AVATAR_GENERATING, 'FAIL')).toBe(STATES.FAILED)
  })

  it('FAILED + RETRY → IDLE', () => {
    expect(transition(STATES.FAILED, 'RETRY')).toBe(STATES.IDLE)
  })

  it('非法转换抛错(不静默通过)', () => {
    expect(() => transition(STATES.IDLE, 'AVATAR_DONE')).toThrow(/Illegal transition/)
    expect(() => transition(STATES.EXPORTED, 'FAIL')).toThrow(/Illegal transition/)
    expect(() => transition('bogus_state', 'PARSE_OK')).toThrow(/Illegal transition/)
  })

  it('STEP_ORDER 包含 6 个用户可见步骤', () => {
    expect(STEP_ORDER).toContain(STATES.IDLE)
    expect(STEP_ORDER).toContain(STATES.TRANSCRIPT_READY)
    expect(STEP_ORDER).toContain(STATES.SCRIPT_READY)
    expect(STEP_ORDER).toContain(STATES.AUDIO_READY)
    expect(STEP_ORDER).toContain(STATES.AVATAR_READY)
    expect(STEP_ORDER).toContain(STATES.VIDEO_READY)
    expect(STEP_ORDER).toContain(STATES.EXPORTED)
  })
})

describe('saveWorkflow / loadWorkflow', () => {
  beforeEach(() => {
    clearWorkflow()
  })

  it('保存后可以取回', () => {
    const s = getInitialState()
    s.script_text = '保存测试文案'
    s.avatar_task_id = 'job_xyz'
    s.avatar_provider_job_id = 'provider_xyz'
    saveWorkflow(s)
    const loaded = loadWorkflow()
    expect(loaded.script_text).toBe('保存测试文案')
    expect(loaded.avatar_task_id).toBe('job_xyz')
    expect(loaded.avatar_provider_job_id).toBe('provider_xyz')
  })

  it('刷新恢复 - avatar_task_id 保留', () => {
    const s = getInitialState()
    s.state = STATES.AVATAR_QUEUED
    s.avatar_task_id = 'job_persist'
    saveWorkflow(s)
    const loaded = loadWorkflow()
    expect(loaded.state).toBe(STATES.AVATAR_QUEUED)
    expect(loaded.avatar_task_id).toBe('job_persist')
  })

  it('updated_at 在 save 时刷新', () => {
    const s = getInitialState()
    s.updated_at = '2000-01-01T00:00:00.000Z'
    saveWorkflow(s)
    const loaded = loadWorkflow()
    expect(loaded.updated_at).not.toBe('2000-01-01T00:00:00.000Z')
  })

  it('空 localStorage 返回 null', () => {
    expect(loadWorkflow()).toBeNull()
  })

  it('clearWorkflow 后再 load 返回 null', () => {
    saveWorkflow(getInitialState())
    clearWorkflow()
    expect(loadWorkflow()).toBeNull()
  })

  it('JSON 损坏时返回 null 不抛', () => {
    localStorage.setItem('qingyu_workflow_state_v1', '{bad json')
    expect(loadWorkflow()).toBeNull()
  })
})

describe('hasActiveAvatarTask', () => {
  it('avatar_task_id 为空 → false', () => {
    const s = getInitialState()
    expect(hasActiveAvatarTask(s, ['job_1', 'job_2'])).toBe(false)
  })

  it('task_id 在 active 列表里 → true(防重复提交)', () => {
    const s = getInitialState()
    s.avatar_task_id = 'job_xxx'
    expect(hasActiveAvatarTask(s, ['job_xxx', 'job_yyy'])).toBe(true)
  })

  it('task_id 不在 active 列表里 → false(已被取消/完成)', () => {
    const s = getInitialState()
    s.avatar_task_id = 'job_old'
    expect(hasActiveAvatarTask(s, ['job_new'])).toBe(false)
  })
})

describe('resumePlan - 刷新页面后恢复策略', () => {
  it('IDLE → noop', () => {
    const s = getInitialState()
    expect(resumePlan(s)).toEqual({ action: 'noop' })
  })

  it('AVATAR_QUEUED → resume_poll(task_id)', () => {
    const s = getInitialState()
    s.state = STATES.AVATAR_QUEUED
    s.avatar_task_id = 'job_resume'
    const plan = resumePlan(s)
    expect(plan.action).toBe('resume_poll')
    expect(plan.task_id).toBe('job_resume')
  })

  it('AVATAR_GENERATING → resume_poll(task_id)', () => {
    const s = getInitialState()
    s.state = STATES.AVATAR_GENERATING
    s.avatar_task_id = 'job_running'
    const plan = resumePlan(s)
    expect(plan.action).toBe('resume_poll')
    expect(plan.task_id).toBe('job_running')
  })

  it('AVATAR_READY → compose(不重提)', () => {
    const s = getInitialState()
    s.state = STATES.AVATAR_READY
    s.avatar_task_id = 'job_done'
    s.avatar_video_path = '/tmp/avatar.mp4'
    s.audio_path = '/tmp/audio.mp3'
    const plan = resumePlan(s)
    expect(plan.action).toBe('compose')
    expect(plan.audio_path).toBe('/tmp/audio.mp3')
    expect(plan.avatar_video).toBe('/tmp/avatar.mp4')
  })

  it('AUDIO_READY → submit_avatar', () => {
    const s = getInitialState()
    s.state = STATES.AUDIO_READY
    const plan = resumePlan(s)
    expect(plan.action).toBe('submit_avatar')
  })

  it('SCRIPT_READY → noop(不重提 LLM)', () => {
    const s = getInitialState()
    s.state = STATES.SCRIPT_READY
    expect(resumePlan(s)).toEqual({ action: 'noop' })
  })

  it('VIDEO_READY → noop', () => {
    const s = getInitialState()
    s.state = STATES.VIDEO_READY
    expect(resumePlan(s)).toEqual({ action: 'noop' })
  })
})

describe('runPipeline - 自动模式真实执行', () => {
  beforeEach(() => {
    clearWorkflow()
  })

  it('IDLE 起步跑完整 pipeline', async () => {
    const calls = []
    const state = getInitialState()
    const ctx = {
      steps: {
        parse: async (s) => { calls.push('parse'); return { state: STATES.TRANSCRIPT_READY, source_text: 'src' } },
        rewrite: async (s) => { calls.push('rewrite'); return { state: STATES.SCRIPT_READY, script_text: 'script' } },
        tts: async (s) => { calls.push('tts'); return { state: STATES.AUDIO_READY, audio_path: '/tmp/a.mp3', audio_duration: 3 } },
        submitAvatar: async (s) => { calls.push('submitAvatar'); return { state: STATES.AVATAR_QUEUED, avatar_task_id: 'job_1' } },
        compose: async (s) => { calls.push('compose'); return { state: STATES.VIDEO_READY, final_video_path: '/tmp/v.mp4' } },
        export: async (s) => { calls.push('export'); return { state: STATES.EXPORTED } },
      },
      onUpdate: () => {},
    }
    const final = await runPipeline(state, ctx)
    expect(calls).toEqual(['parse', 'rewrite', 'tts', 'submitAvatar'])
    // 跑到 AVATAR_QUEUED 就停了,composing/export 留给后续按钮
    expect(final.state).toBe(STATES.AVATAR_QUEUED)
    expect(final.avatar_task_id).toBe('job_1')
  })

  it('从 SCRIPT_READY 续跑,跳过 parse+rewrite', async () => {
    const calls = []
    const state = getInitialState()
    state.state = STATES.SCRIPT_READY
    state.script_text = '已改写'
    const ctx = {
      steps: {
        parse: async () => { calls.push('parse'); return {} },
        rewrite: async () => { calls.push('rewrite'); return {} },
        tts: async () => { calls.push('tts'); return { state: STATES.AUDIO_READY } },
        submitAvatar: async () => { calls.push('submitAvatar'); return { state: STATES.AVATAR_QUEUED } },
        compose: async () => ({ state: STATES.VIDEO_READY }),
        export: async () => ({ state: STATES.EXPORTED }),
      },
      onUpdate: () => {},
    }
    const final = await runPipeline(state, ctx)
    expect(calls).toEqual(['tts', 'submitAvatar'])
    expect(final.state).toBe(STATES.AVATAR_QUEUED)
  })

  it('任一步失败 → FAILED 状态并保存', async () => {
    clearWorkflow()
    const state = getInitialState()
    const ctx = {
      steps: {
        parse: async () => ({ state: STATES.TRANSCRIPT_READY }),
        rewrite: async () => { throw new Error('LLM 拒答') },
        tts: async () => ({}),
        submitAvatar: async () => ({}),
        compose: async () => ({}),
        export: async () => ({}),
      },
      onUpdate: () => {},
    }
    await expect(runPipeline(state, ctx)).rejects.toThrow(/LLM 拒答/)
    const saved = loadWorkflow()
    expect(saved.state).toBe(STATES.FAILED)
    expect(saved.last_error).toContain('LLM 拒答')
  })

  it('onUpdate 在每步前后都被调用', async () => {
    const events = []
    const state = getInitialState()
    const ctx = {
      steps: {
        parse: async () => ({ state: STATES.TRANSCRIPT_READY }),
        rewrite: async () => ({ state: STATES.SCRIPT_READY }),
        tts: async () => ({ state: STATES.AUDIO_READY }),
        submitAvatar: async () => ({ state: STATES.AVATAR_QUEUED }),
        compose: async () => ({}),
        export: async () => ({}),
      },
      onUpdate: (s) => events.push(s.state),
    }
    await runPipeline(state, ctx)
    // 至少 1 次 'running:parse' + 1 次 TRANSCRIPT_READY + ... + AVATAR_QUEUED
    expect(events).toContain('running:parse')
    expect(events).toContain(STATES.TRANSCRIPT_READY)
    expect(events).toContain(STATES.AVATAR_QUEUED)
  })
})
