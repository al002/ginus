import { forwardRef, type InputHTMLAttributes, type ReactNode } from 'react'
import { Icon } from './Icon'

type TextInputProps = InputHTMLAttributes<HTMLInputElement>

export const SettingsInput = forwardRef<HTMLInputElement, TextInputProps>(function SettingsInput(props, ref) {
  return <input ref={ref} className="settings-input" {...props} />
})

export function SettingsSecretInput({ visible, onToggleVisibility, toggleLabel, ...props }: TextInputProps & {
  visible: boolean
  onToggleVisibility: () => void
  toggleLabel: string
}) {
  return <div className="secret-input settings-secret-input">
    <SettingsInput {...props} type={visible ? 'text' : 'password'} />
    <button type="button" className="icon-button" aria-label={toggleLabel} aria-pressed={visible} onClick={onToggleVisibility}>
      <Icon name={visible ? 'eyeOff' : 'eye'} size={16} />
    </button>
  </div>
}

export function SettingsButton({ children, ...props }: React.ButtonHTMLAttributes<HTMLButtonElement> & { children: ReactNode }) {
  return <button className="button-secondary settings-button" {...props}>{children}</button>
}

export function PreferenceGroup<Value extends string>({ name, label, hint, options, value, onChange }: {
  name: string
  label: string
  hint: string
  options: readonly { value: Value; label: string }[]
  value: Value
  onChange: (value: Value) => void
}) {
  return <fieldset className="setting-field">
    <legend className="sr-only">{label}</legend>
    <div className="setting-copy">
      <span className="setting-label">{label}</span>
      <p className="setting-hint">{hint}</p>
    </div>
    <div className="setting-options">
      {options.map(option => <label key={option.value} className="radio-option">
        <input type="radio" name={name} value={option.value} checked={value === option.value}
          onChange={() => onChange(option.value)} />
        <span>{option.label}</span>
      </label>)}
    </div>
  </fieldset>
}
