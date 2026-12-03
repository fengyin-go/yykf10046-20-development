<template>
  <span class="badge" :class="tone" :data-testid="testid">{{ display }}</span>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    value?: string | number | null
    tone?: 'auto' | 'ok' | 'warn' | 'danger' | 'muted' | 'brand'
    testid?: string
  }>(),
  { tone: 'auto', value: '', testid: undefined },
)

const display = computed(() => (props.value === null || props.value === undefined || props.value === '' ? '—' : String(props.value)))

const tone = computed(() => {
  if (props.tone !== 'auto') return `badge-${props.tone}`
  const v = String(props.value ?? '')
  if (/已送达|已核对|已采用|已纠错|已转纠错|已确认|已可办理|成功|完成/.test(v)) return 'badge-ok'
  if (/驳回|失败|异常|未读入|错误/.test(v)) return 'badge-danger'
  if (/待核|中断|待回包|待确认|待处理|暂停|发送中/.test(v)) return 'badge-warn'
  if (/未发起|无回执|未领取|草稿|未发生/.test(v)) return 'badge-muted'
  return 'badge-brand'
})
</script>
