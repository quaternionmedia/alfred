/**
 * The colour scheme: dark until the viewer asks for light.
 *
 * Kept per browser. Storage a browser refuses is a scheme that lasts until
 * the page is closed. The colours are theme.css's.
 */
export const SCHEME_KEY = 'alfred.scheme'

const read = () => {
  try {
    return localStorage.getItem(SCHEME_KEY)
  } catch (e) {
    return null
  }
}

let scheme = read() === 'light' ? 'light' : 'dark'
const apply = () => {
  document.documentElement.dataset.theme = scheme
}

export const Theme = {
  start: apply,
  scheme: () => scheme,
  other: () => (scheme === 'dark' ? 'light' : 'dark'),
  swap() {
    scheme = Theme.other()
    apply()
    try {
      localStorage.setItem(SCHEME_KEY, scheme)
    } catch (e) {
      // This page keeps it; the next opens dark.
    }
  },
}
