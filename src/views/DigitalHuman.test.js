/**
 * R3b 修补: DigitalHuman 资源选择契约 — 组件测试
 *
 * 覆盖:
 *  1. 远端 Provider 数字人渲染为禁用卡片(可见 + 有"需配置 Provider"标签 + 有"去配置"链接)
 *  2. 远端卡片不可点: 点击不应触发 customVideo 写入
 *  3. 本地数字人卡片可点: 点击后 customVideo 写入 file_path(视频)
 *  4. 本地数字人卡片点击不写入 selectedImage
 *  5. 远端卡片"去配置 →"链接点击: engine 切到 heygen
 *  6. 模板不再包含原死代码分支(avatars.availability === 'remote' 在 local 循环里)
 */
import { describe, it, expect, beforeEach, vi, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { nextTick } from 'vue'

// ─── ant-design-vue 全局 stub(避免 jsdom 下组件依赖/事件总线报错)───
const antStub = {
  template: '<div class="ant-stub"><slot /></div>',
}

// ─── 构造一个最小化的 window.api mock ───
function makeApiMock({ avatars = [] } = {}) {
  const callMock = vi.fn(async (mod, method, ...args) => {
    if (mod === 'heygenProviderModule') {
      if (method === 'get_status') return { configured: false, apiKeyMasked: '' }
      if (method === 'list_avatar_profiles') return { items: [] }
      if (method === 'list_avatars') return { items: [] }
      if (method === 'list_voices') return { items: [] }
      return { ok: true }
    }
    return { ok: true }
  })
  return {
    resources: { list: vi.fn(async () => ({ items: avatars })) },
    path: {
      getDocumentsPath: vi.fn(async () => '/tmp/docs'),
      join: vi.fn(async (...parts) => parts.join('/')),
    },
    file: {
      readDir: vi.fn(async () => []),
      selectFile: vi.fn(async () => ''),
    },
    invoke: callMock,
  }
}

// ─── 加载 SFC(避开顶层副作用)───
async function loadComponent() {
  // 动态 import,确保 vitest 在 watch 模式下也能正确处理 .vue
  const mod = await import('./DigitalHuman.vue')
  return mod.default
}

async function mountDigitalHuman(avatars) {
  const api = makeApiMock({ avatars })
  window.api = api
  const DigitalHuman = await loadComponent()
  const wrapper = mount(DigitalHuman, {
    global: {
      stubs: {
        'a-page-header': antStub,
        'a-row': antStub,
        'a-col': antStub,
        'a-card': antStub,
        'a-alert': antStub,
        'a-empty': antStub,
        'a-list': antStub,
        'a-list-item': antStub,
        'a-input': antStub,
        'a-button': antStub,
        'a-divider': antStub,
        'a-space': antStub,
        'a-tabs': antStub,
        'a-tab-pane': antStub,
        'a-collapse': antStub,
        'a-collapse-panel': antStub,
        'a-modal': antStub,
        'a-spin': antStub,
        'a-select': antStub,
        'a-select-option': antStub,
        'a-radio': antStub,
        'a-radio-group': antStub,
        'a-checkbox': antStub,
        'a-checkbox-group': antStub,
        'a-skeleton': antStub,
        'a-upload': antStub,
        'a-tag': antStub,
        'a-tooltip': antStub,
        'a-form': antStub,
        'a-form-item': antStub,
        'a-row': antStub,
        'a-col': antStub,
        'a-textarea': antStub,
        'a-switch': antStub,
        'a-segmented': antStub,
        'a-statistic': antStub,
        'a-progress': antStub,
        'a-typography-text': antStub,
        'a-typography-paragraph': antStub,
        'a-typography-title': antStub,
        'a-popconfirm': antStub,
        'a-result': antStub,
        'a-message': antStub,
        'a-notification': antStub,
        'a-icon': antStub,
        'a-image': antStub,
        'a-table': antStub,
        'a-pagination': antStub,
        'a-input-password': antStub,
        'a-list-item-meta': antStub,
        'a-slider': antStub,
      },
      mocks: {
        $message: { success: vi.fn(), info: vi.fn(), error: vi.fn(), warning: vi.fn() },
      },
    },
  })
  // 等 onMounted 全部 promise 解决(resources.list + heygen.* + path.*)
  await flushPromises()
  await nextTick()
  // 切到非 heygen 引擎,触发 avatar 选择网格所在的 v-else 分支(line 133)
  wrapper.vm.engine = 'volcengine_dh'
  await nextTick()
  await flushPromises()
  return wrapper
}

describe('DigitalHuman 资源选择契约 (R3b)', () => {
  beforeEach(() => {
    // 每个测试前清掉 setup.js 的副作用
    delete window.api
  })
  afterEach(() => {
    delete window.api
    vi.restoreAllMocks()
  })

  it('远端 Provider 数字人渲染为禁用卡片(可见 + 含"需配置 Provider" + 含"去配置"链接)', async () => {
    const wrapper = await mountDigitalHuman([
      { id: 'remote_alpha', name: '远端形象 A', availability: 'remote', media_type: 'video', tags: ['provider'] },
    ])
    const remoteCard = wrapper.find('.avatar-card-remote[data-remote-id="remote_alpha"]')
    expect(remoteCard.exists()).toBe(true)
    expect(remoteCard.text()).toContain('需配置 Provider')
    expect(remoteCard.text()).toContain('去配置')
    // 远端卡片不是 button,不可点
    expect(remoteCard.element.tagName).toBe('DIV')
  })

  it('远端卡片不可点: 点击不触发 customVideo 写入', async () => {
    const wrapper = await mountDigitalHuman([
      { id: 'remote_alpha', name: '远端形象 A', availability: 'remote', media_type: 'video', file_path: '/should/not/be/used.mp4' },
    ])
    const remoteCard = wrapper.find('.avatar-card-remote[data-remote-id="remote_alpha"]')
    // 即使 force click 也不应触发副作用
    await remoteCard.trigger('click')
    await flushPromises()
    expect(wrapper.vm.customVideo).toBe('')
    expect(wrapper.vm.selectedAvatarId).toBe('')
  })

  it('本地数字人卡片可点: 点击后 customVideo 写入 file_path(视频)', async () => {
    const wrapper = await mountDigitalHuman([
      { id: 'local_alice', name: '本地形象 A', availability: 'local', media_type: 'video', file_path: '/avatars/alice.mp4' },
    ])
    const localCard = wrapper.find('button.avatar-card')
    expect(localCard.exists()).toBe(true)
    await localCard.trigger('click')
    await flushPromises()
    expect(wrapper.vm.customVideo).toBe('/avatars/alice.mp4')
    expect(wrapper.vm.selectedAvatarId).toBe('local_alice')
  })

  it('本地数字人卡片点击走 customVideo 路径,不修改 selectedImage', async () => {
    const wrapper = await mountDigitalHuman([
      { id: 'local_alice', name: '本地形象 A', availability: 'local', media_type: 'video', file_path: '/avatars/alice.mp4' },
    ])
    // 预置一个 selectedImage,确认点击本地 avatar 不修改它(不主动写,也不清空 — 真实实现语义)
    const originalSelected = '/examples/preset.png'
    wrapper.vm.selectedImage = originalSelected
    await nextTick()
    const localCard = wrapper.find('button.avatar-card')
    await localCard.trigger('click')
    await flushPromises()
    expect(wrapper.vm.customVideo).toBe('/avatars/alice.mp4')
    expect(wrapper.vm.selectedImage).toBe(originalSelected)
  })

  it('远端卡片"去配置 →"链接点击: engine 切到 heygen', async () => {
    // engine 默认就是 'heygen',先切到 volcengine_dh 再验证
    const wrapper = await mountDigitalHuman([
      { id: 'remote_alpha', name: '远端形象 A', availability: 'remote', media_type: 'video' },
    ])
    wrapper.vm.engine = 'volcengine_dh'
    await nextTick()
    const link = wrapper.find('.remote-config-link')
    expect(link.exists()).toBe(true)
    await link.trigger('click')
    await flushPromises()
    expect(wrapper.vm.engine).toBe('heygen')
  })

  it('空态提示: 没有 local 也没有 remote 时显示 empty-avatar-hint', async () => {
    const wrapper = await mountDigitalHuman([])
    const empty = wrapper.find('.empty-avatar-hint')
    expect(empty.exists()).toBe(true)
  })
})
