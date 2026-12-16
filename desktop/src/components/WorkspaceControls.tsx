import type { ComponentProps, ReactNode } from 'react'
import { BrandMark, Icon, type IconName } from './Icon'

export function WorkspaceBrand() {
  return <header className="rail-brand"><BrandMark size={29} /><strong>Ginus</strong></header>
}

export function NavigationItem({ icon, label, current, children, ...props }: {
  icon: IconName
  label: string
  current?: boolean
  children?: ReactNode
} & ComponentProps<'button'>) {
  return <button type="button" className="rail-row" aria-label={label} title={label}
    aria-current={current ? 'page' : undefined} {...props}>
    <Icon name={icon} size={17} />
    <span>{label}</span>
    {children}
  </button>
}

export function EmptyState({ icon, title, children }: {
  icon: IconName
  title: string
  children?: ReactNode
}) {
  return <div className="empty-state">
    <Icon name={icon} size={26} />
    <h2>{title}</h2>
    {children}
  </div>
}
