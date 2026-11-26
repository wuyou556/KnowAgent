import { auth, invalidateAuth } from '../features/auth/session'
import axios, { type AxiosInstance, type AxiosRequestConfig } from 'axios'

import { isBusinessFailure, responseToApiError, toApiError } from '../utils/errors'

const baseURL = import.meta.env.VITE_API_BASE_URL || '/api/v1'

export const apiClient: AxiosInstance = axios.create({
  baseURL,
  timeout: 30_000,
  headers: { Accept: 'application/json' },
})

const requestGenerations = new WeakMap<object, number>()
apiClient.interceptors.request.use(config => { requestGenerations.set(config, auth.generation); return config })

apiClient.interceptors.response.use(
  (response) => {
    if (isBusinessFailure(response.data)) throw responseToApiError(response.data, response.status)
    return response
  },
  (error: unknown) => {
    if (axios.isAxiosError(error) && error.response?.status === 401 && error.config && requestGenerations.get(error.config) === auth.generation) invalidateAuth(true)
    return Promise.reject(toApiError(error))
  },
)

export function request<T>(config: AxiosRequestConfig): Promise<T> {
  return apiClient.request<T>(config).then(({ data }) => data)
}

export function readRequest(config: Omit<AxiosRequestConfig, 'method' | 'data'>): Promise<unknown> {
  return request<unknown>({ ...config, method: 'GET' })
}

/** A single attempt. Aborting transport cannot undo a write already accepted by the server. */
export function writeRequest(config: Omit<AxiosRequestConfig, 'method'>): Promise<unknown> {
  return request<unknown>({ ...config, method: 'POST' })
}
