/**
 * R2-A 路径契约模块的 Vitest 测试。
 *
 * 覆盖任务书 §3.2:
 *   - dev 模式路径
 *   - packaged 模式路径
 *   - 路径不包含源码目录
 *   - packaged runtime 路径在 resourcesPath 下
 *   - Python 数据目录在 userData 下
 */
import { describe, test, expect } from 'vitest'
import path from 'node:path'
import url from 'node:url'

import { computePaths, buildRuntimeEnv } from './runtimePaths.js'

const __dirname = path.dirname(url.fileURLToPath(import.meta.url))
const TMP = '/tmp'
const SRC = path.resolve(__dirname, '..', '..')               // 项目根(对应 dev appRoot)
const RES = path.resolve(__dirname, '..', '..')               // dev: resourcesPath = appRoot
const PKG_RES = '/Applications/宝哥智能体.app/Contents/Resources'
const USER_DATA = '/tmp/qingyu-r2-test-userdata'

describe('R2-A runtimePaths.computePaths', () => {
  describe('dev mode', () => {
    const env = {
      isPackaged: false,
      appRoot: SRC,
      resourcesPath: RES,
      userData: USER_DATA,
    }
    const p = computePaths(env)

    test('returns isPackaged=false and dev appRoot', () => {
      expect(p.isPackaged).toBe(false)
      expect(p.appRoot).toBe(SRC)
    })

    test('dev pythonServerScript points at source tree', () => {
      expect(p.pythonServerScript).toBe(path.join(SRC, 'python-service', 'server.py'))
    })

    test('dev pythonModulesDir points at source tree', () => {
      expect(p.pythonModulesDir).toBe(path.join(SRC, 'python-service', 'modules'))
    })

    test('dev has devPythonExecutable (venv interpreter)', () => {
      expect(p.devPythonExecutable).toBe(path.join(SRC, 'python-service', 'venv', 'bin', 'python3'))
    })

    test('dev has no packaged pythonRuntimeExecutable', () => {
      expect(p.pythonRuntimeExecutable).toBeNull()
      expect(p.pythonRuntimeDir).toBeNull()
    })

    test('dev ffmpeg/ffprobe are null (PATH fallback in dev)', () => {
      expect(p.ffmpeg).toBeNull()
      expect(p.ffprobe).toBeNull()
    })

    test('dev resourcesDir points inside source tree', () => {
      expect(p.resourcesDir).toBe(path.join(SRC, 'resources'))
    })

    test('dev pythonPort defaults to 15888', () => {
      expect(p.pythonPort).toBe(15888)
    })

    test('dev userDataDirs.root === userData argument', () => {
      expect(p.userDataDirs.root).toBe(USER_DATA)
      expect(p.userDataDirs.db).toBe(path.join(USER_DATA, 'db'))
      expect(p.userDataDirs.logs).toBe(path.join(USER_DATA, 'logs'))
    })
  })

  describe('packaged mode', () => {
    const env = {
      isPackaged: true,
      appRoot: PKG_RES,
      resourcesPath: PKG_RES,
      userData: USER_DATA,
    }
    const p = computePaths(env)

    test('returns isPackaged=true and packaged paths', () => {
      expect(p.isPackaged).toBe(true)
      expect(p.resourcesPath).toBe(PKG_RES)
    })

    test('packaged pythonRuntimeExecutable lives under resourcesPath', () => {
      expect(p.pythonRuntimeExecutable).toBe(
        path.join(PKG_RES, 'python-runtime', 'qingyu-python-service', 'qingyu-python-service'),
      )
      expect(p.pythonRuntimeExecutable.startsWith(PKG_RES)).toBe(true)
    })

    test('packaged pythonModulesDir lives under resourcesPath/python-service/modules', () => {
      expect(p.pythonModulesDir).toBe(path.join(PKG_RES, 'python-service', 'modules'))
      expect(p.pythonModulesDir.startsWith(PKG_RES)).toBe(true)
    })

    test('packaged ffmpeg/ffprobe live under resourcesPath', () => {
      expect(p.ffmpeg).toBe(path.join(PKG_RES, 'ffmpeg', 'bin', 'ffmpeg'))
      expect(p.ffprobe).toBe(path.join(PKG_RES, 'ffmpeg', 'bin', 'ffprobe'))
      expect(p.ffmpeg.startsWith(PKG_RES)).toBe(true)
      expect(p.ffprobe.startsWith(PKG_RES)).toBe(true)
    })

    test('packaged has NO pythonServerScript (embedded in PyInstaller)', () => {
      expect(p.pythonServerScript).toBeNull()
      expect(p.devPythonExecutable).toBeNull()
    })

    test('packaged resourcesDir is under resourcesPath, not source tree', () => {
      expect(p.resourcesDir).toBe(path.join(PKG_RES, 'resources'))
      expect(p.resourcesDir.startsWith(PKG_RES)).toBe(true)
      expect(p.resourcesDir.startsWith('/Users/a111/qingyu-clone')).toBe(false)
    })

    test('packaged does NOT use userData/python-modules (historical bug)', () => {
      expect(p.pythonModulesDir.includes('userData')).toBe(false)
      expect(p.pythonRuntimeExecutable.includes('userData')).toBe(false)
      expect(p.pythonRuntimeExecutable.includes('python-modules')).toBe(false)
    })

    test('packaged pythonPort is configurable', () => {
      const p2 = computePaths({ ...env, pythonPort: 19999 })
      expect(p2.pythonPort).toBe(19999)
    })
  })

  describe('Windows packaged mode', () => {
    const p = computePaths({
      isPackaged: true,
      appRoot: 'C:\\Program Files\\宝哥智能体\\resources',
      resourcesPath: 'C:\\Program Files\\宝哥智能体\\resources',
      userData: 'C:\\Users\\tester\\AppData\\Roaming\\qingyu-clone',
      platform: 'win32',
    })

    test('uses Windows executable names for bundled runtime and ffmpeg', () => {
      expect(p.pythonRuntimeExecutable.endsWith('qingyu-python-service.exe')).toBe(true)
      expect(p.ffmpeg.endsWith('ffmpeg.exe')).toBe(true)
      expect(p.ffprobe.endsWith('ffprobe.exe')).toBe(true)
    })
  })

  describe('parameter validation', () => {
    test('throws if isPackaged missing', () => {
      expect(() => computePaths({
        appRoot: SRC, resourcesPath: RES, userData: USER_DATA,
      })).toThrow(/isPackaged/)
    })

    test('throws if appRoot missing', () => {
      expect(() => computePaths({
        isPackaged: false, resourcesPath: RES, userData: USER_DATA,
      })).toThrow(/appRoot/)
    })

    test('throws if resourcesPath missing', () => {
      expect(() => computePaths({
        isPackaged: false, appRoot: SRC, userData: USER_DATA,
      })).toThrow(/resourcesPath/)
    })

    test('throws if userData missing', () => {
      expect(() => computePaths({
        isPackaged: false, appRoot: SRC, resourcesPath: RES,
      })).toThrow(/userData/)
    })
  })
})

