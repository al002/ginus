import { useTranslation } from 'react-i18next'
import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { UiMessage } from '../conversation/normalize.ts'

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
  return (
    <article className={`record-entry is-${message.role}`}>
      <span className="entry-role">{t(message.role === 'user' ? 'conversation.you' : 'conversation.agent')}</span>
      <div className="entry-body">
        {message.role === 'assistant'
          ? <div className="message-markdown">
              <Markdown remarkPlugins={markdownPlugins} components={markdownComponents} skipHtml>
                {message.text}
              </Markdown>
            </div>
          : <p className="message-text">{message.text}</p>}
        {message.error && (
          <p className="message-error" role="alert" data-error-code={message.error.code}>
            {message.error.message || t('conversation.messageError')}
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
    </article>
  )
}
