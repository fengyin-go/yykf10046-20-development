<template>
  <div class="modal-backdrop" data-testid="revise-modal" @click.self="emit('close')">
    <form class="modal" data-testid="revise-form" @submit.prevent="submit">
      <h3>更正标签 · <span class="mono">{{ entry.登记编号 ?? entry.id }}</span></h3>
      <p class="page-desc">
        案例 <span class="mono">{{ entry.案例编号 }}</span> 当前标签为
        <strong>{{ entry.标注类别 }}</strong>。更正后标签身份与历史版本保留，
        旧模型采样凭单中的训练时点快照不受影响。
      </p>
      <label class="create-field">
        <span>新标签值 *</span>
        <input v-model="newLabel" data-testid="revise-new-label" :placeholder="`例如：${suggestion}`" required />
      </label>
      <label class="create-field">
        <span>更正原因</span>
        <input v-model="reason" data-testid="revise-reason" placeholder="管理员核对依据" />
      </label>
      <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>
      <div class="page-actions">
        <button class="btn" type="button" data-testid="revise-cancel" @click="emit('close')">取消</button>
        <button class="btn primary" type="submit" data-testid="submit-revise" :disabled="saving">
          {{ saving ? '提交中…' : '确认更正' }}
        </button>
      </div>
    </form>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

import { reviseAnnotationLabel } from '@/api/voucher'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ entry: EntryRow }>()
const emit = defineEmits<{ close: []; saved: [] }>()

const newLabel = ref('')
const reason = ref('')
const saving = ref(false)
const errorMessage = ref('')
const suggestion = '设施报修'

async function submit() {
  if (!newLabel.value.trim()) return
  saving.value = true
  errorMessage.value = ''
  try {
    const result = await reviseAnnotationLabel(Number(props.entry.id), {
      新标签: newLabel.value.trim(),
      原因: reason.value.trim() || '管理员更正标签',
    })
    if (!result.ok) throw new Error(result.message)
    emit('saved')
    emit('close')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '标签更正失败'
  } finally {
    saving.value = false
  }
}
</script>
