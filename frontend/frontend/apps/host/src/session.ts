/**
 * Клиентская проверка сессии для защиты маршрута /admin.
 *
 * ВАЖНО: это только UX-защита. Подпись JWT на клиенте не проверяется,
 * реальный контроль доступа выполняет бэкенд (require_admin → 401/403).
 */

export interface SessionInfo {
  token: string | null;
  role: string | null;
  isAuthenticated: boolean;
  isAdmin: boolean;
}

function decodeJwtPayload(token: string): Record<string, unknown> | null {
  const parts = token.split('.');
  if (parts.length !== 3) return null;

  try {
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
    const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4);
    const binary = atob(padded);
    const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
    const json = new TextDecoder().decode(bytes);
    return JSON.parse(json) as Record<string, unknown>;
  } catch {
    return null;
  }
}

function readStoredRole(): string | null {
  try {
    const raw = localStorage.getItem('mk_user');
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { role?: unknown };
    return typeof parsed?.role === 'string' ? parsed.role : null;
  } catch {
    return null;
  }
}

export function getSession(): SessionInfo {
  const token = localStorage.getItem('mk_token');
  const payload = token ? decodeJwtPayload(token) : null;

  const exp = typeof payload?.exp === 'number' ? payload.exp : null;
  const tokenValid = Boolean(token && payload && (!exp || exp * 1000 > Date.now()));

  const jwtRole = typeof payload?.role === 'string' ? payload.role : null;
  const role = tokenValid ? jwtRole ?? readStoredRole() : null;

  return {
    token: tokenValid ? token : null,
    role,
    isAuthenticated: tokenValid,
    isAdmin: tokenValid && role === 'admin',
  };
}
