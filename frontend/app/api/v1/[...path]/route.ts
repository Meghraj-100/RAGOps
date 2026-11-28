import { NextRequest } from 'next/server'

export const dynamic = 'force-dynamic'

function getBackendBaseUrl(): string | null {
  const raw = process.env.API_URL_SERVER || process.env.NEXT_PUBLIC_API_URL || ''
  return raw.replace(/\/+$/, '') || null
}

async function proxyRequest(
  req: NextRequest,
  context: { params: { path: string[] } },
): Promise<Response> {
  const baseUrl = getBackendBaseUrl()
  if (!baseUrl) {
    return Response.json(
      { error: { code: 'misconfigured', message: 'Backend API URL is not configured on the server.' } },
      { status: 500 },
    )
  }

  const pathSuffix = context.params.path.join('/')
  const search = req.nextUrl.search || ''
  const targetUrl = `${baseUrl}/api/v1/${pathSuffix}${search}`

  const headers = new Headers()
  const forwardHeaders = ['content-type', 'accept', 'x-request-id', 'x-bypass-cache', 'cache-control']
  for (const name of forwardHeaders) {
    const val = req.headers.get(name)
    if (val) headers.set(name, val)
  }

  const backendApiKey = process.env.BACKEND_API_KEY || ''
  if (backendApiKey) {
    headers.set('X-API-Key', backendApiKey)
  }

  const hasBody = !['GET', 'HEAD'].includes(req.method)
  const controller = new AbortController()
  const timeoutMs = Number(process.env.API_PROXY_TIMEOUT_MS || '60000')
  const timer = setTimeout(() => controller.abort(), timeoutMs)

  try {
    const init: RequestInit & { duplex?: 'half' } = {
      method: req.method,
      headers,
      signal: controller.signal,
      cache: 'no-store',
    }
    if (hasBody && req.body) {
      init.body = req.body
      init.duplex = 'half'
    }

    const upstream = await fetch(targetUrl, init)
    clearTimeout(timer)

    const respHeaders = new Headers()
    for (const name of ['content-type', 'cache-control', 'x-request-id', 'x-accel-buffering']) {
      const val = upstream.headers.get(name)
      if (val) respHeaders.set(name, val)
    }

    if (upstream.status === 204) {
      return new Response(null, { status: 204, headers: respHeaders })
    }

    return new Response(upstream.body, {
      status: upstream.status,
      headers: respHeaders,
    })
  } catch (err: unknown) {
    clearTimeout(timer)
    const isAbort = err instanceof Error && err.name === 'AbortError'
    return Response.json(
      {
        error: {
          code: isAbort ? 'proxy_timeout' : 'proxy_unreachable',
          message: isAbort
            ? 'Request timed out waiting for the backend service.'
            : 'Unable to reach the backend service.',
        },
      },
      { status: isAbort ? 504 : 502 },
    )
  }
}

export async function GET(req: NextRequest, ctx: { params: { path: string[] } }) {
  return proxyRequest(req, ctx)
}

export async function POST(req: NextRequest, ctx: { params: { path: string[] } }) {
  return proxyRequest(req, ctx)
}

export async function DELETE(req: NextRequest, ctx: { params: { path: string[] } }) {
  return proxyRequest(req, ctx)
}

export async function PUT(req: NextRequest, ctx: { params: { path: string[] } }) {
  return proxyRequest(req, ctx)
}
