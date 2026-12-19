import React, { useId } from 'react'

export type ControlScale = 'staff' | 'citizen'

const CONTROL_BASE =
  'block w-full min-w-0 rounded-[var(--ls-radius-control)] border bg-[var(--ls-surface)] text-[var(--ls-ink)] placeholder:text-[var(--ls-muted)] transition-colors duration-[var(--ls-duration-hover)] ease-[var(--ls-ease-standard)] disabled:cursor-not-allowed disabled:bg-[var(--ls-surface-subtle)] disabled:opacity-70'

const CONTROL_SCALE_CLASSES: Record<ControlScale, string> = {
  staff: 'min-h-9 px-3 py-1.5 text-sm',
  citizen: 'min-h-11 px-3.5 py-2.5 text-base',
}

function getBorderStateClass(invalid?: boolean): string {
  return invalid
    ? 'border-[var(--ls-state-danger-fg)]'
    : 'border-[var(--ls-border-strong)] hover:border-[var(--ls-ink)]'
}

export interface InputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, 'size'> {
  scale?: ControlScale
  invalid?: boolean
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ scale = 'staff', invalid, className = '', ...props }, ref) => (
    <input
      ref={ref}
      aria-invalid={invalid || undefined}
      className={`${CONTROL_BASE} ${CONTROL_SCALE_CLASSES[scale]} ${getBorderStateClass(invalid)} ${className}`}
      {...props}
    />
  ),
)

Input.displayName = 'Input'

export interface TextareaProps extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  scale?: ControlScale
  invalid?: boolean
}

export const Textarea = React.forwardRef<HTMLTextAreaElement, TextareaProps>(
  ({ scale = 'staff', invalid, className = '', rows = 3, ...props }, ref) => (
    <textarea
      ref={ref}
      rows={rows}
      aria-invalid={invalid || undefined}
      className={`${CONTROL_BASE} ${
        scale === 'citizen' ? 'px-3.5 py-2.5 text-base' : 'px-3 py-2 text-sm'
      } ${getBorderStateClass(invalid)} ${className}`}
      {...props}
    />
  ),
)

Textarea.displayName = 'Textarea'

export interface SelectProps extends Omit<React.SelectHTMLAttributes<HTMLSelectElement>, 'size'> {
  scale?: ControlScale
  invalid?: boolean
}

export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(
  ({ scale = 'staff', invalid, className = '', children, ...props }, ref) => (
    <select
      ref={ref}
      aria-invalid={invalid || undefined}
      className={`${CONTROL_BASE} ${CONTROL_SCALE_CLASSES[scale]} ${getBorderStateClass(invalid)} ${className}`}
      {...props}
    >
      {children}
    </select>
  ),
)

Select.displayName = 'Select'

export interface FormFieldProps {
  label: string
  htmlFor?: string
  required?: boolean
  optionalText?: string
  hint?: string
  error?: string | null
  children: (controlProps: {
    id: string
    'aria-describedby'?: string
    'aria-invalid'?: true
  }) => React.ReactNode
  className?: string
}

export const FormField: React.FC<FormFieldProps> = ({
  label,
  htmlFor,
  required = false,
  optionalText,
  hint,
  error,
  children,
  className = '',
}) => {
  const autoId = useId()
  const controlId = htmlFor ?? autoId
  const hintId = hint ? `${controlId}-hint` : undefined
  const errorId = error ? `${controlId}-error` : undefined
  const describedBy = [hintId, errorId].filter(Boolean).join(' ') || undefined

  return (
    <div className={`min-w-0 space-y-1.5 ${className}`}>
      <label
        htmlFor={controlId}
        className="flex flex-wrap items-baseline gap-1.5 text-sm font-medium text-[var(--ls-ink)]"
      >
        <span>{label}</span>
        {required ? (
          <span aria-hidden="true" className="text-[var(--ls-state-danger-fg)]">
            *
          </span>
        ) : optionalText ? (
          <span className="text-xs font-normal text-[var(--ls-muted)]">{optionalText}</span>
        ) : null}
      </label>

      {children({
        id: controlId,
        'aria-describedby': describedBy,
        'aria-invalid': error ? true : undefined,
      })}

      {hint && (
        <p id={hintId} className="text-xs leading-relaxed text-[var(--ls-muted)]">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} role="alert" className="text-xs font-medium text-[var(--ls-state-danger-fg)]">
          {error}
        </p>
      )}
    </div>
  )
}
