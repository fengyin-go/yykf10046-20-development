<template>
  <section class="page" data-testid="member-detail-page">
    <header class="page-head">
      <div>
        <h2>原标签详情</h2>
        <p class="page-desc">
          凭单训练成员 <span class="mono">{{ memberKey }}</span> 的案例身份与标签身份、
          训练时点标签值、回执证据与纠错办理。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/voucher" data-testid="member-detail-back">返回凭单查询</RouterLink>
      </div>
    </header>
    <div class="modal" style="width: min(960px, 100%); margin: 0 auto">
      <MemberDetailContent :key="memberKey" :member-key="memberKey" />
    </div>
  </section>
</template>

<script setup lang="ts">
import MemberDetailContent from '@/components/MemberDetailContent.vue'

defineProps<{ memberKey: string }>()
</script>
