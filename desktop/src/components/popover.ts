// The global spacing tokens resolve to CSS pixels, like DOMRect coordinates.
export function positionPopover(menu: HTMLElement, rect: DOMRect) {
  const style = getComputedStyle(menu)
  const edge = parseFloat(style.getPropertyValue('--popover-edge'))
  const gap = parseFloat(style.getPropertyValue('--popover-gap'))
  const above = rect.top - gap - edge
  const below = window.innerHeight - rect.bottom - gap - edge
  const showAbove = below < menu.scrollHeight && above > below

  menu.style.maxHeight = `${Math.max(0, showAbove ? above : below)}px`
  menu.style.top = showAbove ? 'auto' : `${rect.bottom + gap}px`
  menu.style.bottom = showAbove ? `${window.innerHeight - rect.top + gap}px` : 'auto'
  return edge
}
