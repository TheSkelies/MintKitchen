import React, { Suspense, lazy, useEffect, useState } from 'react';
import { BrowserRouter, Routes, Route, Link, useLocation, useNavigate, Navigate } from 'react-router-dom';
import LazyVueApp from './LazyVueApp';
import { getSession } from './session';

const AuthApp = lazy(() => import('auth/AuthApp'));
const HomeApp = lazy(() => import('home/HomeApp'));

const loadRecipes = () => import('recipes/mount');
const loadExternalRecipes = () => import('recipes/mountExternal');
const loadVideo = () => import('video/mount');
const loadAdmin = () => import('admin/mount');
const loadQr = () => import('home/mountQr');
const loadShopping = () => import('home/mountShopping');

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const location = useLocation();
  const navigate = useNavigate();
  const session = getSession();

  const navItems = [
    { path: '/', icon: '🏠', label: 'Продукты' },
    { path: '/qr-scanner', icon: '📷', label: 'Сканер QR' },
    { path: '/shopping-list', icon: '🛒', label: 'Список покупок' },
    { path: '/recipes', icon: '📝', label: 'Рецепты' },
    { path: '/external-recipes', icon: '🌍', label: 'Доп. рецепты' },
    { path: '/video', icon: '🎬', label: 'Видео' },
    { path: '/profile', icon: '👤', label: 'Профиль' },
    { path: '/admin', icon: '⚙️', label: 'Админ' },
  ].filter((item) => item.path !== '/admin' || session.isAdmin);

  return (
    <aside className="mk-sidebar">
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 20 }}>
        <span style={{ fontSize: 22 }}>🌿</span>
        <span style={{ fontSize: 19, fontWeight: 700, color: 'var(--mk-coffee)' }}>MintKitchen</span>
      </div>

      <div style={{ fontSize: 11, fontWeight: 700, color: 'var(--mk-coffee-light)', letterSpacing: 1, marginBottom: 6 }}>
        МЕНЮ
      </div>

      {navItems.map((item) => {
        const isActive = location.pathname === item.path;
        return (
          <Link
            key={item.path} to={item.path}
            onClick={onNavigate}
            style={{
              display: 'flex', alignItems: 'center', gap: 12,
              padding: '12px 16px', borderRadius: 14, textDecoration: 'none',
              background: isActive ? 'var(--mk-coffee)' : 'transparent',
              color: isActive ? 'var(--mk-white)' : 'var(--mk-coffee)',
              fontWeight: isActive ? 600 : 400, fontSize: 15, transition: 'all 0.2s',
            }}
          >
            <span style={{ fontSize: 18 }}>{item.icon}</span>
            {item.label}
          </Link>
        );
      })}

      <div style={{ flex: 1 }} />

      <button
        onClick={() => {
          if (onNavigate) onNavigate();
          localStorage.removeItem('mk_token');
          localStorage.removeItem('mk_user');
          navigate('/login');
        }}
        style={{
          display: 'flex', alignItems: 'center', gap: 12, padding: '12px 16px',
          borderRadius: 14, border: 'none', background: 'transparent',
          color: 'var(--mk-coffee)', fontSize: 15, cursor: 'pointer', textAlign: 'left',
        }}
      >
        🚪 Выйти
      </button>

      <div style={{ fontSize: 12, color: 'var(--mk-coffee-light)', marginTop: 8 }}>
        v 3.0 · MintKitchen
      </div>
    </aside>
  );
}

function Loader() {
  return (
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100vh', color: 'var(--mk-muted)', fontSize: 16 }}>
      Загрузка MintKitchen...
    </div>
  );
}

