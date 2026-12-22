export const KB_META: Record<string, { icon: string; label: string }> = {
  global: { icon: '🏛', label: 'College' },
  private: { icon: '🔒', label: 'Private' },
  project: { icon: '📁', label: 'Project' },
  web: { icon: '🌐', label: 'Web' },
}

/** DOM id of source chip n (1-based) in one message, the target of its [n] citation. */
export function chipId(scope: string, n: number): string {
  return `cite-${scope}-${n}`
}
