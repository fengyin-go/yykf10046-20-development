<template>
  <div class="modal-backdrop" data-testid="member-detail-modal" @click.self="emit('close')">
    <div class="modal detail-modal" role="dialog" aria-modal="true" :aria-label="`原标签详情 ${memberKey}`">
      <div class="modal-head">
        <h3 style="margin: 0">原标签详情 · <span class="mono">{{ memberKey }}</span></h3>
        <button class="btn" type="button" data-testid="member-detail-close" @click="emit('close')">关闭</button>
      </div>
      <MemberDetailContent :key="memberKey" :member-key="memberKey" @changed="emit('changed')" />
    </div>
  </div>
</template>

<script setup lang="ts">
import MemberDetailContent from './MemberDetailContent.vue'

defineProps<{ memberKey: string }>()
const emit = defineEmits<{ close: []; changed: [] }>()
</script>

<style scoped>
.modal-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--border);
}
</style>
