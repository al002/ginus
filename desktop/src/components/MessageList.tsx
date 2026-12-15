import { memo, useLayoutEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { UiMessage } from '../conversation/normalize.ts'
import { Icon } from './Icon.tsx'
import { StoppedNotice } from './StoppedNotice.tsx'
import { MessageItem } from './MessageItem.tsx'

const NEAR_BOTTOM_PX = 64

export function MessageList({ messages, visible, onResume, onEdit }: { onEdit?: (id: string, text: string) => void; messages: UiMessage[]; visible: boolean; onResume?: (runId: string) => void }) {
  const { t } = useTranslation()
  const scrollRef = useRef<HTMLDivElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const followLatest = useRef(true)
  const [editing, setEditing] = useState<string | null>(null)
  const [showJump, setShowJump] = useState(false)

  useLayoutEffect(() => {
    const scroll = scrollRef.current
    const list = listRef.current
    if (!visible || !scroll || !list) return

    const updateScrollState = () => {
      if (scroll.clientHeight === 0) return
      const distanceFromBottom = scroll.scrollHeight - scroll.clientHeight - scroll.scrollTop
      followLatest.current = distanceFromBottom <= NEAR_BOTTOM_PX
      setShowJump(!followLatest.current)
    }

    const followMessages = () => {
      if (followLatest.current) scroll.scrollTop = scroll.scrollHeight
      updateScrollState()
    }

    followMessages()
    scroll.addEventListener('scroll', updateScrollState, { passive: true })
    const observer = new ResizeObserver(followMessages)
    observer.observe(list)
    observer.observe(scroll)
    return () => {
      observer.disconnect()
      scroll.removeEventListener('scroll', updateScrollState)
    }
  }, [visible])

  function jumpToLatest() {
    const scroll = scrollRef.current
    if (!scroll) return
    scroll.scrollTop = scroll.scrollHeight
    scroll.focus({ preventScroll: true })
    followLatest.current = true
    setShowJump(false)
  }

  return (
    <div className="record-viewport">
      <div ref={scrollRef} className="record-scroll" tabIndex={messages.length ? 0 : undefined}>
        <div ref={listRef} className="record-column" role="log" aria-label={t('layout.conversation')} aria-live="polite" aria-relevant="additions">
          {messages.map(message => {
            const id = message.id + ':' + message.seq
            return <MessageRow key={id} id={id} message={message} editing={editing === id}
              setEditing={setEditing} onEdit={onEdit} onResume={onResume} />
          })}
        </div>
      </div>
      {showJump && <button type="button" className="icon-button record-jump" onClick={jumpToLatest}
        aria-label={t('conversation.jumpToLatest')} title={t('conversation.jumpToLatest')}>
        <Icon name="arrowDown" size={18} />
      </button>}
    </div>
  )
}

const MessageRow = memo(function MessageRow({ id, message, editing, setEditing, onEdit, onResume }: {
  id: string
  message: UiMessage
  editing: boolean
  setEditing: (id: string | null) => void
  onEdit?: (id: string, text: string) => void
  onResume?: (runId: string) => void
}) {
  if (message.role !== 'assistant' || message.status !== 'cancelled') {
    return <MessageItem message={message} editing={editing} onEdit={onEdit}
      setEditing={open => setEditing(open ? id : null)} />
  }
  const { runId } = message
  return <>
    {message.text.trim() && <MessageItem message={message} />}
    <StoppedNotice onResume={runId && onResume ? () => onResume(runId) : undefined} />
  </>
})
