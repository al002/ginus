import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { UiMessage } from '../conversation/normalize.ts'
import { Icon } from './Icon'

const markdownPlugins = [remarkGfm]
const markdownComponents: Components = {
  a: ({ children, href, title }) => (
    <a href={href} title={title} target="_blank" rel="noreferrer">{children}</a>
  ),
  table: ({ children }) => <div className="message-table"><table>{children}</table></div>,
}

function sourceLink(url: string | undefined) {
  if (!url) return undefined

  try {
    const parsed = new URL(url)
    if (parsed.protocol === 'https:' || parsed.protocol === 'http:') return parsed.href
  } catch {
    return undefined
  }
}

export function MessageItem({ message }: { message: UiMessage }) {
  const { t } = useTranslation()
  const [copyStatus, setCopyStatus] = useState<'copied' | 'copyError' | null>(null)
  const resetCopyStatus = useRef<number>(undefined)
  const errorText = message.error && (message.error.message || t('conversation.messageError'))
  const copyText = message.text || errorText
  const loading = message.role === 'assistant' && message.status === 'partial' && !message.text && !message.error

  useEffect(() => () => window.clearTimeout(resetCopyStatus.current), [])

  async function copyMessage() {
    if (!copyText) return
    try {
      await navigator.clipboard.writeText(copyText)
      setCopyStatus('copied')
    } catch {
      setCopyStatus('copyError')
    }
    window.clearTimeout(resetCopyStatus.current)
    resetCopyStatus.current = window.setTimeout(() => setCopyStatus(null), 2200)
  }

  return (
    <article className={`record-entry is-${message.role}`} aria-label={t(message.role === 'user' ? 'conversation.you' : 'conversation.agent')}>
      <div className="entry-body">
        {loading
          ? <span className="message-loading" role="status" aria-label={t('conversation.run.modeling')} />
          : message.role === 'assistant'
          ? <div className="message-markdown">
              <Markdown remarkPlugins={markdownPlugins} components={markdownComponents} skipHtml>
                {message.text}
              </Markdown>
            </div>
          : <p className="message-text">{message.text}</p>}
        {message.error && (
          <p className="message-error" role="alert" data-error-code={message.error.code}>
            {errorText}
          </p>
        )}
        {message.sources.length > 0 && (
          <ul className="message-sources" aria-label={t('conversation.sources')}>
            {message.sources.map((source) => {
              const key = JSON.stringify([source.kind, source.root_id, source.path, source.sha256, source.url])
              const href = source.kind === 'web' ? sourceLink(source.url) : undefined
              const label = source.title || source.path || source.url || t(`conversation.sourceKind.${source.kind}`)

              return <li key={key}>{href ? <a href={href} target="_blank" rel="noreferrer">{label}</a> : label}</li>
            })}
          </ul>
        )}
      </div>
      {!loading && <div className="entry-actions" data-copy-status={copyStatus ?? undefined}>
        <button type="button" className="icon-button message-copy" disabled={!copyText} onClick={() => void copyMessage()}
          aria-label={t('conversation.copy')} title={t(copyStatus === 'copied' ? 'conversation.copied' : 'conversation.copy')}>
          <Icon name={copyStatus === 'copied' ? 'check' : 'copy'} size={16} />
        </button>
        <span role="status" className={copyStatus === 'copyError' ? 'message-copy-error' : 'sr-only'}>
          {copyStatus && t(`conversation.${copyStatus}`)}
        </span>
      </div>}
    </article>
  )
}
