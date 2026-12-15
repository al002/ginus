// Only the composer subscribes to keystrokes. Navigation snapshots the text
// into session metadata for search and the recent list.
export function createDrafts() {
  const values = new Map<string, string>()
  const listeners = new Set<() => void>()
  return {
    read: (id: string) => values.get(id) ?? '',
    write(id: string, text: string) {
      if (text) values.set(id, text)
      else values.delete(id)
      for (const notify of listeners) notify()
    },
    subscribe(notify: () => void) {
      listeners.add(notify)
      return () => { listeners.delete(notify) }
    },
  }
}

export type Drafts = ReturnType<typeof createDrafts>
