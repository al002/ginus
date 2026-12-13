import { useLayoutEffect, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import type { UiMessage } from '../conversation/normalize.ts'
import { MessageItem } from './MessageItem.tsx'

const NEAR_BOTTOM_PX = 64

export function MessageList({ messages, visible }: { messages: UiMessage[]; visible: boolean }) {
  const { t } = useTranslation()
  const scrollRef = useRef<HTMLDivElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const followLatest = useRef(true)

  useLayoutEffect(() => {
    const scroll = scrollRef.current
    const list = listRef.current
    if (!visible || !scroll || !list) return

    const followMessages = () => {
      if (followLatest.current) scroll.scrollTop = scroll.scrollHeight
    }

    followMessages()
    const observer = new ResizeObserver(followMessages)
    observer.observe(list)
    observer.observe(scroll)
    return () => observer.disconnect()
  }, [visible])

  return (
    <div
      ref={scrollRef}
      className="record-scroll"
      tabIndex={messages.length ? 0 : undefined}
      onScroll={(event) => {
        const { scrollHeight, clientHeight, scrollTop } = event.currentTarget
        if (clientHeight > 0) followLatest.current = scrollHeight - clientHeight - scrollTop <= NEAR_BOTTOM_PX
      }}
    >
      <div ref={listRef} className="record-column" role="log" aria-label={t('layout.conversation')} aria-live="polite" aria-relevant="additions">
        {messages.map((message) => <MessageItem key={message.id} message={message} />)}
      </div>
    </div>
  )
}
