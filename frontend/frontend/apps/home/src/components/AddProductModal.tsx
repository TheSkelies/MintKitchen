import React, { useEffect, useRef, useState } from 'react';
import type { IngredientCatalogItem, Product, ProductInput } from '@mintkitchen/api';
import { ingredientsApi } from '@mintkitchen/api';

interface Props {
  onClose: () => void;
  onSubmit: (data: ProductInput) => Promise<void>;
  product?: Product | null;
}

const inputStyle: React.CSSProperties = {
  width: '100%', height: 48, marginTop: 6, padding: '0 16px',
  borderRadius: 12, border: '1px solid var(--mk-border)',
  background: 'var(--mk-bg-blue)', fontSize: 15,
  color: 'var(--mk-coffee)',
};

// Текст 400 Bad Request с бэкенда: «Продукт не найден в справочнике...»
const CATALOG_ERROR_MARKER = 'справочник';

/** Достаёт из ошибки API сообщение о продукте, которого нет в справочнике. */
const getCatalogError = (error: unknown): string | null => {
  const response = (error as { response?: { status?: number; data?: { detail?: unknown } } })?.response;
  if (!response) return null;

  const detail = response.data?.detail;
  const message = typeof detail === 'string'
    ? detail
    : Array.isArray(detail)
      ? detail.map((item) => (item as { msg?: string })?.msg ?? '').join(' ')
      : '';

  if (!message || !message.toLowerCase().includes(CATALOG_ERROR_MARKER)) return null;
  return message;
};

