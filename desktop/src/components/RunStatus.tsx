import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import type { ActiveRun } from '../conversation/reducer.ts'
import { Icon } from './Icon.tsx'

export type RunAction = 'cancel' | 'resume' | 'dismiss' | 'approve' | 'reject'

type ApprovalDetails = {
  tool_name?: string
  preview?: { operation: "create" | "replace"; bytes: number; text: string; truncated: boolean }
  target?: Record<string, unknown>
}

function approvalDescription(approval: ApprovalDetails, t: TFunction) {
  const tool = approval.tool_name
  const target = approval.target ?? {}
  const path = typeof target.path === 'string' ? target.path : undefined
  const url = typeof target.url === 'string' ? target.url : undefined
  const command = typeof target.command === 'string' ? target.command :
    typeof target.cmd === 'string' ? target.cmd : undefined

  if (tool === 'write_file') return path ? t('conversation.run.approvalWriteFile', { path }) : t('conversation.run.approvalWriteFileGeneric')
  if (tool === 'read_file') return path ? t('conversation.run.approvalReadFile', { path }) : t('conversation.run.approvalReadFileGeneric')
  if (tool === 'list_files') return path ? t('conversation.run.approvalListFiles', { path }) : t('conversation.run.approvalListFilesGeneric')
  if (tool === 'delete_file') return path ? t('conversation.run.approvalDeleteFile', { path }) : t('conversation.run.approvalDeleteFileGeneric')
  if (tool === 'fetch_url') return url ? t('conversation.run.approvalFetchUrl', { url }) : t('conversation.run.approvalFetchUrlGeneric')
  if (tool === 'web_search') return t('conversation.run.approvalSearch')
  if (tool === 'shell_execute' || tool === 'execute_shell') return command ? t('conversation.run.approvalShell', { command }) : t('conversation.run.approvalShellGeneric')
  return t('conversation.run.approvalGeneric')
}

export function RunStatus({ run, disabled, onAction }: {
  run: ActiveRun | null
  disabled: boolean
  onAction: (action: RunAction) => void
}) {
  const { t } = useTranslation()
  if (!run) return null
  if (run.phase !== 'interrupted') {
    return <div className="run-status run-progress" role="status">
      <span className="message-loading" aria-hidden="true" />
      {run.phase === 'tool' && run.toolName
        ? t('conversation.run.usingTool', { name: run.toolName })
        : t(`conversation.run.${run.phase}`)}
    </div>
  }

  const approval = run.interrupt?.value && typeof run.interrupt.value === 'object' &&
    'type' in run.interrupt.value && run.interrupt.value.type === 'tool_approval'
    ? run.interrupt.value as ApprovalDetails
    : null

  if (approval) {
    const preview = approval.preview
    return (
      <div className="run-status approval-card" role="status" aria-live="polite">
        <div className="approval-copy">
          <div className="approval-heading">
            <Icon name="key" size={16} />
            <strong>{t('conversation.run.approvalTitle')}</strong>
          </div>
          <p>{approvalDescription(approval, t)}</p>
          {preview && (
            <details className="approval-preview">
              <summary>
                {t(preview.operation === 'replace' ? 'conversation.run.replacePreview' : 'conversation.run.createPreview', { bytes: preview.bytes })}
              </summary>
              <pre>{preview.text}</pre>
              {preview.truncated && <p>{t('conversation.run.previewTruncated')}</p>}
            </details>
          )}
        </div>
        <div className="run-actions approval-actions">
          <button type="button" className="approval-button is-approve" disabled={disabled} onClick={() => onAction('approve')}>
            <Icon name="check" size={15} />
            <span>{t('conversation.run.approve')}</span>
          </button>
          <button type="button" className="approval-button is-reject" disabled={disabled} onClick={() => onAction('reject')}>
            <Icon name="close" size={15} />
            <span>{t('conversation.run.reject')}</span>
          </button>
          <button type="button" className="approval-button" disabled={disabled} onClick={() => onAction('dismiss')}>
            {t('conversation.run.stopRun')}
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="run-status" role="status">
      <p>{t('conversation.run.interrupted')}</p>
      <div className="run-actions">
        <button type="button" className="text-button" disabled={disabled} onClick={() => onAction('resume')}>
          {t('conversation.run.resume')}
        </button>
        <button type="button" className="text-button" disabled={disabled} onClick={() => onAction('dismiss')}>
          {t('conversation.run.dismiss')}
        </button>
      </div>
    </div>
  )
}
