'use strict'

const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('api', {
  // ─── 文件 ───
  file: {
    selectFile: (opts) => ipcRenderer.invoke('file:select-file', opts),
    selectFiles: (opts) => ipcRenderer.invoke('file:select-files', opts),
    selectFolder: () => ipcRenderer.invoke('file:select-folder'),
    saveDialog: (defaultPath) => ipcRenderer.invoke('file:save-dialog', defaultPath),
    read: (filePath) => ipcRenderer.invoke('file:read', filePath),
    readBuffer: (filePath) => ipcRenderer.invoke('file:read-buffer', filePath),
    write: (filePath, content) => ipcRenderer.invoke('file:write', filePath, content),
    copy: (src, dest) => ipcRenderer.invoke('file:copy', src, dest),
    delete: (filePath) => ipcRenderer.invoke('file:delete', filePath),
    getInfo: (filePath) => ipcRenderer.invoke('file:get-info', filePath),
    readDir: (dirPath) => ipcRenderer.invoke('file:read-dir', dirPath),
    mkdir: (dirPath) => ipcRenderer.invoke('file:mkdir', dirPath),
    getAppRoot: () => ipcRenderer.invoke('file:get-app-root'),
    getDataDir: () => ipcRenderer.invoke('file:get-data-dir'),
    getTempDir: () => ipcRenderer.invoke('file:get-temp-dir'),
    openExternal: (url) => ipcRenderer.invoke('file:open-external', url),
    openPath: (p) => ipcRenderer.invoke('file:open-path', p)
  },

  // ─── 数据库 ───
  db: {
    init: (model) => ipcRenderer.invoke('db:init', { model }),
    create: (model, data) => ipcRenderer.invoke('db:create', { model, data }),
    find: (model, id) => ipcRenderer.invoke('db:find', { model, id }),
    findByName: (model, name) => ipcRenderer.invoke('db:findByName', { model, name }),
    list: (model, options) => ipcRenderer.invoke('db:list', { model, options }),
    update: (model, id, data) => ipcRenderer.invoke('db:update', { model, id, data }),
    delete: (model, id, hardDelete) => ipcRenderer.invoke('db:delete', { model, id, hardDelete }),
    search: (model, searchText, searchFields, options) => ipcRenderer.invoke('db:search', { model, searchText, searchFields, options }),
    stats: (model) => ipcRenderer.invoke('db:stats', { model }),
    reorder: (model, orders) => ipcRenderer.invoke('db:reorder', { model, orders })
  },

  // ─── Python AI ───
  python: {
    call: (moduleName, functionName, params) => ipcRenderer.invoke('python:call-function', { moduleName, functionName, params }),
    callWithProgress: (moduleName, functionName, params) => ipcRenderer.invoke('python:call-function-with-progress', { moduleName, functionName, params }),
    getStatus: () => ipcRenderer.invoke('python:get-status'),
    checkModule: (moduleName) => ipcRenderer.invoke('python:check-module-exists', moduleName),
    control: (moduleName, action) => ipcRenderer.invoke('python:control-api', { moduleName, action }),
    onProgress: (callback) => {
      const handler = (event, data) => callback(data)
      ipcRenderer.on('python:progress', handler)
      return () => ipcRenderer.removeListener('python:progress', handler)
    }
  },

  // ─── 视频 ───
  video: {
    getInfo: (filePath) => ipcRenderer.invoke('video:get-info', filePath),
    getCover: (filePath, outputPath, time) => ipcRenderer.invoke('video:get-cover', filePath, outputPath, time),
    extractAudio: (filePath) => ipcRenderer.invoke('video:extract-audio', filePath)
  },

  audio: {
    trim: (inputPath, outputPath, start, duration) => ipcRenderer.invoke('audio:trim', { inputPath, outputPath, start, duration }),
    convert: (inputPath, outputPath) => ipcRenderer.invoke('audio:convert', { inputPath, outputPath })
  },

  cover: {
    generate: (videoPath, outputPath, time) => ipcRenderer.invoke('cover:generate', { videoPath, outputPath, time })
  },

  // ─── 视频合成 ───
  videoComposition: {
    compose: (config) => ipcRenderer.invoke('video-composition:compose', config),
    getBgmResources: () => ipcRenderer.invoke('video-composition:get-bgm-resources'),
    onProgress: (callback) => {
      const handler = (event, data) => callback(data)
      ipcRenderer.on('video-composition:progress', handler)
      return () => ipcRenderer.removeListener('video-composition:progress', handler)
    }
  },

  // ─── 字体 ───
  font: {
    getAvailable: () => ipcRenderer.invoke('font:get-available')
  },

  // ─── LLM ───
  llm: {
    sendMessage: (message, options) => ipcRenderer.invoke('llm:send-message', message, options),
    sendStreamMessage: (message, options) => ipcRenderer.invoke('llm:send-stream-message', message, options),
    updateConfig: (config) => ipcRenderer.invoke('llm:update-config', config),
    testConnection: (config) => ipcRenderer.invoke('llm:test-connection-with-config', config),
    onStreamChunk: (callback) => {
      const handler = (event, data) => callback(data)
      ipcRenderer.on('llm:stream-chunk', handler)
      return () => ipcRenderer.removeListener('llm:stream-chunk', handler)
    },
    onStreamComplete: (callback) => {
      const handler = (event, data) => callback(data)
      ipcRenderer.on('llm:stream-complete', handler)
      return () => ipcRenderer.removeListener('llm:stream-complete', handler)
    }
  },

  // ─── 配置 ───
  config: {
    get: (key) => ipcRenderer.invoke('config:get', key),
    set: (key, value, category) => ipcRenderer.invoke('config:set', key, value, category),
    getAll: () => ipcRenderer.invoke('config:get-all'),
    delete: (key) => ipcRenderer.invoke('config:delete', key),
    getCategory: (cat) => ipcRenderer.invoke('config:get-category', cat),
    updateCategory: (cat, pairs) => ipcRenderer.invoke('config:update-category', cat, pairs)
  },

  // ─── 窗口 ───
  window: {
    minimize: () => ipcRenderer.invoke('window-minimize'),
    maximize: () => ipcRenderer.invoke('window-maximize'),
    close: () => ipcRenderer.invoke('window-close'),
    startDrag: () => ipcRenderer.invoke('window-start-drag')
  },

  // ─── 路径 ───
  path: {
    join: (...parts) => ipcRenderer.invoke('path:join', ...parts),
    getUserDataPath: () => ipcRenderer.invoke('path:get-user-data-path'),
    getDocumentsPath: () => ipcRenderer.invoke('path:get-documents-path')
  },

  // ─── 加密 ───
  crypto: {
    sha256: (text) => ipcRenderer.invoke('crypto:sha256', text)
  },

  // ─── 视频解析 ───
  videoParser: {
    parse: (url) => ipcRenderer.invoke('video-parser:parse', url),
    parseAndExtract: (url) => ipcRenderer.invoke('video-parser:parse-and-extract', url),
    validateUrl: (url) => ipcRenderer.invoke('video-parser:validate-url', url)
  },

  // ─── 事件监听 ───
  on: (channel, callback) => {
    ipcRenderer.on(channel, (event, ...args) => callback(...args))
  },
  off: (channel, callback) => {
    ipcRenderer.removeListener(channel, callback)
  }
})
