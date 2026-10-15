<template>
  <div class="report-uploader">
    <template v-if="chatStore.boundReport">
      <el-tag size="large" type="success" closable @close="chatStore.clearReportBinding()">
        <el-icon style="vertical-align: -2px; margin-right: 4px"><Document /></el-icon>
        {{ chatStore.boundReport.file_name }}
        <span class="tag-meta">
          · {{ parserLabel }} · {{ chatStore.boundReport.char_count }} 字
        </span>
      </el-tag>
      <el-button
        type="primary"
        size="small"
        :loading="chatStore.sending"
        @click="analyze"
      >
        <el-icon style="margin-right: 4px"><DataAnalysis /></el-icon>
        解读这份报告
      </el-button>
    </template>
    <el-upload
      v-else
      :show-file-list="false"
      :before-upload="beforeUpload"
      :http-request="customUpload"
      accept=".pdf,.doc,.docx,.xlsx,.jpg,.jpeg,.png,.bmp,.webp,.tif,.tiff,.txt,.md,.csv"
    >
      <el-button size="small" :loading="uploading">
        <el-icon style="margin-right: 4px"><UploadFilled /></el-icon>
        {{ uploading ? `上传解析中 ${progress}%` : '上传体检报告' }}
      </el-button>
    </el-upload>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  uploadPhysicalReport,
  type PhysicalReportMeta,
} from '@/api/platform'
import { useChatStore } from '@/stores/chat'

const chatStore = useChatStore()
const uploading = ref(false)
const progress = ref(0)

const MAX_MB = 20
const parserLabel = computed(() => {
  const map: Record<string, string> = {
    pdf_text: 'PDF文字版', pdf_ocr: '扫描件OCR', docx: 'Word', xlsx: 'Excel',
    image_ocr: '图片OCR', text: '文本',
  }
  const r = chatStore.boundReport
  if (!r) return ''
  const label = map[r.parser] ?? r.parser
  return r.ocr_pages > 1 ? `${label} ${r.ocr_pages}页` : label
})

function beforeUpload(file: File) {
  if (file.size > MAX_MB * 1024 * 1024) {
    ElMessage.warning(`文件超过 ${MAX_MB}MB，请压缩或拆分后上传`)
    return false
  }
  return true
}

async function customUpload(opt: { file: File }) {
  uploading.value = true
  progress.value = 0
  try {
    const meta: PhysicalReportMeta = await uploadPhysicalReport(opt.file, (p) => {
      // 上传完成后 OCR/解析期间保持 90% 等待态
      progress.value = Math.min(p, 90)
    })
    if (meta.warnings?.length) {
      ElMessage.warning(meta.warnings.join('；'))
    }
    if (meta.char_count < 20) {
      ElMessage.warning('抽取到的文字很少，若为模糊照片/扫描件建议换更清晰的文件')
    }
    chatStore.bindReport(meta)
  } catch (err) {
    ElMessage.error((err as Error).message || '上传失败')
  } finally {
    uploading.value = false
    progress.value = 0
  }
}

function analyze() {
  chatStore.dispatchQuestion('请帮我完整解读这份体检报告')
}
</script>

<style scoped>
.report-uploader {
  display: flex;
  align-items: center;
  gap: 8px;
}
.tag-meta {
  color: #8a97a6;
  font-size: 12px;
  margin-left: 2px;
}
</style>
