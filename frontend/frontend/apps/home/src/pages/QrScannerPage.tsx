import React, { useEffect, useRef, useState } from 'react';
import { productsApi } from '@mintkitchen/api';

/**
 * ============================================================
 * Сканер QR — псевдо-сканирование чеков ФНС и добавление
 * распознанных продуктов в холодильник.
 * ============================================================
 * Поддерживаемые форматы строки QR-кода:
 *   1) Формат чека ФНС:
 *      t=20261207T1430&s=450.00&fn=...&items=Молоко:1:л;Яйца:10:шт;Сыр:200:г
 *   2) JSON:
 *      {"items":[{"name":"Молоко","quantity":1,"unit":"шт"}]}
 *   3) JSON-массив: [{"name":"Молоко","quantity":1,"unit":"шт"}]
 */

interface ScannedItem {
  id: string;
  name: string;
  quantity: number;
  unit: string;
  expiresAt: string; // YYYY-MM-DD
}

const DEFAULT_SHELF_DAYS = 7; // срок годности по умолчанию — +7 дней
const SCAN_DELAY = 800; // имитация сканирования, мс
const CAMERA_SCAN_INTERVAL = 300; // период распознавания QR с кадров камеры, мс

// ------------------------------------------------------------------
// BarcodeDetector — нативное распознавание QR-кодов в браузере
// (Chrome / Edge / Android, без внешних зависимостей).
// В TypeScript DOM-типов для него пока нет — описываем минимум сами.
// ------------------------------------------------------------------
interface DetectedBarcode {
  rawValue: string;
}

interface BarcodeDetectorLike {
  detect(source: CanvasImageSource): Promise<DetectedBarcode[]>;
}

type BarcodeDetectorCtor = new (options?: { formats?: string[] }) => BarcodeDetectorLike;

const getBarcodeDetectorCtor = (): BarcodeDetectorCtor | null => {
  const ctor = (window as unknown as { BarcodeDetector?: unknown }).BarcodeDetector;
  return typeof ctor === 'function' ? (ctor as BarcodeDetectorCtor) : null;
};

/** Понятное сообщение о причине, по которой камера не включилась. */
const describeCameraError = (error: unknown): string => {
  const name = (error as { name?: string } | null)?.name ?? '';
  switch (name) {
    case 'NotAllowedError':
    case 'SecurityError':
      return 'Доступ к камере запрещён. Разрешите использование камеры в настройках браузера — ручной ввод и пресеты ниже работают без камеры.';
    case 'NotFoundError':
    case 'OverconstrainedError':
      return 'Камера не найдена. Подключите камеру или используйте ручной ввод и пресеты ниже.';
    case 'NotReadableError':
      return 'Камера занята другим приложением. Закройте его и попробуйте снова — ручной ввод и пресеты ниже работают всегда.';
    default:
      return 'Не удалось включить камеру. Проверьте разрешения браузера — ручной ввод и пресеты ниже работают без камеры.';
  }
};

let idCounter = 0;
const makeId = () => `qr-${Date.now()}-${idCounter++}`;

const addDays = (days: number): string => {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().split('T')[0];
};

const defaultExpiry = (): string => addDays(DEFAULT_SHELF_DAYS);

const safeDecode = (value: string): string => {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
};

const toQuantity = (raw: string | number | undefined): number => {
  if (typeof raw === 'number') return Number.isFinite(raw) && raw > 0 ? raw : 1;
  const num = Number(String(raw ?? '').replace(',', '.').trim());
  return Number.isFinite(num) && num > 0 ? num : 1;
};

const makeItem = (
  name: string,
  quantity: string | number | undefined,
  unit: string | undefined
): ScannedItem => ({
  id: makeId(),
  name: name.trim(),
  quantity: toQuantity(quantity),
  unit: (unit ?? '').trim() || 'шт',
  expiresAt: defaultExpiry(),
});

/** Парсит одну позицию формата «Название:Кол-во:Ед». */
const parseTriple = (token: string): ScannedItem | null => {
  const parts = token.split(':');
  const name = (parts[0] ?? '').trim();
  if (!name) return null;
  return makeItem(name, parts[1], parts[2]);
};

