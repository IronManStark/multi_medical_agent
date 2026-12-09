import http from './http'

export interface UserInfo {
  id: number
  username: string
  display_name: string
  is_admin: boolean
  enabled: boolean
  created_at: string | null
  menus: string[]
}

export interface LoginResult {
  token: string
  user: UserInfo
}

export interface MenuItem {
  code: string
  name: string
  kind: 'function' | 'agent'
}

export interface UserCreatePayload {
  username: string
  password: string
  display_name?: string
  is_admin?: boolean
  enabled?: boolean
}

export interface UserUpdatePayload {
  display_name?: string
  password?: string
  is_admin?: boolean
  enabled?: boolean
}

export const login = (payload: { username: string; password: string }) =>
  http.post<unknown, LoginResult>('/auth/login', payload)

export const fetchMe = () => http.get<unknown, UserInfo>('/auth/me')

export const fetchMenus = () => http.get<unknown, MenuItem[]>('/auth/menus')

export const fetchUsers = () => http.get<unknown, UserInfo[]>('/users')

export const createUser = (payload: UserCreatePayload) =>
  http.post<unknown, UserInfo>('/users', payload)

export const updateUser = (id: number, payload: UserUpdatePayload) =>
  http.put<unknown, UserInfo>(`/users/${id}`, payload)

export const deleteUser = (id: number) =>
  http.delete<unknown, { deleted: number }>(`/users/${id}`)

export const setUserMenus = (id: number, menuCodes: string[]) =>
  http.put<unknown, { user_id: number; menu_codes: string[] }>(`/users/${id}/menus`, {
    menu_codes: menuCodes,
  })
