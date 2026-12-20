import { useState } from 'react'
import { del, get, post } from '../../api'
import { Button, ErrorNote, Loading } from '../../components/ui'
import { formatDateTime } from '../../dates'
import { useAction, useLoad } from '../../hooks'
import { useApp } from '../../context'

interface WidgetKey { id: string; name: string; prefix: string; created_at: string; last_used_at: string | null }

/** Settings → Widget keys: read-only keys for the Mac widget (shown once, revocable). */
export function WidgetKeys() {
  const { settings } = useApp()
  const keys = useLoad<WidgetKey[]>((s) => get('/auth/widget-keys', s), 'widget-keys')
  const [fresh, setFresh] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const action = useAction()
  const create = async () => {
    const r = await action.run(() => post<WidgetKey & { key: string }>('/auth/widget-keys', { name: 'Mac widget' }))
    if (r) { setFresh(r.key); setCopied(false); keys.reload() }
  }
  const revoke = async (id: string) => {
    if (await action.run(() => del(`/auth/widget-keys/${id}`).then(() => true))) keys.reload()
  }
  return (
    <section className="flex flex-col gap-3" aria-label="Widget keys">
      <h3 className="font-semibold">Mac widget</h3>
      <p className="text-sm text-muted">
        A widget key lets the Steady widget on your Mac show today’s tasks, habits, money and Inbox count. It can only
        read that summary: it can’t change anything or open the rest of your account. Revoke it any time.
      </p>
      {fresh && (
        <div className="flex flex-col gap-2 rounded-xl border border-accent/30 bg-accent-soft p-3 text-sm" role="status">
          <p className="font-medium">Copy this key into the Steady widget app now. It won’t be shown again.</p>
          <code className="break-all rounded-lg bg-card px-2 py-1.5 font-mono text-xs select-all" data-testid="widget-key">{fresh}</code>
          <div className="flex gap-2">
            <Button size="sm" onClick={async () => { try { await navigator.clipboard.writeText(fresh); setCopied(true) } catch { setCopied(false) } }}>
              {copied ? 'Copied ✓' : 'Copy key'}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setFresh(null)}>Done</Button>
          </div>
        </div>
      )}
      {keys.error && <ErrorNote message={keys.error} onRetry={keys.reload} />}
      {!keys.data && !keys.error && <Loading />}
      {keys.data && keys.data.length > 0 && (
        <ul className="flex flex-col divide-y divide-line rounded-lg border border-line text-sm">
          {keys.data.map((k) => (
            <li key={k.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2">
              <span className="min-w-0 flex-1">
                <strong>{k.name}</strong> <code className="text-xs text-muted">{k.prefix}…</code>
                <span className="block text-xs text-muted">
                  {k.last_used_at ? `Last used ${formatDateTime(k.last_used_at, settings.timezone)}` : 'Not used yet'}
                </span>
              </span>
              <Button size="xs" variant="ghost" className="text-danger" pending={action.pending} onClick={() => revoke(k.id)}>Revoke</Button>
            </li>
          ))}
        </ul>
      )}
      {action.error && <ErrorNote message={action.error} />}
      <div><Button size="sm" variant="primary" pending={action.pending} onClick={create}>Create a widget key</Button></div>
    </section>
  )
}
