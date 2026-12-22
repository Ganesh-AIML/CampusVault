// Thin fetch wrapper. Auth is an httpOnly cookie, so every call is same-origin with credentials;
// no token ever touches JavaScript.

export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

type UnauthorizedListener = () => void
const unauthorizedListeners = new Set<UnauthorizedListener>()

/** Called whenever a request comes back 401 (expired or missing session). */
export function onUnauthorized(listener: UnauthorizedListener): () => void {
  unauthorizedListeners.add(listener)
  return () => unauthorizedListeners.delete(listener)
}

/** Turn a non-OK response into an ApiError using the API's {"detail": {code, message}} shape. */
export async function toApiError(res: Response): Promise<ApiError> {
  let code = 'http_' + res.status
  let message = res.statusText || 'Request failed'
  try {
    const body: unknown = await res.json()
    const detail = (body as { detail?: unknown }).detail
    if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
      const d = detail as { code?: string; message?: string }
      code = d.code ?? code
      message = d.message ?? message
    } else if (Array.isArray(detail)) {
      code = 'validation_error'
      message = 'Please check the input and try again.'
    } else if (typeof detail === 'string') {
      message = detail
    }
  } catch {
    // body was not JSON; keep the status text
  }
  if (res.status === 401) unauthorizedListeners.forEach((l) => l())
  return new ApiError(res.status, code, message)
}

export interface RequestOptions {
  method?: string
  body?: unknown
  signal?: AbortSignal
}

/** Raw request: returns the Response when ok, throws ApiError otherwise. */
export async function request(path: string, opts: RequestOptions = {}): Promise<Response> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  let body: BodyInit | undefined
  if (opts.body instanceof FormData) {
    body = opts.body
  } else if (opts.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(opts.body)
  }
  let res: Response
  try {
    res = await fetch('/api' + path, {
      method: opts.method ?? (opts.body === undefined ? 'GET' : 'POST'),
      headers,
      body,
      credentials: 'same-origin',
      signal: opts.signal,
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new ApiError(0, 'network_error', 'Cannot reach the server. Is the backend running?')
  }
  if (!res.ok) throw await toApiError(res)
  return res
}

/** JSON request; returns undefined for 204. */
export async function api<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await request(path, opts)
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}
