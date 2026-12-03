import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import VoucherView from '@/views/VoucherView.vue'
import MemberDetailView from '@/views/MemberDetailView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/voucher', name: 'voucher', component: VoucherView },
    {
      path: '/voucher/member/:memberKey',
      name: 'voucher-member',
      component: MemberDetailView,
      props: true,
    },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