/** Парсит JSON-чек. Возвращает null, если формат не JSON-объект/массив. */
const parseJsonQr = (raw: string): ScannedItem[] | null => {
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    return null;
  }

  const list = Array.isArray(data)
    ? data
    : (data as { items?: unknown } | null)?.items;

  if (!Array.isArray(list)) return null;

  const items = list
    .map((entry) => {
      if (!entry || typeof entry !== 'object') return null;
      const e = entry as { name?: unknown; quantity?: unknown; unit?: unknown };
      const name = typeof e.name === 'string' ? e.name.trim() : '';
      if (!name) return null;
      return makeItem(
        name,
        e.quantity as number | string | undefined,
        e.unit as string | undefined
      );
    })
    .filter((x): x is ScannedItem => x !== null);

  return items.length ? items : null;
};

/** Парсит чек ФНС: ищет параметр `items=` и разбивает по ';' и ':'. */
const parseFnsQr = (raw: string): ScannedItem[] | null => {
  const segments = raw.split('&');
  const itemsSeg = segments.find((seg) => /^\s*items\s*=/i.test(seg));
  if (!itemsSeg) return null;

  const value = safeDecode(itemsSeg.slice(itemsSeg.indexOf('=') + 1));
  const tokens = value
    .split(';')
    .map((t) => t.trim())
    .filter(Boolean);

  const items = tokens
    .map(parseTriple)
    .filter((x): x is ScannedItem => x !== null);

  return items.length ? items : null;
};

/** Главный парсер: определяет формат и возвращает список или null (ошибка). */
const parseQrReceipt = (raw: string): ScannedItem[] | null => {
  const text = raw.trim();
  if (!text) return null;

  // JSON-строка
  if (text.startsWith('{') || text.startsWith('[')) {
    return parseJsonQr(text);
  }

  // Формат ФНС с параметром items=
  if (/(^|&)\s*items\s*=/i.test(text)) {
    return parseFnsQr(text);
  }

  return null;
};

// Готовые тестовые QR-пресеты (чтобы демонстрировать без камеры)
const PRESETS: { label: string; value: string }[] = [
  {
    label: 'Чек: Завтрак',
    value:
      't=20261207T0900&s=320.50&fn=9288000100115107&items=Молоко:1:л;Яйца:10:шт;Хлеб:1:шт;Сыр:200:г',
  },
  {
    label: 'Чек: Ужин',
    value:
      't=20261207T1900&s=680.00&fn=9288000100115108&items=Куриное филе:500:г;Помидоры:300:г;Спагетти:1:уп;Сыр:150:г',
  },
  {
    label: 'Битый / невалидный QR',
    value: 'НЕВАЛИДНЫЙ-QR-КОД@@@ нет структуры чека',
  },
];

const fieldStyle: React.CSSProperties = {
  height: 44,
  padding: '0 14px',
  borderRadius: 12,
  border: '1px solid var(--mk-border)',
  background: 'white',
  color: 'var(--mk-coffee)',
  fontSize: 15,
  boxSizing: 'border-box',
};

const panelStyle: React.CSSProperties = {
  background: 'white',
  borderRadius: 20,
  border: '1px solid var(--mk-border)',
  boxShadow: '0 8px 24px rgba(105,77,75,0.06)',
  display: 'flex',
  flexDirection: 'column',
  gap: 16,
};

const errorBoxStyle: React.CSSProperties = {
  padding: '14px 16px',
  borderRadius: 12,
  background: '#FFF4F4',
  border: '1px solid #F3C6C6',
  display: 'flex',
  alignItems: 'flex-start',
  gap: 10,
  fontSize: 14,
  color: '#8B3A2E',
  lineHeight: 1.5,
};

const noticeBoxStyle: React.CSSProperties = {
  padding: '14px 16px',
  borderRadius: 12,
  background: '#FFF9E6',
  border: '1px solid #F0DFA8',
  display: 'flex',
  alignItems: 'flex-start',
  gap: 10,
  fontSize: 14,
  color: '#7A5B17',
  lineHeight: 1.5,
};

