/** Landing page per role: faculty chat, admin stats. */
export const homeFor = (role: string): string => (role === 'admin' ? '/admin/stats' : '/c')
