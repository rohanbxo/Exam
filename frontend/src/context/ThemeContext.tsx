import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'

export type Theme = 'light' | 'dark'

interface ThemeContextValue {
  theme: Theme
  toggleTheme: () => void
  // OpenDyslexic, for people who find its letters easier to tell apart.
  easyFont: boolean
  toggleFont: () => void
}

// The app's old name, kept so browsers remember their theme.
const THEME_KEY = 'studyson:theme'
const FONT_KEY = 'inkling:easy-font'

const ThemeContext = createContext<ThemeContextValue | undefined>(undefined)

function getInitialTheme(): Theme {
  const stored = localStorage.getItem(THEME_KEY)
  if (stored === 'light' || stored === 'dark') {
    return stored
  }
  if (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) {
    return 'dark'
  }
  return 'light'
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<Theme>(getInitialTheme)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem(THEME_KEY, theme)
  }, [theme])

  const [easyFont, setEasyFont] = useState(() => localStorage.getItem(FONT_KEY) === 'true')

  useEffect(() => {
    document.documentElement.dataset.font = easyFont ? 'easy' : 'normal'
    localStorage.setItem(FONT_KEY, String(easyFont))
  }, [easyFont])

  const toggleFont = useCallback(() => setEasyFont((prev) => !prev), [])

  const toggleTheme = useCallback(() => {
    setTheme((prev) => (prev === 'light' ? 'dark' : 'light'))
  }, [])

  const value = useMemo(
    () => ({ theme, toggleTheme, easyFont, toggleFont }),
    [theme, toggleTheme, easyFont, toggleFont],
  )

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext)
  if (!ctx) {
    throw new Error('useTheme must be used within a ThemeProvider')
  }
  return ctx
}
