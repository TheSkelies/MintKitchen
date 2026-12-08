import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { shoppingApi, type ShoppingItem } from '@mintkitchen/api';

/**
 * ============================================================
 * Умный список покупок.
 * ============================================================
 * Позволяет вручную добавлять товары, отмечать купленное,
 * удалять позиции, переносить купленное в холодильник одной
 * кнопкой и делиться/копировать список в виде текста.
 */

const inputStyle: React.CSSProperties = {
  height: 46,
  padding: '0 14px',
  borderRadius: 12,
  border: '1px solid var(--mk-border)',
  background: 'var(--mk-bg-blue)',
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

const formatAmount = (item: ShoppingItem): string => `${item.amount} ${item.unit}`.trim();

/** Формирует текстовое представление списка для «Поделиться / Скопировать». */
const formatShoppingList = (items: ShoppingItem[]): string => {
  const lines = ['🛒 Список покупок MintKitchen', ''];
  if (items.length === 0) {
    lines.push('(список пуст)');
    return lines.join('\n');
  }
  items.forEach((item, index) => {
    const mark = item.isBought ? '✅' : '⬜';
    lines.push(`${index + 1}. ${mark} ${item.name} — ${formatAmount(item)}`);
  });
  return lines.join('\n');
};

/** Копирование в буфер обмена с запасным вариантом для старых браузеров. */
const copyToClipboard = async (text: string): Promise<boolean> => {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // переходим к запасному варианту
  }

  try {
    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.style.position = 'fixed';
    textarea.style.opacity = '0';
    document.body.appendChild(textarea);
    textarea.focus();
    textarea.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
};

export default function ShoppingListPage() {
  const [items, setItems] = useState<ShoppingItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [name, setName] = useState('');
  const [amount, setAmount] = useState('1');
  const [unit, setUnit] = useState('шт');
  const [adding, setAdding] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [moving, setMoving] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const data = await shoppingApi.getAll();
      setItems(data);
    } catch (e) {
      console.error('Не удалось загрузить список покупок', e);
      setLoadError('Не удалось загрузить список покупок. Проверьте подключение к серверу.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const boughtCount = useMemo(() => items.filter((item) => item.isBought).length, [items]);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed || adding) return;

    setAdding(true);
    setActionError(null);
    setNotice(null);
    try {
      const parsed = Number(String(amount).replace(',', '.'));
      const created = await shoppingApi.add({
        name: trimmed,
        amount: Number.isFinite(parsed) && parsed > 0 ? parsed : 1,
        unit: unit.trim() || 'шт',
      });
      setItems((prev) => [...prev, ...created]);
      setName('');
      setAmount('1');
      setUnit('шт');
      setNotice(`«${trimmed}» добавлен в список`);
    } catch (e) {
      console.error('Не удалось добавить товар', e);
      setActionError('Не удалось добавить товар. Проверьте подключение и попробуйте ещё раз.');
    } finally {
      setAdding(false);
    }
  };

  const toggleBought = async (item: ShoppingItem) => {
    setBusyId(item.id);
    setActionError(null);
    const next = !item.isBought;
    // Оптимистично обновляем UI, затем синхронизируемся с бэкендом.
    setItems((prev) => prev.map((it) => (it.id === item.id ? { ...it, isBought: next } : it)));
    try {
      const updated = await shoppingApi.update(item.id, next);
      setItems((prev) => prev.map((it) => (it.id === item.id ? updated : it)));
    } catch (e) {
      console.error('Не удалось обновить позицию', e);
      setItems((prev) => prev.map((it) => (it.id === item.id ? { ...it, isBought: item.isBought } : it)));
      setActionError('Не удалось сохранить отметку «Куплено».');
    } finally {
      setBusyId(null);
    }
  };

  const removeItem = async (item: ShoppingItem) => {
    setBusyId(item.id);
    setActionError(null);
    setNotice(null);
    try {
      await shoppingApi.remove(item.id);
      setItems((prev) => prev.filter((it) => it.id !== item.id));
    } catch (e) {
      console.error('Не удалось удалить позицию', e);
      setActionError('Не удалось удалить позицию.');
    } finally {
      setBusyId(null);
    }
  };

  const moveBought = async () => {
    if (moving) return;
    setMoving(true);
    setActionError(null);
    setNotice(null);
    try {
      const result = await shoppingApi.moveBoughtToFridge();
      await load();
      setNotice(
        result.moved > 0
          ? `Перенесено в холодильник: ${result.moved}.`
          : 'Нет купленных товаров для переноса.',
      );
    } catch (e) {
      console.error('Не удалось перенести купленное', e);
      setActionError('Не удалось перенести купленное в холодильник.');
    } finally {
      setMoving(false);
    }
  };

  const shareList = async () => {
    if (sharing) return;
    setSharing(true);
    setActionError(null);
    setNotice(null);
    const text = formatShoppingList(items);

    try {
      if (typeof navigator !== 'undefined' && typeof navigator.share === 'function') {
        try {
          await navigator.share({ title: 'Список покупок MintKitchen', text });
          setNotice('Список отправлен через «Поделиться».');
          return;
        } catch (err) {
          // Пользователь отменил системный диалог — просто выходим.
          if ((err as { name?: string })?.name === 'AbortError') return;
        }
      }

      const ok = await copyToClipboard(text);
      setNotice(
        ok
          ? 'Список скопирован в буфер обмена.'
          : 'Не удалось скопировать список. Скопируйте его вручную.',
      );
    } finally {
      setSharing(false);
    }
  };
  return (
    <div className="mk-page" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div className="mk-page-header">
        <div>
          <h1 style={{ fontSize: 32, fontWeight: 700, color: 'var(--mk-coffee)' }}>
            🛒 Список покупок
          </h1>
          <p style={{ fontSize: 14, color: 'var(--mk-muted)', marginTop: 4 }}>
            {items.length} позиций · куплено {boughtCount}
          </p>
        </div>

        <div className="mk-actions">
          <button
            type="button"
            onClick={shareList}
            disabled={sharing}
            style={{
              padding: '13px 18px', borderRadius: 14, border: '1px solid var(--mk-border)',
              background: 'white', color: 'var(--mk-coffee)',
              fontSize: 15, fontWeight: 600,
              cursor: sharing ? 'wait' : 'pointer', opacity: sharing ? 0.7 : 1,
            }}
          >
            📤 Поделиться / Скопировать список
          </button>
          <button
            type="button"
            onClick={moveBought}
            disabled={moving || boughtCount === 0}
            style={{
              padding: '13px 20px', borderRadius: 14, border: 'none',
              background: boughtCount > 0 ? 'var(--mk-coffee)' : 'var(--mk-border)',
              color: 'white', fontSize: 15, fontWeight: 700,
              cursor: moving ? 'wait' : boughtCount > 0 ? 'pointer' : 'not-allowed',
              opacity: moving ? 0.8 : 1,
              boxShadow: boughtCount > 0 ? '0 6px 16px rgba(105,77,75,0.25)' : 'none',
            }}
          >
            {moving ? 'Переносим…' : '🧊 Перенести купленное в холодильник'}
          </button>
        </div>
      </div>

      {/* Добавление товара */}
      <form className="mk-panel" style={panelStyle} onSubmit={handleAdd}>
        <div style={{ fontSize: 16, fontWeight: 700, color: 'var(--mk-coffee)' }}>
          Добавить товар
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Например: Молоко"
            aria-label="Название товара"
            style={{ ...inputStyle, flex: '1 1 200px', minWidth: 160 }}
          />
          <input
            type="number"
            min={0}
            step="any"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            aria-label="Количество"
            title="Количество"
            style={{ ...inputStyle, width: 96 }}
          />
          <input
            value={unit}
            onChange={(e) => setUnit(e.target.value)}
            placeholder="ед."
            aria-label="Единица измерения"
            title="Единица измерения"
            style={{ ...inputStyle, width: 90 }}
          />
          <button
            type="submit"
            disabled={adding || !name.trim()}
            style={{
              padding: '0 22px', height: 46, borderRadius: 12, border: 'none',
              background: 'var(--mk-mint)', color: 'var(--mk-coffee)',
              fontSize: 15, fontWeight: 700,
              cursor: adding || !name.trim() ? 'not-allowed' : 'pointer',
              opacity: adding || !name.trim() ? 0.6 : 1,
            }}
          >
            {adding ? 'Добавляем…' : '+ Добавить'}
          </button>
        </div>
      </form>

      {/* Уведомления */}
      {notice && (
        <div
          style={{
            padding: '12px 16px', borderRadius: 12,
            background: 'var(--mk-mint-soft)', border: '1px solid #BFE9D8',
            color: 'var(--mk-coffee)', fontSize: 14,
          }}
        >
          ✅ {notice}
        </div>
      )}
      {actionError && (
        <div
          role="alert"
          style={{
            padding: '12px 16px', borderRadius: 12,
            background: '#FFF4F4', border: '1px solid #F3C6C6',
            color: '#8B3A2E', fontSize: 14,
          }}
        >
          ⚠️ {actionError}
        </div>
      )}
      {/* Список покупок */}
      <div className="mk-panel" style={panelStyle}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
          <div style={{ fontSize: 16, fontWeight: 700, color: 'var(--mk-coffee)' }}>
            Товары
          </div>
          {items.length > 0 && (
            <span style={{ fontSize: 13, color: 'var(--mk-muted)' }}>
              Отметьте купленное галочкой, затем перенесите в холодильник
            </span>
          )}
        </div>

        {loading ? (
          <div style={{ color: 'var(--mk-muted)' }}>Загрузка списка…</div>
        ) : loadError ? (
          <div style={{ color: '#8B3A2E', fontSize: 14 }}>{loadError}</div>
        ) : items.length === 0 ? (
          <div style={{ color: 'var(--mk-muted)', fontSize: 14 }}>
            Список пуст. Добавьте товар или отправьте недостающие ингредиенты из рецепта.
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {items.map((item) => (
              <div
                key={item.id}
                className="mk-list-row"
                style={{
                  padding: '12px 16px',
                  borderRadius: 14,
                  border: '1px solid var(--mk-border)',
                  background: item.isBought ? 'var(--mk-mint-soft)' : 'var(--mk-bg-blue)',
                  opacity: busyId === item.id ? 0.7 : 1,
                }}
              >
                <label
                  style={{
                    display: 'flex', alignItems: 'center', gap: 12,
                    flex: '1 1 200px', minWidth: 0, cursor: 'pointer',
                  }}
                >
                  <input
                    type="checkbox"
                    checked={item.isBought}
                    onChange={() => toggleBought(item)}
                    disabled={busyId === item.id}
                    style={{ width: 20, height: 20, cursor: 'pointer', accentColor: 'var(--mk-mint-dark)' }}
                  />
                  <span
                    style={{
                      fontSize: 15,
                      fontWeight: 600,
                      color: 'var(--mk-coffee)',
                      textDecoration: item.isBought ? 'line-through' : 'none',
                      wordBreak: 'break-word',
                    }}
                  >
                    {item.name}
                  </span>
                </label>

                <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                  <span style={{ fontSize: 14, color: 'var(--mk-coffee-light)', whiteSpace: 'nowrap' }}>
                    {formatAmount(item)}
                  </span>
                  <button
                    type="button"
                    onClick={() => removeItem(item)}
                    disabled={busyId === item.id}
                    title="Удалить позицию"
                    aria-label="Удалить позицию"
                    style={{
                      width: 40, height: 40, borderRadius: 12,
                      border: '1px solid var(--mk-border)', background: 'white',
                      color: 'var(--mk-coffee)', fontSize: 16,
                      cursor: busyId === item.id ? 'wait' : 'pointer',
                    }}
                  >
                    ✕
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}



