import axios, { type AxiosInstance, type AxiosRequestConfig } from 'axios'

import { isBusinessFailure, responseToApiError, toApiError } from '../utils/errors'

const baseURL = import.meta.env.VITE_API_BASE_URL || '/api/v1'

export const apiClient: AxiosInstance = axios.create({
  baseURL,
  timeout: 30_000,
  headers: { Accept: 'application/json' },
})

apiClient.interceptors.response.use(
  (response) => {
    if (isBusinessFailure(response.data)) throw responseToApiError(response.data, response.status)
    return response
  },
  (error: unknown) => Promise.reject(toApiError(error)),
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