function AdminGuard({ children }: { children: React.ReactNode }) {
  const session = getSession();

  if (!session.isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  if (!session.isAdmin) {
    return (
      <div style={{
        minHeight: '100vh', display: 'flex', flexDirection: 'column',
        alignItems: 'center', justifyContent: 'center', gap: 14,
        padding: 32, textAlign: 'center', background: 'var(--mk-bg)',
      }}>
        <div style={{ fontSize: 46 }}>🔒</div>
        <h1 style={{ fontSize: 28, fontWeight: 700, color: 'var(--mk-coffee)' }}>
          Доступ запрещён
        </h1>
        <p style={{ fontSize: 15, color: 'var(--mk-muted)', maxWidth: 420, lineHeight: 1.5 }}>
          Раздел «Админ-панель» доступен только пользователям с ролью «admin».
        </p>
        <Link
          to="/"
          style={{
            marginTop: 8, padding: '12px 22px', borderRadius: 12,
            background: 'var(--mk-mint)', color: 'var(--mk-coffee)',
            fontWeight: 700, textDecoration: 'none',
          }}
        >
          Вернуться на главную
        </Link>
      </div>
    );
  }

  return <>{children}</>;
}

function WithSidebar({ children }: { children: React.ReactNode }) {
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);

  // Автозакрытие выдвижного меню при смене маршрута
  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  // Блокируем прокрутку страницы, пока открыт drawer
  useEffect(() => {
    if (!menuOpen) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = previous;
    };
  }, [menuOpen]);

  const closeMenu = () => setMenuOpen(false);

  return (
    <div className="mk-shell">
      <Sidebar />
      <div className="mk-shell-divider" />

      <div className="mk-shell-content">
        {/* Компактная мобильная шапка с бургером */}
        <header className="mk-mobile-header">
          <Link to="/" className="mk-mobile-brand" onClick={closeMenu}>
            <span style={{ fontSize: 20 }}>🌿</span>
            <span>MintKitchen</span>
          </Link>
          <button
            type="button"
            className="mk-burger"
            aria-label="Открыть меню"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen(true)}
          >
            ☰
          </button>
        </header>

        <main className="mk-main">{children}</main>
      </div>

      {/* Выдвижное меню с затемнением фона */}
      {menuOpen && (
        <div className="mk-drawer-overlay" onClick={closeMenu}>
          <div
            className="mk-drawer"
            role="dialog"
            aria-modal="true"
            aria-label="Меню навигации"
            onClick={(e) => e.stopPropagation()}
          >
            <Sidebar onNavigate={closeMenu} />
          </div>
        </div>
      )}
    </div>
  );
}

function LoginRoute() {
  const navigate = useNavigate();
  return <AuthApp path="/login" onGoRegister={() => navigate('/register')} onSuccess={() => navigate('/')} />;
}

function RegisterRoute() {
  const navigate = useNavigate();
  return <AuthApp path="/register" onGoLogin={() => navigate('/login')} onSuccess={() => navigate('/')} />;
}

function ProfileRoute() {
  const navigate = useNavigate();
  return (
    <AuthApp
      path="/profile"
      onLogout={() => navigate('/login')}
      onOpenRecipe={(id) => navigate('/recipes')}  // ← ДОБАВЛЕНО
    />
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Suspense fallback={<Loader />}>
        <Routes>
          <Route path="/login" element={<LoginRoute />} />
          <Route path="/register" element={<RegisterRoute />} />
          <Route path="/" element={<WithSidebar><HomeApp /></WithSidebar>} />
          <Route path="/qr-scanner" element={<WithSidebar><LazyVueApp loader={loadQr} /></WithSidebar>} />
          <Route path="/shopping-list" element={<WithSidebar><LazyVueApp loader={loadShopping} /></WithSidebar>} />
          <Route path="/profile" element={<WithSidebar><ProfileRoute /></WithSidebar>} />
          <Route path="/recipes" element={<WithSidebar><LazyVueApp loader={loadRecipes} /></WithSidebar>} />
          <Route path="/external-recipes" element={<WithSidebar><LazyVueApp loader={loadExternalRecipes} /></WithSidebar>} />
          <Route path="/video" element={<WithSidebar><LazyVueApp loader={loadVideo} /></WithSidebar>} />
          <Route path="/admin" element={<AdminGuard><WithSidebar><LazyVueApp loader={loadAdmin} /></WithSidebar></AdminGuard>} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
