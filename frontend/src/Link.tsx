import type { AnchorHTMLAttributes, MouseEvent } from 'react'
import { navigate, usePath } from './navigation.ts'

type LinkProps = AnchorHTMLAttributes<HTMLAnchorElement> & { to: string }

// An <a> that switches screens without a full page reload.
export function Link({ to, onClick, ...rest }: LinkProps) {
  const path = usePath()
  const handleClick = (event: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(event)
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) {
      return
    }
    event.preventDefault()
    navigate(to)
  }
  return <a href={to} aria-current={path === to ? 'page' : undefined} onClick={handleClick} {...rest} />
}
