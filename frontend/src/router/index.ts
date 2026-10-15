import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      component: () => import('@/layouts/HarnessLayout.vue'),
      redirect: '/chat',
      children: [
        { path: 'chat', name: 'chat', component: () => import('@/views/ChatView.vue') },
        { path: 'knowledge', name: 'knowledge', component: () => import('@/views/KnowledgeView.vue') },
        { path: 'reports', name: 'reports', component: () => import('@/views/ReportsView.vue') },
        { path: 'health', name: 'health', component: () => import('@/views/HealthView.vue') },
      ],
    },
  ],
})

export default router