/** Убирает дубли из подсказок справочника. */
const uniqueByName = (items: IngredientCatalogItem[]) => {
  const seen = new Set<string>();
  return items.filter((item) => {
    const key = item.name.trim().toLowerCase();
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
};

export default function AddProductModal({ onClose, onSubmit, product }: Props) {
  const isEdit = !!product;
  const [name, setName] = useState('');
  const [expiresAt, setExpiresAt] = useState('');
  const [loading, setLoading] = useState(false);
  const [forceLoading, setForceLoading] = useState(false);

  // Автокомплит по справочнику
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [suggestions, setSuggestions] = useState<IngredientCatalogItem[]>([]);
  const [suggestionsOpen, setSuggestionsOpen] = useState(false);
  const lookupId = useRef(0);

  // Предупреждение о написании и похожие продукты из справочника
  const [warning, setWarning] = useState<string | null>(null);
  const [similar, setSimilar] = useState<IngredientCatalogItem[]>([]);
  const [canForce, setCanForce] = useState(false);

  useEffect(() => {
    if (product) {
      setName(product.name);
      setExpiresAt(product.expiresAt.split('T')[0]);
    }
  }, [product]);

  // Ищем совпадения в справочнике при вводе названия (с дебаунсом).
  useEffect(() => {
    const query = name.trim();
    if (query.length < 2) {
      setSuggestions([]);
      setCatalogLoading(false);
      return;
    }

    const requestId = lookupId.current + 1;
    lookupId.current = requestId;
    setCatalogLoading(true);

    const timer = window.setTimeout(() => {
      void ingredientsApi.search(query, 8).then((found) => {
        if (lookupId.current !== requestId) return;
        setSuggestions(uniqueByName(found));
        setCatalogLoading(false);
      });
    }, 250);

    return () => {
      window.clearTimeout(timer);
    };
  }, [name]);

  const resetFeedback = () => {
    setWarning(null);
    setSimilar([]);
    setCanForce(false);
  };

  const pickSuggestion = (item: IngredientCatalogItem) => {
    setName(item.name);
    setSuggestionsOpen(false);
    resetFeedback();
  };

  // Подтягиваем похожие продукты, если бэкенд не нашёл введённое название.
  const loadSimilar = async (query: string) => {
    if (!query.trim()) return;
    const found = await ingredientsApi.search(query, 6);
    setSimilar(uniqueByName(found));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    resetFeedback();
    setLoading(true);
    try {
      await onSubmit({ name: name.trim(), expiresAt });
      onClose();
    } catch (err) {
      const catalogError = getCatalogError(err);
      if (catalogError) {
        setWarning(catalogError);
        setCanForce(true);
        setSimilar(uniqueByName(suggestions));
        void loadSimilar(name);
      } else {
        console.error(err);
        setWarning('Не удалось сохранить продукт. Проверьте подключение и попробуйте ещё раз.');
      }
    } finally {
      setLoading(false);
    }
  };

  // Принудительное добавление продукта вне справочника (force: true).
  const handleForceSubmit = async () => {
    resetFeedback();
    setForceLoading(true);
    try {
      await onSubmit({ name: name.trim(), expiresAt, force: true });
      onClose();
    } catch (err) {
      console.error(err);
      setWarning('Не удалось добавить продукт даже принудительно. Попробуйте ещё раз.');
    } finally {
      setForceLoading(false);
    }
  };

  return (
    <div
      onClick={onClose}
      style={{
        position: 'fixed', inset: 0,
        background: 'rgba(80,55,53,0.4)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        zIndex: 1000,
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="mk-modal mk-modal--padded"
        style={{
          background: 'white', borderRadius: 24,
          display: 'flex', flexDirection: 'column', gap: 16,
          boxShadow: '0 24px 60px rgba(105,77,75,0.18)',
        }}
      >
        <div style={{
          background: 'var(--mk-coffee)', color: 'white',
          borderRadius: 12, padding: '14px 16px',
          display: 'flex', justifyContent: 'space-between', alignItems: 'center',
          fontWeight: 700, marginBottom: 4,
        }}>
          <span>{isEdit ? 'Редактировать продукт' : 'Добавить продукт'}</span>
          <span onClick={onClose} style={{ cursor: 'pointer', color: 'var(--mk-mint)' }}>✕</span>
        </div>

        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div style={{ position: 'relative' }}>
            <label style={{ fontSize: 13, fontWeight: 600, color: 'var(--mk-coffee)' }}>Название</label>
            <input
              value={name}
              onChange={(e) => { setName(e.target.value); setSuggestionsOpen(true); resetFeedback(); }}
              onFocus={() => setSuggestionsOpen(true)}
              onBlur={() => window.setTimeout(() => setSuggestionsOpen(false), 120)}
              placeholder="Например: Молоко" required autoComplete="off"
              style={inputStyle}
            />

            {catalogLoading && (
              <div style={{ marginTop: 6, fontSize: 12, color: 'var(--mk-muted)' }}>
                Проверяем по справочнику...
              </div>
            )}

            {suggestionsOpen && suggestions.length > 0 && (
              <div style={{
                position: 'absolute', top: '100%', left: 0, right: 0, marginTop: 6,
                background: 'white', border: '1px solid var(--mk-border)',
                borderRadius: 12, overflow: 'hidden', zIndex: 10,
                boxShadow: '0 12px 28px rgba(105,77,75,0.16)',
              }}>
                {suggestions.map((item) => (
                  <button
                    key={item.id || item.name}
                    type="button"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => pickSuggestion(item)}
                    style={{
                      display: 'block', width: '100%', padding: '10px 14px',
                      border: 'none', background: 'white', textAlign: 'left',
                      fontSize: 14, color: 'var(--mk-coffee)', cursor: 'pointer',
                    }}
                  >
                    {item.name}
                    {item.category && (
                      <span style={{ marginLeft: 8, fontSize: 12, color: 'var(--mk-muted)' }}>
                        {item.category}
                      </span>
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div>
            <label style={{ fontSize: 13, fontWeight: 600, color: 'var(--mk-coffee)' }}>Срок годности</label>
            <input
              type="date" value={expiresAt}
              onChange={(e) => setExpiresAt(e.target.value)} required
              style={inputStyle}
            />
          </div>

          {warning && (
            <div style={{
              padding: '12px 14px', borderRadius: 12,
              background: '#FFF4F4', border: '1px solid #F3C6C6',
              display: 'flex', flexDirection: 'column', gap: 10,
            }}>
              <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8, fontSize: 13, color: '#8B3A2E' }}>
                <span>⚠️</span>
                <span>{warning}</span>
              </div>

              {similar.length > 0 && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  <div style={{ fontSize: 12, color: 'var(--mk-coffee-light)' }}>
                    Похожие продукты из справочника:
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                    {similar.map((item) => (
                      <button
                        key={item.id || item.name}
                        type="button"
                        onClick={() => pickSuggestion(item)}
                        style={{
                          padding: '6px 12px', borderRadius: 999,
                          border: '1px solid var(--mk-border)', background: 'white',
                          color: 'var(--mk-coffee)', fontSize: 13, fontWeight: 600, cursor: 'pointer',
                        }}
                      >
                        {item.name}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {canForce && (
                <button
                  type="button"
                  onClick={handleForceSubmit}
                  disabled={forceLoading}
                  style={{
                    alignSelf: 'flex-start', padding: '10px 16px', borderRadius: 10,
                    border: 'none', background: 'var(--mk-coffee)', color: 'white',
                    fontSize: 13, fontWeight: 600,
                    cursor: forceLoading ? 'wait' : 'pointer',
                    opacity: forceLoading ? 0.7 : 1,
                  }}
                >
                  {forceLoading ? 'Добавляем...' : 'Всё равно добавить'}
                </button>
              )}
            </div>
          )}

          <div style={{ display: 'flex', gap: 12, justifyContent: 'flex-end', marginTop: 8 }}>
            <button
              type="button" onClick={onClose}
              style={{
                padding: '12px 24px', borderRadius: 12,
                border: '1px solid var(--mk-border)',
                background: 'white', color: 'var(--mk-coffee)',
                fontSize: 15, cursor: 'pointer',
              }}
            >
              Отмена
            </button>
            <button
              type="submit" disabled={loading || forceLoading}
              style={{
                padding: '12px 24px', borderRadius: 12, border: 'none',
                background: 'var(--mk-mint)', color: 'var(--mk-coffee)',
                fontSize: 15, fontWeight: 600,
                cursor: loading || forceLoading ? 'wait' : 'pointer',
                opacity: loading || forceLoading ? 0.7 : 1,
              }}
            >
              {loading ? 'Сохранение...' : isEdit ? 'Сохранить' : 'Добавить'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}