import { createRouter, createMemoryHistory } from 'vue-router'

// 单页工作台，所有功能在 App.vue 里
const routes = [
  { path: '/', component: { template: '<div></div>' } }
]

export default createRouter({ history: createMemoryHistory(), routes })
