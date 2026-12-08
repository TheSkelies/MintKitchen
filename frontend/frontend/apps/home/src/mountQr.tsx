import React from 'react';
import ReactDOM from 'react-dom/client';
import QrScannerPage from './pages/QrScannerPage';

/**
 * Функция монтирования страницы «Сканер QR» в произвольный DOM-элемент.
 * Используется host'ом (React) так же, как Vue-remotes отдают `mount(el)`.
 * Возвращает функцию очистки (unmount).
 */
export function mount(el: HTMLElement): () => void {
  // host публикует свой react-dom/client в window.__MF_REACT_DOM_CLIENT__.
  // Собственный react-dom из remote-бандла не совместим с React-host'а
  // (две копии React → «Invalid hook call»), поэтому предпочитаем host-клиент.
  const hostClient = (window as unknown as {
    __MF_REACT_DOM_CLIENT__?: { createRoot: typeof ReactDOM.createRoot };
  }).__MF_REACT_DOM_CLIENT__;
  const client = hostClient?.createRoot ? hostClient : ReactDOM;

  const root = client.createRoot(el);
  root.render(
    <React.StrictMode>
      <QrScannerPage />
    </React.StrictMode>
  );
  return () => root.unmount();
}

