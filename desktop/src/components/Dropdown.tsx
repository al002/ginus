import { useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import { Icon, type IconName } from './Icon'

type DropdownOption<Value extends string> = {
  value: Value
  label: string
  icon?: IconName
}

type DropdownProps<Value extends string> = {
  label: string
  value: Value
  options: DropdownOption<Value>[]
  onChange: (value: Value) => void
  disabled?: boolean
  className?: string
}

export function Dropdown<Value extends string>({ label, value, options, onChange, disabled, className }: DropdownProps<Value>) {
  const id = useId()
  const trigger = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const search = useRef({ text: '', time: 0 })
  const [open, setOpen] = useState(false)
  const [activeIndex, setActiveIndex] = useState(0)
  const selectedIndex = options.findIndex(option => option.value === value)
  const selected = options[selectedIndex]

  useLayoutEffect(() => {
    if (!open) return
    document.getElementById(`${id}-${activeIndex}`)?.scrollIntoView({ block: 'nearest' })
  }, [id, open, activeIndex])

  function positionPanel() {
    const button = trigger.current
    const menu = panel.current
    if (!button || !menu?.matches(':popover-open')) return

    const rect = button.getBoundingClientRect()
    const edge = 8
    const gap = 4
    const above = rect.top - gap - edge
    const below = window.innerHeight - rect.bottom - gap - edge
    const showAbove = below < menu.scrollHeight && above > below

    menu.style.minWidth = `${Math.min(rect.width, window.innerWidth - 2 * edge)}px`
    menu.style.maxHeight = `${Math.max(0, showAbove ? above : below)}px`
    menu.style.top = showAbove ? 'auto' : `${rect.bottom + gap}px`
    menu.style.bottom = showAbove ? `${window.innerHeight - rect.top + gap}px` : 'auto'
    menu.style.left = `${Math.max(edge, Math.min(rect.left, window.innerWidth - menu.offsetWidth - edge))}px`
  }

  useLayoutEffect(() => {
    if (!open) return
    if (disabled) {
      panel.current?.hidePopover()
      return
    }
    window.addEventListener('resize', positionPanel)
    return () => window.removeEventListener('resize', positionPanel)
  }, [disabled, open])

  function show(index: number) {
    const button = trigger.current
    if (!button || !options.length) return
    button.focus()
    panel.current?.showPopover({ source: button })
    positionPanel()
    search.current = { text: '', time: 0 }
    setActiveIndex(index)
    setOpen(true)
  }

  function choose(index: number) {
    const option = options[index]
    if (!option) return
    panel.current?.hidePopover()
    trigger.current?.focus()
    onChange(option.value)
  }

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.nativeEvent.isComposing || event.altKey || event.ctrlKey || event.metaKey) return
    const { key } = event
    if (!open) {
      if (key === 'ArrowDown' || key === 'ArrowUp') {
        event.preventDefault()
        show(selectedIndex >= 0 ? selectedIndex : key === 'ArrowDown' ? 0 : options.length - 1)
      }
      return
    }

    switch (key) {
      case 'ArrowDown':
        setActiveIndex(index => Math.min(index + 1, options.length - 1))
        break
      case 'ArrowUp':
        setActiveIndex(index => Math.max(index - 1, 0))
        break
      case 'Home':
        setActiveIndex(0)
        break
      case 'End':
        setActiveIndex(options.length - 1)
        break
      case 'Enter':
      case ' ':
        choose(activeIndex)
        break
      case 'Escape':
        panel.current?.hidePopover()
        break
      case 'Tab':
        panel.current?.hidePopover()
        return
      default: {
        if (key.length !== 1) return
        const letter = key.toLocaleLowerCase()
        const previous = search.current
        const text = event.timeStamp - previous.time < 650 && previous.text !== letter ? previous.text + letter : letter
        search.current = { text, time: event.timeStamp }
        for (let step = 1; step <= options.length; step++) {
          const index = (activeIndex + step) % options.length
          if (options[index].label.toLocaleLowerCase().startsWith(text)) {
            setActiveIndex(index)
            break
          }
        }
      }
    }
    event.preventDefault()
  }

  return <div className={className ? `dropdown ${className}` : 'dropdown'}>
    <button ref={trigger} type="button" className="dropdown-trigger" role="combobox" aria-label={label}
      aria-controls={id} aria-expanded={open} aria-activedescendant={open ? `${id}-${activeIndex}` : undefined}
      disabled={disabled || !options.length} popoverTarget={id} onKeyDown={onKeyDown} onClick={event => {
        event.preventDefault()
        if (panel.current?.matches(':popover-open')) panel.current.hidePopover()
        else show(Math.max(0, selectedIndex))
      }}>
      {selected?.icon && <Icon name={selected.icon} size={13} />}
      <span className="dropdown-value" title={selected?.label}>{selected?.label ?? label}</span>
      <Icon name="selectArrows" size={11} />
    </button>
    <div ref={panel} id={id} className="dropdown-panel" popover="auto" role="listbox" aria-label={label}
      onToggle={event => setOpen(event.newState === 'open')}>
      {options.map((option, index) => <div key={option.value} id={`${id}-${index}`} className="dropdown-option"
        role="option" aria-selected={index === selectedIndex} data-active={index === activeIndex}
        onPointerMove={event => { if (event.pointerType !== 'touch') setActiveIndex(index) }} onClick={() => choose(index)}>
        <Icon name="check" size={13} className="dropdown-check" />
        {option.icon && <Icon name={option.icon} size={13} />}
        <span>{option.label}</span>
      </div>)}
    </div>
  </div>
}
