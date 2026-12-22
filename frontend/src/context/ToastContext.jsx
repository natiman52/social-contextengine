import { createContext, useCallback, useContext, useMemo, useState } from 'react'

const ToastContext = createContext(null)

export function ToastProvider({ children }) {
  const [messages, setMessages] = useState([])

  const push = useCallback((text, kind = 'success') => {
    const id = Date.now() + Math.random()
    setMessages((prev) => [...prev, { id, text, kind }])
    setTimeout(() => {
      setMessages((prev) => prev.filter((m) => m.id !== id))
    }, 5000)
  }, [])

  const value = useMemo(() => ({ push }), [push])
  return (
    <ToastContext.Provider value={value}>
      {children}
      {messages.length > 0 && (
        <ul className="messages fixed top-4 right-4 z-50 w-full max-w-sm">
          {messages.map((m) => (
            <li key={m.id} className={m.kind}>
              {m.text}
            </li>
          ))}
        </ul>
      )}
    </ToastContext.Provider>
  )
}

export function useToast() {
  return useContext(ToastContext)
}