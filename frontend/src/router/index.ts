import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
    },
    {
      path: '/',
      component: () => import('@/layouts/MainLayout.vue'),
      redirect: '/chat',
      children: [
        { path: 'chat', name: 'chat', component: () => import('@/views/ChatView.vue'), meta: { menu: 'chat' } },
        { path: 'knowledge', name: 'knowledge', component: () => import('@/views/KnowledgeView.vue'), meta: { menu: 'knowledge' } },
        { path: 'reports', name: 'reports', component: () => import('@/views/ReportsView.vue'), meta: { menu: 'reports' } },
        { path: 'health', name: 'health', component: () => import('@/views/HealthView.vue'), meta: { menu: 'health' } },
        { path: 'users', name: 'users', component: () => import('@/views/UserManageView.vue'), meta: { admin: true } },
        { path: 'permissions', name: 'permissions', component: () => import('@/views/PermissionView.vue'), meta: { admin: true } },
      ],
    },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()

  if (auth.token && !auth.user) {
    await auth.restore()
  }

  if (to.name === 'login') {
    if (auth.isLoggedIn) return { name: 'chat' }
    return true
  }

  if (!auth.isLoggedIn) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  if (to.meta.admin && !auth.isAdmin) {
    return { name: 'chat' }
  }

  const menu = to.meta.menu as string | undefined
  if (menu && !auth.hasMenu(menu)) {
    return { name: 'chat' }
  }

  return true
})

export default router
