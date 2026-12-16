import type { CSSProperties } from 'react'

const paths = {
  layers: <path d="m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5" />,
  history: <><path d="M3 11a9 9 0 1 1 2 7M3 5v6h6" /><path d="M12 7v5l3 2" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  clock: <><circle cx="12" cy="12" r="9" /><path d="M12 6.5V12l3.5 2" /></>,
  info: <><circle cx="12" cy="12" r="9" /><path d="M12 11v5m0-9v.5" /></>,
  trash: <><path d="M4 7h16m-10 4v6m4-6v6M6 7l1 14h10l1-14M9 7V4h6v3" /></>,
  play: <path d="m8 5 12 7-12 7z" fill="currentColor" stroke="none" />,
  compose: <><path d="m14 5 5 5M4 20l5-1L21 7a2.1 2.1 0 0 0-5-5L4 14z" /><path d="M13 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-8" /></>,
  search: <><circle cx="10.5" cy="10.5" r="6.5" /><path d="m16 16 4 4" /></>,
  sessions: <><rect x="4" y="4" width="16" height="16" rx="3" /><path d="m8 9 1 1 2-2m-3 7 1 1 2-2m3-5h3m-3 6h3" /></>,
  chat: <path d="M20 11.5a8 8 0 0 1-8 8H5l-3 2 1.5-6A8 8 0 1 1 20 11.5Z" />,
  sidebar: <><rect x="3" y="4" width="18" height="16" rx="3" /><path d="M9 4v16" /></>,
  panel: <><rect x="3" y="4" width="18" height="16" rx="3" /><path d="M15 4v16" /></>,
  chevron: <path d="m9 5 7 7-7 7" />,
  down: <path d="m6 9 6 6 6-6" />,
  selectArrows: <path d="m7 9 5-5 5 5M7 15l5 5 5-5" />,
  arrow: <path d="M12 19V5m-6 6 6-6 6 6" />,
  arrowDown: <path d="M12 5v14m-6-6 6 6 6-6" />,
  arrowRight: <path d="M5 12h14m-6-6 6 6-6 6" />,
  back: <path d="M19 12H5m6-6-6 6 6 6" />,
  eye: <><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" /><circle cx="12" cy="12" r="3" /></>,
  eyeOff: <><path d="m3 3 18 18M10 5.2c.6-.1 1.3-.2 2-.2 6.5 0 10 7 10 7a19 19 0 0 1-3.4 4.3M6.1 6.1A20 20 0 0 0 2 12s3.5 7 10 7c1.6 0 3.1-.4 4.3-1M10 10a3 3 0 0 0 4 4" /></>,
  close: <path d="m6 6 12 12M6 18 18 6" />,
  folder: <path d="M3 7V5a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z" />,
  file: <><path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9zM14 3v6h6" /><path d="M8 13h8m-8 4h5" /></>,
  attach: <path d="m8 13 7-7a3 3 0 0 1 4 4L9 20a5 5 0 0 1-7-7L13 2m-8 14 10-10" />,
  globe: <><circle cx="12" cy="12" r="9" /><ellipse cx="12" cy="12" rx="4" ry="9" /><path d="M3 12h18" /></>,
  code: <path d="m7 6-6 6 6 6m10-12 6 6-6 6m-4-16-2 20" />,
  pen: <path d="m14 4 6 6M4 20l6-2L21 7a2.8 2.8 0 0 0-4-4L6 14zM6 14l4 4" />,
  spark: <path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z" />,
  settings: <><path d="m10 3-.8 2.5-2.3 1L4.4 6l-2 3.5 1.8 1.9v2.7L2.4 16l2 3.5 2.5-.5 2.3 1L10 22h4l.8-2 2.3-1 2.5.5 2-3.5-1.8-1.9v-2.7l1.8-1.9-2-3.5-2.5.5-2.3-1L14 3z" /><circle cx="12" cy="12.5" r="3" /></>,
  key: <><circle cx="8" cy="15" r="3.5" /><path d="m10.5 12.5 8-8m-2 2 2 2m-5 1 2 2" /></>,
  more: <><circle cx="5" cy="12" r=".75" /><circle cx="12" cy="12" r=".75" /><circle cx="19" cy="12" r=".75" /></>,
  check: <path d="m5 12 4 4L19 6" />,
  copy: <><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" /></>,
  refresh: <><path d="M20 11a8 8 0 0 0-14.8-4L3 9" /><path d="M3 4v5h5M4 13a8 8 0 0 0 14.8 4L21 15" /><path d="M21 20v-5h-5" /></>,
} as const

export type IconName = keyof typeof paths

export function Icon({ name, size = 18, className }: { name: IconName; size?: number; className?: string }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={className}>{paths[name]}</svg>
}

// An original, themeable mark shared by startup and the workspace.
export function BrandMark({ size = 32 }: { size?: number }) {
  return <span className="brand-mark" style={{ '--mark-size': `${size}px` } as CSSProperties} aria-hidden="true">
    <svg viewBox="0 0 40 40" fill="none"><path d="M28 12a12 12 0 1 0 3.8 12H21" stroke="currentColor" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" /><path d="m29 4 1.6 4.4L35 10l-4.4 1.6L29 16l-1.6-4.4L23 10l4.4-1.6Z" fill="currentColor" /></svg>
  </span>
}
