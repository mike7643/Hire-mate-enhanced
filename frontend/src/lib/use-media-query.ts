import { useSyncExternalStore } from 'react'

/** CSS 미디어 쿼리가 맞는지. 창 크기가 바뀌면 다시 그린다. matchMedia가 없는 환경(테스트)은 맞지 않는 것으로 본다 */
export function useMediaQuery(query: string) {
  const list = () => (typeof window.matchMedia === 'function' ? window.matchMedia(query) : null)
  return useSyncExternalStore(
    (onChange) => {
      const media = list()
      media?.addEventListener('change', onChange)
      return () => media?.removeEventListener('change', onChange)
    },
    () => list()?.matches ?? false,
    () => false,
  )
}
