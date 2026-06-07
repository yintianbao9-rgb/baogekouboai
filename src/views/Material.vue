<template>
  <div class="material">
    <a-page-header title="素材库" sub-title="管理视频、音频、图片素材" />
    <a-card>
      <a-space style="margin-bottom:16px">
        <a-button type="primary" @click="uploadMaterial">+ 上传素材</a-button>
        <a-input-search v-model:value="searchText" placeholder="搜索素材..." style="width:300px" @search="searchMaterials" />
        <a-select v-model:value="categoryFilter" style="width:150px" placeholder="分类筛选" allowClear>
          <a-select-option v-for="cat in categories" :key="cat.id" :value="cat.id">{{ cat.name }}</a-select-option>
        </a-select>
      </a-space>

      <a-row :gutter="12">
        <a-col :span="6" v-for="mat in materials" :key="mat.id">
          <a-card hoverable class="mat-card" size="small">
            <template #cover>
              <img v-if="mat.thumbnail_path" :src="'file://' + mat.thumbnail_path" class="mat-thumb" />
              <div v-else class="mat-placeholder">
                <file-outlined :style="{fontSize:32,color:'#666'}" />
              </div>
            </template>
            <a-card-meta :title="mat.name || '未命名'" :description="formatSize(mat.file_size)" />
            <template #actions>
              <edit-outlined @click="renameMaterial(mat)" />
              <delete-outlined @click="deleteMaterial(mat)" />
            </template>
          </a-card>
        </a-col>
      </a-row>

      <a-empty v-if="materials.length === 0" description="暂无素材" />
    </a-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { message } from 'ant-design-vue'
import { FileOutlined, EditOutlined, DeleteOutlined } from '@ant-design/icons-vue'

const materials = ref([])
const categories = ref([])
const searchText = ref('')
const categoryFilter = ref(null)

onMounted(async () => {
  try {
    materials.value = await window.api.db.list('material')
    categories.value = await window.api.db.list('category')
  } catch {}
})

async function uploadMaterial() {
  const files = await window.api.file.selectFiles({
    filters: [{ name: 'Media', extensions: ['mp4','mov','webm','wav','mp3','jpg','png','webp'] }]
  })
  if (!files?.length) return

  for (const file of files) {
    const info = await window.api.file.getInfo(file)
    const ext = file.split('.').pop().toLowerCase()
    let thumbnail_path = ''
    if (['mp4','mov','webm'].includes(ext)) {
      thumbnail_path = await window.api.video.getCover(file)
    }
    await window.api.db.create('material', {
      id: `mat_${Date.now()}_${Math.random().toString(36).slice(2,7)}`,
      name: file.split('/').pop(), file_path: file,
      thumbnail_path, file_size: info.size, file_type: ext
    })
  }
  materials.value = await window.api.db.list('material')
  message.success(`导入了 ${files.length} 个素材`)
}

async function searchMaterials() {
  materials.value = await window.api.db.search('material', searchText.value, ['name'])
}

async function deleteMaterial(mat) {
  await window.api.db.delete('material', mat.id, true)
  materials.value = await window.api.db.list('material')
}

function renameMaterial(mat) {
  // 简单重命名
  const name = prompt('新名称:', mat.name)
  if (name) { window.api.db.update('material', mat.id, { name }); materials.value = materials.value.map(m => m.id === mat.id ? {...m, name} : m) }
}

function formatSize(bytes) { return bytes ? (bytes / 1024 / 1024).toFixed(1) + ' MB' : '' }
</script>

<style scoped>
.material { max-width: 1200px; margin: 0 auto; }
.mat-card { margin-bottom: 12px; }
.mat-thumb { width: 100%; height: 150px; object-fit: cover; }
.mat-placeholder { height: 150px; display: flex; align-items: center; justify-content: center; background: rgba(42,42,42,0.3); }
</style>
