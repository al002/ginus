import { forwardRef, type ComponentProps } from 'react'

export function FormTextarea({ className = '', ...props }: ComponentProps<'textarea'>) {
  return <textarea className={`settings-input form-textarea ${className}`.trim()} {...props} />
}

export const FormButton = forwardRef<HTMLButtonElement, ComponentProps<'button'> & {
  variant?: 'primary' | 'secondary' | 'text'
}>(function FormButton({ variant = 'secondary', type = 'button', className = '', ...props }, ref) {
  const variantClass = variant === 'text' ? 'text-button' : `button-${variant}`
  return <button ref={ref} type={type} className={`${variantClass} ${className}`.trim()} {...props} />
})

export function FormSwitch({ checked, onChange, label }: {
  checked: boolean
  onChange: (checked: boolean) => void
  label: string
}) {
  return <input className="switch-input" type="checkbox" role="switch" aria-label={label} checked={checked}
    onChange={event => onChange(event.target.checked)} />
}
