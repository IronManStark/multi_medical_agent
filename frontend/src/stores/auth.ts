import { defineStore } from 'pinia'
import { fetchMe, login as apiLogin, type UserInfo } from '@/api/auth'

const TOKEN_KEY = 'auth_token'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: localStorage.getItem(TOKEN_KEY) || '',
    user: null as UserInfo | null,
    menus: [] as string[],
  }),

  getters: {
    isLoggedIn: (state) => !!state.token,
    isAdmin: (state) => !!state.user?.is_admin,
    hasMenu: (state) => (code: string) =>
      !!state.user?.is_admin || state.menus.includes(code),
  },

  actions: {
    async login(username: string, password: string) {
      const res = await apiLogin({ username, password })
      this.token = res.token
      this.user = res.user
      this.menus = res.user.menus
      localStorage.setItem(TOKEN_KEY, res.token)
    },

    /** 页面刷新后根据本地 token 恢复登录态（拉取最新用户与菜单权限） */
    async restore() {
      if (!this.token || this.user) return
      try {
        const me = await fetchMe()
        this.user = me
        this.menus = me.menus
      } catch {
        this.logout()
      }
    },

    logout() {
      this.token = ''
      this.user = null
      this.menus = []
      localStorage.removeItem(TOKEN_KEY)
    },
  },
})
