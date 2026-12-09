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
      component: () => import('@/layouts/HarnessLayout.vue'),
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

  // 已有 token 但用户信息未加载时，先恢复登录态
  if (auth.token && !auth.user) {
    await auth.restore()
  }

  if (to.name === 'login') {
    // 已登录访问登录页则回首页
    if (auth.isLoggedIn) return { name: 'chat' }
    return true
  }

  if (!auth.isLoggedIn) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  // 管理员专属页面
  if (to.meta.admin && !auth.isAdmin) {
    return { name: 'chat' }
  }

  // 功能菜单权限（后端接口同样会校验，此处仅做体验层拦截）
  const menu = to.meta.menu as string | undefined
  if (menu && !auth.hasMenu(menu)) {
    return { name: 'chat' }
  }

  return true
})

export default router
