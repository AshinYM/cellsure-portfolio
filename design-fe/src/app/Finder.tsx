import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { useNavigate } from 'react-router'
import { Icon } from '../components/Icon'
import type { NavItem } from './nav'

/** 찾기 상자. 열릴 때만 그려서 다른 확인 상자와 섞이지 않게 한다. 포커스 가두기와 Esc는 <dialog>가 맡는다. */
function FinderDialog({ items, onClose }: { items: NavItem[]; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [query, setQuery] = useState('')
  const [index, setIndex] = useState(0)
  const navigate = useNavigate()
  const word = query.trim().toLowerCase()
  const found = items.filter((item) => `${item.name} ${item.about}`.toLowerCase().includes(word))

  useEffect(() => {
    const element = dialog.current
    if (!element || element.open) return
    if (typeof element.showModal === 'function') element.showModal()
    else element.setAttribute('open', '')
  }, [])

  const go = (item: NavItem | undefined) => {
    if (!item) return
    onClose()
    navigate(item.to)
  }
  const onKey = (event: KeyboardEvent) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      setIndex((current) => Math.min(found.length - 1, Math.max(0, current + (event.key === 'ArrowDown' ? 1 : -1))))
    } else if (event.key === 'Enter') {
      event.preventDefault()
      go(found[index])
    }
  }
  return (
    <dialog ref={dialog} className="finder" aria-label="화면 찾기" onClose={onClose} onCancel={onClose} onClick={(event) => event.target === dialog.current && onClose()}>
      <input role="combobox" aria-label="화면 찾기" aria-expanded="true" aria-controls="finder-list" aria-activedescendant={found[index] ? `finder-${index}` : undefined} autoFocus placeholder="화면 이름이나 하는 일로 찾기" value={query} onChange={(event) => { setQuery(event.target.value); setIndex(0) }} onKeyDown={onKey} />
      {found.length === 0 ? <p className="empty">맞는 화면이 없습니다.</p> : (
        <ul id="finder-list" role="listbox" aria-label="화면">
          {found.map((item, position) => (
            <li key={item.to} id={`finder-${position}`} role="option" aria-selected={position === index} onMouseEnter={() => setIndex(position)} onClick={() => go(item)}>
              <Icon name={item.icon} /><b>{item.name}</b><span>{item.about}</span>
            </li>
          ))}
        </ul>
      )}
    </dialog>
  )
}

/** 화면 찾기(⌘K / Ctrl+K). 이름이나 한 줄 설명으로 화면을 찾아 바로 옮겨 간다. 내비 설명을 한곳에서 훑어보는 자리이기도 하다. */
export function Finder({ items }: { items: NavItem[] }) {
  const [isOpen, setIsOpen] = useState(false)
  useEffect(() => {
    const shortcut = (event: globalThis.KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setIsOpen(true)
      }
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [])
  return (
    <>
      <button type="button" className="finder-trigger" onClick={() => setIsOpen(true)}><Icon name="search" size={15} />화면 찾기 <kbd>⌘K</kbd></button>
      {isOpen && <FinderDialog items={items} onClose={() => setIsOpen(false)} />}
    </>
  )
}
