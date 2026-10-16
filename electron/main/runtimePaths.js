/**
 * R2-A 运行时路径契约模块
 *
 * 单一来源的纯路径模块。所有路径计算都只依赖显式传入的
 * 环境信息(isPackaged/appRoot/resourcesPath/userData),
 * 不读 process.cwd()/环境变量以外的任何全局状态。
 *
 * 生产布局(R2 §3.1):
 *   <resourcesPath>/
 *     python-runtime/qingyu-python-service            # PyInstaller onedir 可执行入口
 *     python-service/modules/*.py                     # 外置业务模块(可热加载)
 *     ffmpeg/bin/{ffmpeg,ffprobe}                     # 可分发的 ffmpeg/ffprobe
 *     resources/**                                     # 资源库(avatars/voices/...)
 *
 * 严禁:
 *   - 从 userData/python-modules/ 加载 server.py(历史 bug)
 *   - 直接调用系统 python3 / homebrew ffmpeg(production 模式)
 *   - 复用 dev 模式任何绝对路径
 */
'use strict'

const path = require('path')

/**
 * 计算 R2 统一布局下的路径集合。
 *
 * @param {object} env
 * @param {boolean} env.isPackaged     - app.isPackaged
 * @param {string} env.appRoot         - dev: 项目根;packaged: process.resourcesPath(同一值)
 * @param {string} env.resourcesPath   - dev = appRoot;packaged = process.resourcesPath
 * @param {string} env.userData        - app.getPath('userData')(本机数据库/缓存/输出)
 * @param {number} [env.pythonPort]    - 默认 15888
 * @param {string} [env.platform]      - 目标平台，默认当前 Node 平台
 * @returns {object} 路径对象,所有键都是绝对路径,字符串或 null
 */
function computePaths(env) {
  const {
    isPackaged,
    appRoot,
    resourcesPath,
    userData,
    pythonPort,
    platform = process.platform,
  } = env

  if (typeof isPackaged !== 'boolean') {
    throw new TypeError('computePaths: isPackaged (boolean) is required')
  }
  if (!appRoot || typeof appRoot !== 'string') {
    throw new TypeError('computePaths: appRoot (non-empty string) is required')
  }
  if (!resourcesPath || typeof resourcesPath !== 'string') {
    throw new TypeError('computePaths: resourcesPath (non-empty string) is required')
  }
  if (!userData || typeof userData !== 'string') {
    throw new TypeError('computePaths: userData (non-empty string) is required')
  }

  const port = Number.isFinite(pythonPort) ? pythonPort : 15888
  const executableExt = platform === 'win32' ? '.exe' : ''
  const devPythonParts = platform === 'win32'
    ? ['python-service', 'venv', 'Scripts', 'python.exe']
    : ['python-service', 'venv', 'bin', 'python3']

  // 资源根:packaged 用 resourcesPath,dev 用 appRoot/resources
  const resourcesDir = isPackaged
    ? path.join(resourcesPath, 'resources')
    : path.join(appRoot, 'resources')

  // Python runtime 可执行文件
  const pythonRuntimeDir = isPackaged
    ? path.join(resourcesPath, 'python-runtime')
    : null
  const pythonRuntimeExecutable = pythonRuntimeDir
    ? path.join(pythonRuntimeDir, 'qingyu-python-service', `qingyu-python-service${executableExt}`)
    : null

  // 业务模块目录:PyInstaller runtime 通过 PYTHON_MODULES_DIR 环境变量加载它
  const pythonModulesDir = isPackaged
    ? path.join(resourcesPath, 'python-service', 'modules')
    : path.join(appRoot, 'python-service', 'modules')

  // 开发模式下,server.py 在源码里;packaged 模式下,server.py 已被 PyInstaller 嵌入 runtime
  const pythonServerScript = isPackaged
    ? null
    : path.join(appRoot, 'python-service', 'server.py')

  // 开发模式的 Python 解释器(用户在 venv 里装的);packaged 完全不用
  const devPythonExecutable = isPackaged
    ? null
    : path.join(appRoot, ...devPythonParts)

  // FFmpeg/FFprobe:packaged 从 resourcesPath 读,dev 用 PATH 解析
  const ffmpeg = isPackaged
    ? path.join(resourcesPath, 'ffmpeg', 'bin', `ffmpeg${executableExt}`)
    : null
  const ffprobe = isPackaged
    ? path.join(resourcesPath, 'ffmpeg', 'bin', `ffprobe${executableExt}`)
    : null

  // userData 子目录:放数据库、日志、缓存、用户上传、输出
  const userDataDirs = {
    root: userData,
    db: path.join(userData, 'db'),
    logs: path.join(userData, 'logs'),
    cache: path.join(userData, 'cache'),
    temp: path.join(userData, 'temp'),
    output: path.join(userData, 'output'),
    upload: path.join(userData, 'upload'),
  }

  return Object.freeze({
    isPackaged,
    appRoot,
    resourcesPath,
    resourcesDir,
    pythonPort: port,
    pythonRuntimeDir,
    pythonRuntimeExecutable,
    pythonModulesDir,
    pythonServerScript,
    devPythonExecutable,
    ffmpeg,
    ffprobe,
    userDataDirs,
  })
}

/**
 * 给 spawn() 用:补齐 spawn 后端所需的全部环境变量。
 *
 * 必须显式传递的(否则 runtime 无法找路径):
 *   PYTHON_MODULES_DIR     runtime 通过它 import 外置业务模块
 *   QINGYU_APP_DATA_DIR    runtime 写到 userData
 *   LOG_DIR                runtime 日志
 *   FFMPEG_PATH / FFPROBE_PATH  业务模块优先走这两个
 *
 * 数据库必须与 Electron 主进程使用同一个 userData 根目录。历史版本曾把 Python
 * 模块指向 userData/db,而主进程仍使用 userData/*.db,造成登录、供应商配置和
 * 任务分别写入两套数据库。
 */
function buildRuntimeEnv(paths, baseEnv = process.env) {
  return {
    ...baseEnv,
    PYTHON_MODULES_DIR: paths.pythonModulesDir,
    QINGYU_APP_DATA_DIR: paths.userDataDirs.root,
    LOG_DIR: paths.userDataDirs.logs,
    QINGYU_JOB_DB: path.join(paths.userDataDirs.root, 'jobs.db'),
    QINGYU_MAIN_DB: path.join(paths.userDataDirs.root, 'qingyu.db'),
    QINGYU_PROVIDER_DB: path.join(paths.userDataDirs.root, 'provider_accounts.db'),
    QINGYU_PROJECT_DB: path.join(paths.userDataDirs.root, 'projects.db'),
    FFMPEG_PATH: paths.ffmpeg || baseEnv.FFMPEG_PATH || '',
    FFPROBE_PATH: paths.ffprobe || baseEnv.FFPROBE_PATH || '',
  }
}

module.exports = { computePaths, buildRuntimeEnv }