export default function QrScannerPage() {
  const [input, setInput] = useState('');
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [items, setItems] = useState<ScannedItem[]>([]);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [savedCount, setSavedCount] = useState<number | null>(null);

  // --- Камера и нативное распознавание QR ---
  const [cameraOn, setCameraOn] = useState(false);
  const [cameraStarting, setCameraStarting] = useState(false);
  const [cameraNotice, setCameraNotice] = useState<string | null>(null);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const scanTimerRef = useRef<number | null>(null);
  const detectingRef = useRef(false);

  const runScan = async (raw: string) => {
    setError(null);
    setSaveError(null);
    setSavedCount(null);
    setItems([]);
    setScanning(true);
    await new Promise((resolve) => setTimeout(resolve, SCAN_DELAY));
    const parsed = parseQrReceipt(raw);
    setScanning(false);
    if (!parsed || parsed.length === 0) {
      setError('Не удалось распознать QR-код чека. Проверьте формат данных');
      return;
    }
    setItems(parsed);
  };

  const handleScan = () => {
    // Ручной разбор строки: активная камера больше не нужна.
    if (cameraOn) stopCamera();
    void runScan(input);
  };

  const applyPreset = (value: string) => {
    if (cameraOn) stopCamera();
    setInput(value);
    void runScan(value);
  };

  // ==========================================================
  // Камера: getUserMedia + BarcodeDetector
  // ==========================================================
  const stopCamera = () => {
    if (scanTimerRef.current !== null) {
      window.clearInterval(scanTimerRef.current);
      scanTimerRef.current = null;
    }
    detectingRef.current = false;

    const stream = streamRef.current;
    if (stream) {
      // Обязательно останавливаем все треки — иначе камера продолжит работать.
      stream.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }

    const video = videoRef.current;
    if (video) {
      video.pause();
      video.srcObject = null;
    }

    setCameraOn(false);
  };

  const handleDetectedCode = (raw: string) => {
    stopCamera();
    setCameraNotice(null);
    // Подставляем считанный текст в поле и сразу прогоняем через парсер чека.
    setInput(raw);
    void runScan(raw);
  };

  const startDetectionLoop = (detector: BarcodeDetectorLike) => {
    if (scanTimerRef.current !== null) window.clearInterval(scanTimerRef.current);

    scanTimerRef.current = window.setInterval(() => {
      const video = videoRef.current;
      if (!video || !streamRef.current) return;
      if (video.readyState < 2) return; // ждём первые кадры
      if (detectingRef.current) return; // предыдущий кадр ещё распознаётся

      detectingRef.current = true;
      void detector
        .detect(video)
        .then((codes) => {
          const raw = codes.find((code) => code.rawValue?.trim())?.rawValue;
          if (raw && streamRef.current) handleDetectedCode(raw);
        })
        .catch(() => {
          // Отдельные кадры могут не декодироваться — просто пробуем снова.
        })
        .finally(() => {
          detectingRef.current = false;
        });
    }, CAMERA_SCAN_INTERVAL);
  };

  const startCamera = async () => {
    if (cameraStarting) return;
    setCameraNotice(null);

    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraNotice(
        'Браузер не поддерживает доступ к камере. Ручной ввод и пресеты ниже работают без неё.'
      );
      return;
    }

    const DetectorCtor = getBarcodeDetectorCtor();
    if (!DetectorCtor) {
      setCameraNotice(
        'Браузер не поддерживает распознавание QR-кодов (BarcodeDetector). Откройте страницу в Chrome, Edge или на Android — ручной ввод и пресеты ниже работают всегда.'
      );
      return;
    }

    setCameraStarting(true);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'environment' },
      });
      streamRef.current = stream;

      const video = videoRef.current;
      if (video) {
        video.srcObject = stream;
        // На iOS видео не играет без playsinline — ставим и атрибутом.
        video.setAttribute('playsinline', 'true');
        await video.play().catch(() => undefined);
      }

      const detector = new DetectorCtor({ formats: ['qr_code'] });
      setCameraOn(true);
      startDetectionLoop(detector);
    } catch (e) {
      stopCamera();
      setCameraNotice(describeCameraError(e));
    } finally {
      setCameraStarting(false);
    }
  };

  const toggleCamera = () => {
    if (cameraOn) {
      stopCamera();
      return;
    }
    void startCamera();
  };

  // Освобождаем камеру при уходе со страницы.
  useEffect(() => {
    return () => {
      if (scanTimerRef.current !== null) {
        window.clearInterval(scanTimerRef.current);
        scanTimerRef.current = null;
      }
      const stream = streamRef.current;
      if (stream) {
        stream.getTracks().forEach((track) => track.stop());
        streamRef.current = null;
      }
    };
  }, []);

  const updateItem = (id: string, patch: Partial<ScannedItem>) => {
    setItems((prev) => prev.map((it) => (it.id === id ? { ...it, ...patch } : it)));
  };

  const removeItem = (id: string) => {
    setItems((prev) => prev.filter((it) => it.id !== id));
  };

  const handleSave = async () => {
    if (!items.length || saving) return;
    setSaving(true);
    setSaveError(null);
    setSavedCount(null);

    let success = 0;
    const failed: string[] = [];

    for (const item of items) {
      const name = item.name.trim();
      if (!name) {
        failed.push('(без названия)');
        continue;
      }
      try {
        await productsApi.create({ name, expiresAt: item.expiresAt });
        success += 1;
      } catch {
        // Запасной вариант: продукта нет в справочнике — добавляем принудительно.
        try {
          await productsApi.create({ name, expiresAt: item.expiresAt, force: true });
          success += 1;
        } catch {
          failed.push(name);
        }
      }
    }

    setSaving(false);

    if (success > 0) {
      setSavedCount(success);
      setInput('');
      // Оставляем в списке только те позиции, что не удалось добавить.
      setItems((prev) => prev.filter((it) => failed.includes(it.name.trim())));
    }

    if (failed.length > 0) {
      setSaveError(
        `Не удалось добавить: ${failed.join(', ')}. Проверьте подключение и попробуйте ещё раз.`
      );
    }
  };

  const goToProducts = () => {
    // Возвращаемся в раздел «Мои продукты» (полная навигация гарантирует
    // корректный переход из отдельного MF-модуля).
    window.location.assign('/');
  };

  return (
    <div className="mk-page" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      {/* Ключевые кадры для лазерной линии сканирования */}
      <style>{`
        @keyframes mk-qr-laser {
          0%   { top: 6%;  opacity: 0.2; }
          45%  { opacity: 1; }
          100% { top: 94%; opacity: 0.2; }
        }
        .mk-qr-laser-line {
          position: absolute;
          left: 8%;
          right: 8%;
          height: 2px;
          border-radius: 2px;
          background: linear-gradient(90deg, transparent, var(--mk-mint), var(--mk-blue), var(--mk-mint), transparent);
          box-shadow: 0 0 12px rgba(154, 240, 216, 0.9), 0 0 24px rgba(148, 200, 246, 0.7);
          animation: mk-qr-laser 1.8s ease-in-out infinite;
          pointer-events: none;
        }
        .mk-qr-corner {
          position: absolute;
          width: 26px;
          height: 26px;
          border: 3px solid var(--mk-mint);
          border-radius: 4px;
          pointer-events: none;
        }
      `}</style>

      {/* Заголовок */}
      <div className="mk-page-header">
        <div>
          <h1 style={{ fontSize: 32, fontWeight: 700, color: 'var(--mk-coffee)' }}>
            📷 Сканер QR
          </h1>
          <p style={{ fontSize: 14, color: 'var(--mk-muted)', marginTop: 4 }}>
            Сканируйте чеки и добавляйте продукты в холодильник за секунды
          </p>
        </div>
      </div>

      {/* Видоискатель камеры + кнопка сканирования */}
      <div className="mk-panel" style={panelStyle}>
        <div
          style={{
            position: 'relative',
            height: 220,
            borderRadius: 18,
            overflow: 'hidden',
            background: 'radial-gradient(circle at 50% 40%, #4c3a38 0%, #2c1f1e 100%)',
            border: '1px solid var(--mk-border)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          {/* Живой видеопоток с камеры (виден только когда камера включена) */}
          <video
            ref={videoRef}
            autoPlay
            muted
            playsInline
            style={{
              position: 'absolute',
              inset: 0,
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              display: cameraOn ? 'block' : 'none',
              background: '#000',
            }}
          />

          {/* Уголки рамки */}
          <span className="mk-qr-corner" style={{ top: 14, left: 14, borderRight: 'none', borderBottom: 'none' }} />
          <span className="mk-qr-corner" style={{ top: 14, right: 14, borderLeft: 'none', borderBottom: 'none' }} />
          <span className="mk-qr-corner" style={{ bottom: 14, left: 14, borderRight: 'none', borderTop: 'none' }} />
          <span className="mk-qr-corner" style={{ bottom: 14, right: 14, borderLeft: 'none', borderTop: 'none' }} />

          {/* Лазерная линия сканирования */}
          <span className="mk-qr-laser-line" />

          {!cameraOn && (
            <div style={{ textAlign: 'center', color: 'rgba(255,255,255,0.85)', fontSize: 15 }}>
              <div style={{ fontSize: 42, marginBottom: 8 }}>📷</div>
              {scanning ? 'Сканируем QR-код…' : 'Наведите камеру на QR-код чека'}
            </div>
          )}

          {cameraOn && (
            <div
              style={{
                position: 'absolute',
                left: 0,
                right: 0,
                bottom: 12,
                textAlign: 'center',
                fontSize: 13,
                color: 'rgba(255,255,255,0.92)',
                textShadow: '0 1px 4px rgba(0,0,0,0.65)',
                padding: '0 16px',
              }}
            >
              {scanning ? 'Распознаём данные чека…' : 'Наведите рамку на QR-код — распознаём автоматически'}
            </div>
          )}
        </div>

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button
            onClick={toggleCamera}
            disabled={cameraStarting || scanning}
            style={{
              flex: '1 1 220px',
              padding: '16px 24px',
              borderRadius: 14,
              border: cameraOn ? '1px solid #F3C6C6' : 'none',
              background: cameraOn ? '#FFF4F4' : 'var(--mk-mint)',
              color: cameraOn ? '#B00020' : 'var(--mk-coffee)',
              fontSize: 16,
              fontWeight: 700,
              cursor: cameraStarting || scanning ? 'wait' : 'pointer',
              opacity: cameraStarting || scanning ? 0.7 : 1,
              boxShadow: cameraOn ? 'none' : '0 8px 20px rgba(108,200,174,0.35)',
            }}
          >
            {cameraOn
              ? '⏹ Остановить камеру'
              : cameraStarting
                ? '🎥 Включаем камеру…'
                : '🎥 Включить камеру'}
          </button>

          <button
            onClick={handleScan}
            disabled={scanning}
            style={{
              flex: '1 1 220px',
              padding: '16px 24px',
              borderRadius: 14,
              border: 'none',
              background: 'var(--mk-coffee)',
              color: 'white',
              fontSize: 16,
              fontWeight: 700,
              cursor: scanning ? 'wait' : 'pointer',
              opacity: scanning ? 0.7 : 1,
              boxShadow: '0 8px 20px rgba(105,77,75,0.25)',
            }}
          >
            {scanning ? '⏳ Сканирование…' : '📷 Отсканировать QR-код'}
          </button>
        </div>

        {/* Понятное уведомление, если камера/распознавание недоступны */}
        {cameraNotice && (
          <div role="status" style={noticeBoxStyle}>
            <span style={{ fontSize: 18 }}>ℹ️</span>
            <span>{cameraNotice}</span>
          </div>
        )}
      </div>

      {/* Ввод / вставка QR-кода + пресеты */}
      <div className="mk-panel" style={panelStyle}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <label style={{ fontSize: 13, fontWeight: 600, color: 'var(--mk-coffee)' }}>
            Строка QR-кода
          </label>
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Вставьте строку QR-кода: t=20261207T1430&s=450.00&fn=...&items=Молоко:1:л;Яйца:10:шт;Сыр:200:г"
            rows={4}
            style={{
              width: '100%',
              padding: '12px 14px',
              borderRadius: 12,
              border: '1px solid var(--mk-border)',
              background: 'var(--mk-bg-blue)',
              color: 'var(--mk-coffee)',
              fontSize: 14,
              fontFamily: 'monospace',
              resize: 'vertical',
              boxSizing: 'border-box',
            }}
          />
          <div style={{ fontSize: 12, color: 'var(--mk-muted)', lineHeight: 1.5 }}>
            Поддерживаются формат чека ФНС (<code>items=Название:Кол-во:Ед;…</code>) и JSON
            (<code>{'{"items":[{"name":"…","quantity":1,"unit":"шт"}]}'}</code>).
          </div>
        </div>

        {/* Тестовые пресеты */}
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          {PRESETS.map((preset) => (
            <button
              key={preset.label}
              onClick={() => applyPreset(preset.value)}
              disabled={scanning}
              style={{
                padding: '10px 16px',
                borderRadius: 12,
                border: '1px solid var(--mk-border)',
                background: 'var(--mk-mint-soft)',
                color: 'var(--mk-coffee)',
                fontSize: 13,
                fontWeight: 600,
                cursor: scanning ? 'wait' : 'pointer',
              }}
            >
              {preset.label}
            </button>
          ))}
        </div>

        {/* Красный блок ошибки парсинга */}
        {error && (
          <div role="alert" style={errorBoxStyle}>
            <span style={{ fontSize: 18 }}>⛔</span>
            <span>{error}</span>
          </div>
        )}
      </div>

      {/* Распознанные продукты */}
      {items.length > 0 && (
        <div className="mk-panel" style={panelStyle}>
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: 8,
            }}
          >
            <h2 style={{ fontSize: 20, fontWeight: 700, color: 'var(--mk-coffee)' }}>
              Распознано продуктов: {items.length}
            </h2>
            <span style={{ fontSize: 12, color: 'var(--mk-muted)' }}>
              Проверьте позиции и срок годности перед сохранением
            </span>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {items.map((item) => (
              <div
                key={item.id}
                style={{
                  display: 'flex',
                  flexWrap: 'wrap',
                  gap: 10,
                  alignItems: 'center',
                  padding: '12px 14px',
                  background: 'var(--mk-bg-blue)',
                  borderRadius: 14,
                  border: '1px solid var(--mk-border)',
                }}
              >
                <input
                  value={item.name}
                  onChange={(e) => updateItem(item.id, { name: e.target.value })}
                  placeholder="Название"
                  aria-label="Название продукта"
                  style={{ ...fieldStyle, flex: '1 1 160px', minWidth: 120 }}
                />
                <input
                  type="number"
                  min={0}
                  value={item.quantity}
                  onChange={(e) => updateItem(item.id, { quantity: Number(e.target.value) || 0 })}
                  aria-label="Количество"
                  title="Количество"
                  style={{ ...fieldStyle, width: 84 }}
                />
                <input
                  value={item.unit}
                  onChange={(e) => updateItem(item.id, { unit: e.target.value })}
                  placeholder="ед."
                  aria-label="Единица измерения"
                  title="Единица измерения"
                  style={{ ...fieldStyle, width: 80 }}
                />
                <input
                  type="date"
                  value={item.expiresAt}
                  onChange={(e) => updateItem(item.id, { expiresAt: e.target.value })}
                  aria-label="Срок годности"
                  title="Срок годности"
                  style={{ ...fieldStyle, width: 160 }}
                />
                <button
                  onClick={() => removeItem(item.id)}
                  title="Удалить позицию"
                  aria-label="Удалить позицию"
                  style={{
                    width: 44,
                    height: 44,
                    borderRadius: 12,
                    border: '1px solid var(--mk-border)',
                    background: 'white',
                    color: 'var(--mk-coffee)',
                    fontSize: 16,
                    cursor: 'pointer',
                  }}
                >
                  ✕
                </button>
              </div>
            ))}
          </div>

          {saveError && (
            <div role="alert" style={errorBoxStyle}>
              <span style={{ fontSize: 18 }}>⚠️</span>
              <span>{saveError}</span>
            </div>
          )}

          <button
            onClick={handleSave}
            disabled={saving}
            style={{
              padding: '15px 24px',
              borderRadius: 14,
              border: 'none',
              background: 'var(--mk-mint)',
              color: 'var(--mk-coffee)',
              fontSize: 16,
              fontWeight: 700,
              cursor: saving ? 'wait' : 'pointer',
              opacity: saving ? 0.7 : 1,
              boxShadow: '0 8px 20px rgba(108,200,174,0.35)',
            }}
          >
            {saving ? 'Добавляем…' : '✅ Добавить продукты в холодильник'}
          </button>
        </div>
      )}

      {/* Уведомление об успехе + переход в «Мои продукты» */}
      {savedCount !== null && (
        <div
          className="mk-panel"
          style={{ ...panelStyle, border: '1px solid #BFE9D8', background: 'var(--mk-mint-soft)' }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'flex-start',
              gap: 10,
              fontSize: 15,
              color: 'var(--mk-coffee)',
              lineHeight: 1.5,
            }}
          >
            <span style={{ fontSize: 22 }}>✅</span>
            <span>
              <strong>{savedCount}</strong>{' '}
              {savedCount === 1 ? 'продукт добавлен' : 'продуктов добавлено'} в холодильник!
            </span>
          </div>
          <button
            onClick={goToProducts}
            style={{
              alignSelf: 'flex-start',
              padding: '13px 22px',
              borderRadius: 14,
              border: 'none',
              background: 'var(--mk-coffee)',
              color: 'white',
              fontSize: 15,
              fontWeight: 700,
              cursor: 'pointer',
              boxShadow: '0 8px 20px rgba(105,77,75,0.25)',
            }}
          >
            Перейти в «Мои продукты» →
          </button>
        </div>
      )}
    </div>
  );
}

