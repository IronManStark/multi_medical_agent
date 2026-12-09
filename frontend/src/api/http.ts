import axios from 'axios'
import { ElMessage } from 'element-plus'

const TOKEN_KEY = 'auth_token'

const http = axios.create({
  baseURL: '/api/v1',
  timeout: 15000,
})

// 请求拦截器：注入登录 token
http.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_KEY)
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

http.interceptors.response.use(
  (response) => {
    const body = response.data
    if (body && typeof body === 'object' && 'code' in body) {
      if (body.code === 0) return body.data
      ElMessage.error(body.message || '请求失败')
      return Promise.reject(new Error(body.message))
    }
    return body
  },
  (error) => {
    const status = error?.response?.status
    // 登录态失效：清除本地 token 并跳转登录页
    if (status === 401) {
      localStorage.removeItem(TOKEN_KEY)
      if (window.location.pathname !== '/login') {
        window.location.href = '/login'
      }
      return Promise.reject(error)
    }
    const detail = error?.response?.data?.detail
    ElMessage.error(detail || error.message || '网络异常')
    return Promise.reject(error)
  },
)

export default http