describe('R2-A buildRuntimeEnv', () => {
  const env = {
    isPackaged: true,
    appRoot: PKG_RES,
    resourcesPath: PKG_RES,
    userData: USER_DATA,
  }
  const p = computePaths(env)

  test('exports PYTHON_MODULES_DIR', () => {
    const r = buildRuntimeEnv(p)
    expect(r.PYTHON_MODULES_DIR).toBe(p.pythonModulesDir)
  })

  test('exports QINGYU_APP_DATA_DIR', () => {
    const r = buildRuntimeEnv(p)
    expect(r.QINGYU_APP_DATA_DIR).toBe(USER_DATA)
  })

  test('exports all four QINGYU_*_DB paths at the Electron userData root', () => {
    const r = buildRuntimeEnv(p)
    expect(r.QINGYU_JOB_DB).toBe(path.join(USER_DATA, 'jobs.db'))
    expect(r.QINGYU_MAIN_DB).toBe(path.join(USER_DATA, 'qingyu.db'))
    expect(r.QINGYU_PROVIDER_DB).toBe(path.join(USER_DATA, 'provider_accounts.db'))
    expect(r.QINGYU_PROJECT_DB).toBe(path.join(USER_DATA, 'projects.db'))
  })

  test('exports FFMPEG_PATH/FFPROBE_PATH for business modules', () => {
    const r = buildRuntimeEnv(p)
    expect(r.FFMPEG_PATH).toBe(p.ffmpeg)
    expect(r.FFPROBE_PATH).toBe(p.ffprobe)
  })

  test('inherits PATH so PyInstaller finds libpython etc.', () => {
    const base = { PATH: '/usr/bin:/bin', HOME: '/home/x' }
    const r = buildRuntimeEnv(p, base)
    expect(r.PATH).toBe('/usr/bin:/bin')
    expect(r.HOME).toBe('/home/x')
  })

  test('dev env empty FFMPEG_PATH falls back to baseEnv', () => {
    const devPaths = computePaths({
      isPackaged: false, appRoot: SRC, resourcesPath: RES, userData: USER_DATA,
    })
    const r = buildRuntimeEnv(devPaths, { FFMPEG_PATH: '/custom/ffmpeg' })
    expect(r.FFMPEG_PATH).toBe('/custom/ffmpeg')
  })
})
