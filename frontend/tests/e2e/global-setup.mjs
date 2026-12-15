import { createServer } from 'vite'

const IDENTITY_META = '<meta name="openlims-app" content="opensource-lims"'

export default async function setup() {
  const port = process.env.VITE_PORT || '5189'
  const baseURL = process.env.PLAYWRIGHT_BASE_URL || `http://127.0.0.1:${port}`
  const parsed = new URL(baseURL)
  const host = parsed.hostname || '127.0.0.1'
  const targetPort = Number(parsed.port || port)
  const reuseServer = process.env.PLAYWRIGHT_REUSE_SERVER === '1'

  if (reuseServer) {
    let response
    try {
      response = await fetch(baseURL, { signal: AbortSignal.timeout(2000) })
    } catch (cause) {
      throw new Error(
        `PLAYWRIGHT_REUSE_SERVER=1 was set, but no server responded at ${baseURL}. ` +
          `Start opensource-lims on port ${targetPort} or unset PLAYWRIGHT_REUSE_SERVER.`,
        { cause },
      )
    }
    const html = await response.text()
    if (!response.ok || !html.includes(IDENTITY_META)) {
      throw new Error(
        `PLAYWRIGHT_REUSE_SERVER=1 refused: server at ${baseURL} (port ${targetPort}) ` +
          `is not opensource-lims (missing ${IDENTITY_META}>). ` +
          `Stop the other service or set VITE_PORT=<free_port>.`,
      )
    }
    return
  }

  // Owned regression servers skip demo latency unless a timing test explicitly requests it.
  process.env.LIMS_MOCK_QUERY_DELAY_MS ??= '0'
  // Own Vite directly so Windows teardown does not depend on killing npm's process tree.
  const server = await createServer({
    server: { host, port: targetPort, strictPort: true },
  })
  try {
    await server.listen()
  } catch (err) {
    await server.close().catch(() => {})
    const msg = err instanceof Error ? err.message : String(err)
    if (msg.includes('already in use') || (err && typeof err === 'object' && 'code' in err && err.code === 'EADDRINUSE')) {
      throw new Error(
        `Port ${targetPort} is already in use and PLAYWRIGHT_REUSE_SERVER is not set to 1. ` +
          `Refusing to attach to an unknown server. Stop the process on port ${targetPort}, ` +
          `change port via VITE_PORT=<free_port>, or set PLAYWRIGHT_REUSE_SERVER=1 to reuse a verified opensource-lims server.`,
        { cause: err },
      )
    }
    throw err
  }
  return async () => {
    await server.close()
  }
}
