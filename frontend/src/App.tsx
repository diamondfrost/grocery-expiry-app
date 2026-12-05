import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Bell,
  CalendarCheck,
  CheckCircle2,
  Edit2,
  Infinity as InfinityIcon,
  Leaf,
  Moon,
  Package,
  PackageCheck,
  Plus,
  QrCode,
  RotateCcw,
  Search,
  Settings,
  Sparkles,
  Sun,
  Trash2,
  X,
} from 'lucide-react';
import { api } from './api';
import { AddGroceryModal, type AddModalTab } from './components/AddGroceryModal';
import { ItemForm } from './components/ItemForm';
import { NotificationDrawer } from './components/NotificationDrawer';
import { SettingsModal } from './components/SettingsModal';
import { useTheme } from './hooks/useTheme';
import type {
  AppSettings,
  GroceryItem,
  GroceryItemCreatePayload,
  NotificationItem,
} from './types';

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function cleanProductName(
  rawName?: string | null,
  barcode?: string | null
): string {
  if (!rawName) return '';
  let cleaned = rawName.trim();
  if (!cleaned) return '';

  const trimmedBarcode = barcode?.trim() ?? '';

  let prev = '';
  while (cleaned !== prev) {
    prev = cleaned;

    cleaned = cleaned
      .replace(
        /^(?:(?:bar\s*code|barcode|qr(?:\s*code)?|ean(?:-?13|-?8)?|upc(?:-?[ae])?|gtin)\s*[:#-]?\s*|code\s*[:#-]\s*)/i,
        ''
      )
      .trim();

    if (trimmedBarcode.length >= 4) {
      const escapedCode = escapeRegExp(trimmedBarcode);
      const exactCodePattern = new RegExp(
        `^[(\\[]?${escapedCode}[)\\]]?(?:\\s*[-–—:|•/]+\\s*|\\s+|$)`,
        'i'
      );
      cleaned = cleaned.replace(exactCodePattern, '').trim();
    }

    cleaned = cleaned
      .replace(/^[(\[]?\d{8,14}[)\]]?(?:\s*[-–—:|•/]+\s*|\s+|$)/, '')
      .trim();

    cleaned = cleaned.replace(/^[-–—:|•/]+\s*/, '').trim();
  }

  return cleaned;
}

function cleanBrandLabel(
  rawBrand?: string | null,
  barcode?: string | null
): string | null {
  const cleaned = cleanProductName(rawBrand, barcode);
  if (!cleaned) return null;
  if (/^unbranded(?:\s*\/\s*fresh)?$/i.test(cleaned)) return null;
  return cleaned;
}

export const App: React.FC = () => {
  const { theme, toggleTheme } = useTheme();

  const [items, setItems] = useState<GroceryItem[]>([]);
  const [categories, setCategories] = useState<string[]>([
    'Bakery & Bread',
    'Dairy & Eggs',
    'Meat & Poultry',
    'Seafood',
    'Produce - Fruits',
    'Produce - Vegetables',
    'Pantry & Dry Goods',
    'Beverages',
    'Frozen',
    'Condiments',
    'Other',
  ]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [loading, setLoading] = useState(true);

  // Filters
  const [search, setSearch] = useState('');
  const [selectedCategory, setSelectedCategory] = useState('All');
  const [statusFilter, setStatusFilter] = useState<
    'all' | 'attention' | 'expired' | 'fresh' | 'non_expiring' | 'consumed'
  >('all');

  // Modals / Drawers
  const [addModalTab, setAddModalTab] = useState<AddModalTab | null>(null);
  const [editingItem, setEditingItem] = useState<GroceryItem | null>(null);
  const [showNotifications, setShowNotifications] = useState(false);
  const [showSettings, setShowSettings] = useState(false);

  // Browser notification permission & already-alerted IDs
  const [browserPerm, setBrowserPerm] = useState<
    NotificationPermission | 'unsupported'
  >(() =>
    typeof window !== 'undefined' && 'Notification' in window
      ? Notification.permission
      : 'unsupported'
  );
  const notifiedIdsRef = useRef<Set<number>>(new Set());

  const requestBrowserPermission = async () => {
    if (!('Notification' in window)) return;
    const perm = await Notification.requestPermission();
    setBrowserPerm(perm);
  };

  const refreshData = useCallback(async () => {
    try {
      const [fetchedItems, fetchedNotifs, fetchedSettings] = await Promise.all([
        api.listItems({ include_consumed: true }),
        api.listNotifications(false),
        api.getSettings(),
      ]);
      setItems(fetchedItems);
      setNotifications(fetchedNotifs);
      setSettings(fetchedSettings);

      if (
        fetchedSettings.browser_notifications_enabled &&
        'Notification' in window &&
        Notification.permission === 'granted'
      ) {
        for (const n of fetchedNotifs) {
          if (!n.is_read && !notifiedIdsRef.current.has(n.id)) {
            notifiedIdsRef.current.add(n.id);
            try {
              new Notification(n.title, { body: n.message });
            } catch {
              // ignore browser restrictions
            }
          }
        }
      } else {
        for (const n of fetchedNotifs) {
          notifiedIdsRef.current.add(n.id);
        }
      }
    } catch {
      // ignore transient startup errors
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    api
      .listCategories()
      .then((cats) => {
        if (cats.length > 0) setCategories(cats);
      })
      .catch(() => {});
    refreshData();

    const interval = setInterval(refreshData, 60_000);
    return () => clearInterval(interval);
  }, [refreshData]);

  const stats = useMemo(() => {
    const active = items.filter((i) => !i.is_consumed);
    const expired = active.filter((i) => i.expiry_status === 'expired').length;
    const expiringSoon = active.filter(
      (i) =>
        i.expiry_status === 'expires_today' ||
        i.expiry_status === 'expiring_soon'
    ).length;
    const nonExpiring = active.filter((i) => i.does_not_expire).length;
    return {
      total: active.length,
      expired,
      expiringSoon,
      nonExpiring,
    };
  }, [items]);

  const filteredItems = useMemo(() => {
    return items.filter((item) => {
      if (statusFilter === 'consumed') {
        if (!item.is_consumed) return false;
      } else {
        if (item.is_consumed) return false;
        if (statusFilter === 'attention') {
          if (
            !['expired', 'expires_today', 'expiring_soon'].includes(
              item.expiry_status
            )
          )
            return false;
        } else if (statusFilter !== 'all') {
          if (item.expiry_status !== statusFilter) return false;
        }
      }

      if (selectedCategory !== 'All' && item.category !== selectedCategory) {
        return false;
      }

      if (search.trim()) {
        const q = search.toLowerCase();
        const hay = `${item.name} ${item.brand ?? ''} ${
          item.barcode ?? ''
        } ${item.category} ${item.storage_instructions ?? ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }

      return true;
    });
  }, [items, statusFilter, selectedCategory, search]);

  const unreadAlertsCount = useMemo(
    () => notifications.filter((n) => !n.is_read).length,
    [notifications]
  );

  const handleToggleConsumed = async (item: GroceryItem) => {
    await api.updateItem(item.id, { is_consumed: !item.is_consumed });
    await refreshData();
  };

  const handleDelete = async (id: number) => {
    await api.deleteItem(id);
    await refreshData();
  };

  const handleEditSubmit = async (payload: GroceryItemCreatePayload) => {
    if (!editingItem) return;
    const cleanedName = cleanProductName(payload.name, payload.barcode);
    await api.updateItem(editingItem.id, {
      ...payload,
      name: cleanedName || payload.name.trim(),
    });
    setEditingItem(null);
    await refreshData();
  };

  const renderExpiryBadge = (item: GroceryItem) => {
    if (item.does_not_expire) {
      return (
        <span className="badge badge--non-expiring">
          <InfinityIcon className="icon-xs" />
          Does Not Expire
        </span>
      );
    }

    const days = item.days_until_expiry ?? 0;
    if (item.expiry_status === 'expired') {
      const overdue = Math.abs(days);
      return (
        <span className="badge badge--expired">
          <AlertTriangle className="icon-xs" />
          Expired {overdue} {overdue === 1 ? 'day' : 'days'} ago
        </span>
      );
    }

    if (item.expiry_status === 'expires_today') {
      return (
        <span className="badge badge--today">
          <AlertTriangle className="icon-xs" />
          Expires Today!
        </span>
      );
    }

    if (item.expiry_status === 'expiring_soon') {
      return (
        <span className="badge badge--soon">
          Expires in {days} {days === 1 ? 'day' : 'days'}
        </span>
      );
    }

    return (
      <span className="badge badge--fresh">
        Fresh • {days} {days === 1 ? 'day' : 'days'} left
      </span>
    );
  };

  return (
    <div className="app-shell">
      {/* Top Navbar */}
      <header className="app-header">
        <div className="app-header__inner">
          <div className="brand">
            <div className="brand__logo">
              <Leaf className="icon-md" />
            </div>
            <div>
              <h1 className="brand__title">FreshKeep</h1>
              <p className="brand__subtitle">
                Smart Grocery Scanner & Expiry Tracker
              </p>
            </div>
          </div>

          <div className="header-actions">
            {/* Light / Dark Mode Toggle */}
            <button
              type="button"
              onClick={toggleTheme}
              title={
                theme === 'dark'
                  ? 'Switch to Light Mode'
                  : 'Switch to Dark Mode'
              }
              className="header-btn header-btn--theme"
            >
              {theme === 'dark' ? (
                <>
                  <Sun className="icon-sm theme-icon--sun" />
                  <span className="theme-toggle__label">Light</span>
                </>
              ) : (
                <>
                  <Moon className="icon-sm theme-icon--moon" />
                  <span className="theme-toggle__label">Dark</span>
                </>
              )}
            </button>

            {/* Notifications Bell */}
            <button
              type="button"
              onClick={() => setShowNotifications(true)}
              className="header-btn"
              aria-label="Open expiry reminders"
            >
              <Bell className="icon-sm" />
              {unreadAlertsCount > 0 && (
                <span className="notif-btn__badge">{unreadAlertsCount}</span>
              )}
            </button>

            {/* Settings */}
            <button
              type="button"
              onClick={() => setShowSettings(true)}
              className="header-btn"
              aria-label="Open settings"
            >
              <Settings className="icon-sm" />
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="app-main">
        {/* Urgent Expiring Banner */}
        {(stats.expired > 0 || stats.expiringSoon > 0) && (
          <div className="urgent-banner">
            <div className="urgent-banner__body">
              <div className="urgent-banner__icon">
                <AlertTriangle className="icon-md" />
              </div>
              <div className="urgent-banner__text">
                <strong>Expiry Reminder:</strong>{' '}
                {stats.expired > 0 && (
                  <span className="urgent-banner__expired">
                    {stats.expired} expired{' '}
                  </span>
                )}
                {stats.expired > 0 && stats.expiringSoon > 0 && 'and '}
                {stats.expiringSoon > 0 && (
                  <span className="urgent-banner__soon">
                    {stats.expiringSoon} expiring soon
                  </span>
                )}{' '}
                in your kitchen.
              </div>
            </div>
            <div className="urgent-banner__actions">
              <button
                type="button"
                onClick={() => setStatusFilter('attention')}
                className="btn btn--warning btn--sm"
              >
                Show Items
              </button>
              <button
                type="button"
                onClick={() => setShowNotifications(true)}
                className="btn btn--warning-outline btn--sm"
              >
                Alert Center
              </button>
            </div>
          </div>
        )}

        {/* Quick Scan & Add Action Cards */}
        <section className="action-grid">
          <button
            type="button"
            onClick={() => setAddModalTab('barcode')}
            className="action-card action-card--primary"
          >
            <div className="action-card__icon action-card__icon--primary">
              <QrCode className="icon-lg" />
            </div>
            <div>
              <span className="action-card__title">Scan Barcode + Expiry</span>
              <span className="action-card__subtitle">
                1. Scan Barcode • 2. Scan Expiry Date
              </span>
            </div>
          </button>

          <button
            type="button"
            onClick={() => setAddModalTab('unbranded')}
            className="action-card"
          >
            <div className="action-card__icon action-card__icon--accent">
              <Sparkles className="icon-lg" />
            </div>
            <div>
              <span className="action-card__title">Detect Unbranded Item</span>
              <span className="action-card__subtitle">
                Camera AI + usual shelf-life guide
              </span>
            </div>
          </button>

          <button
            type="button"
            onClick={() => setAddModalTab('manual')}
            className="action-card"
          >
            <div className="action-card__icon action-card__icon--neutral">
              <Plus className="icon-lg" />
            </div>
            <div>
              <span className="action-card__title">Manual Entry</span>
              <span className="action-card__subtitle">
                Details, expiry & storage instructions
              </span>
            </div>
          </button>
        </section>

        {/* Stats Row */}
        <section className="stats-grid">
          <button
            type="button"
            onClick={() => setStatusFilter('all')}
            className={`stat-card ${
              statusFilter === 'all' ? 'stat-card--active' : ''
            }`}
          >
            <span className="stat-card__label">Active Groceries</span>
            <p className="stat-card__value">{stats.total}</p>
          </button>

          <button
            type="button"
            onClick={() => setStatusFilter('attention')}
            className={`stat-card stat-card--warning ${
              statusFilter === 'attention' ? 'stat-card--active' : ''
            }`}
          >
            <span className="stat-card__label">Expiring Soon</span>
            <p className="stat-card__value">{stats.expiringSoon}</p>
          </button>

          <button
            type="button"
            onClick={() => setStatusFilter('expired')}
            className={`stat-card stat-card--danger ${
              statusFilter === 'expired' ? 'stat-card--active' : ''
            }`}
          >
            <span className="stat-card__label">Expired</span>
            <p className="stat-card__value">{stats.expired}</p>
          </button>

          <button
            type="button"
            onClick={() => setStatusFilter('non_expiring')}
            className={`stat-card stat-card--indigo ${
              statusFilter === 'non_expiring' ? 'stat-card--active' : ''
            }`}
          >
            <span className="stat-card__label">Non-Expiring</span>
            <p className="stat-card__value">{stats.nonExpiring}</p>
          </button>
        </section>

        {/* Search & Filter Controls */}
        <section className="filter-bar">
          <div className="filter-bar__controls">
            <div className="search-box">
              <Search className="icon-sm search-box__icon" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by product name, brand, barcode, or storage..."
                className="search-box__input"
              />
              {search && (
                <button
                  type="button"
                  onClick={() => setSearch('')}
                  className="search-box__clear"
                  aria-label="Clear search"
                >
                  <X className="icon-sm" />
                </button>
              )}
            </div>

            <select
              value={selectedCategory}
              onChange={(e) => setSelectedCategory(e.target.value)}
              className="category-select"
            >
              <option value="All">All Categories</option>
              {categories.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>
          </div>

          <div className="filter-pills">
            {(
              [
                { id: 'all', label: 'All Active' },
                { id: 'attention', label: 'Expiring / Expired' },
                { id: 'fresh', label: 'Fresh' },
                { id: 'non_expiring', label: 'Does Not Expire' },
                { id: 'consumed', label: 'Used / History' },
              ] as const
            ).map((pill) => (
              <button
                key={pill.id}
                type="button"
                onClick={() => setStatusFilter(pill.id)}
                className={`filter-pill ${
                  statusFilter === pill.id ? 'filter-pill--active' : ''
                }`}
              >
                {pill.label}
              </button>
            ))}
          </div>
        </section>

        {/* Inventory List */}
        <section>
          {loading ? (
            <div className="inventory-loading">Loading your groceries...</div>
          ) : filteredItems.length === 0 ? (
            <div className="empty-state">
              <PackageCheck className="empty-state__icon" />
              <h3 className="empty-state__title">
                {items.length === 0
                  ? 'Your kitchen inventory is empty'
                  : 'No items match your current filter'}
              </h3>
              <p className="empty-state__desc">
                {items.length === 0
                  ? 'Scan a product barcode followed by its expiry date, detect unbranded produce/bread/meats on camera, or add groceries manually.'
                  : 'Try clearing your search or switching status filters above.'}
              </p>
              {items.length === 0 && (
                <div className="empty-state__actions">
                  <button
                    type="button"
                    onClick={() => setAddModalTab('barcode')}
                    className="btn btn--primary"
                  >
                    <QrCode className="icon-sm" />
                    Scan Barcode + Expiry
                  </button>
                  <button
                    type="button"
                    onClick={() => setAddModalTab('unbranded')}
                    className="btn btn--secondary"
                  >
                    <Sparkles className="icon-sm empty-state__accent-icon" />
                    Detect Unbranded Item
                  </button>
                </div>
              )}
            </div>
          ) : (
            <div className="inventory-grid">
              {filteredItems.map((item) => {
                const displayBrand = cleanBrandLabel(item.brand, item.barcode);
                const displayName =
                  cleanProductName(item.name, item.barcode) ||
                  displayBrand ||
                  'Unnamed Product';

                const cardStateClass =
                  item.expiry_status === 'expired' && !item.is_consumed
                    ? 'item-card--expired'
                    : item.expiry_status === 'expires_today' &&
                      !item.is_consumed
                    ? 'item-card--today'
                    : '';

                return (
                  <div key={item.id} className={`item-card ${cardStateClass}`}>
                    {item.image_url ? (
                      <img
                        src={item.image_url}
                        alt={displayName}
                        className="item-card__thumb"
                      />
                    ) : (
                      <div className="item-card__placeholder">
                        {item.category.slice(0, 3)}
                      </div>
                    )}

                    <div className="item-card__content">
                      <div className="item-card__header">
                        <div className="item-card__title-group">
                          <h3
                            className={`item-card__title ${
                              item.is_consumed ? 'item-card__title--consumed' : ''
                            }`}
                          >
                            {displayName}
                          </h3>
                          {displayBrand && (
                            <span className="item-card__brand">
                              {displayBrand}
                            </span>
                          )}
                        </div>
                        <div className="item-card__badge-wrap">
                          {renderExpiryBadge(item)}
                        </div>
                      </div>

                      <div className="item-card__meta">
                        <span>
                          Qty: <strong>{item.quantity}</strong> {item.unit}
                        </span>
                        <span>•</span>
                        <span>{item.category}</span>
                        {!item.does_not_expire && item.expiry_date && (
                          <>
                            <span>•</span>
                            {item.expiry_scanned ? (
                              <span className="item-card__scanned-exp">
                                <CalendarCheck className="icon-xs" />
                                Scanned Exp: {item.expiry_date}
                              </span>
                            ) : (
                              <span>Exp: {item.expiry_date}</span>
                            )}
                          </>
                        )}
                      </div>

                      {/* Dedicated Storage Instructions Section for ALL items */}
                      <div className="item-card__storage">
                        <div className="item-card__storage-header">
                          <Package className="icon-xs item-card__storage-icon" />
                          <span className="item-card__storage-label">
                            Storage ({item.storage_location}):
                          </span>
                        </div>
                        <p className="item-card__storage-text">
                          {item.storage_instructions ||
                            `Store in ${item.storage_location} according to package or freshness guidelines.`}
                        </p>
                      </div>

                      {item.notes && (
                        <p className="item-card__notes">Note: {item.notes}</p>
                      )}

                      <div className="item-card__footer">
                        <span className="item-card__source">
                          {item.barcode
                            ? item.code_type === 'qr'
                              ? 'Scanned QR'
                              : 'Scanned Barcode'
                            : item.code_type === 'unbranded'
                            ? 'Unbranded Camera AI'
                            : 'Manual Entry'}
                        </span>

                        <div className="item-card__actions">
                          <button
                            type="button"
                            onClick={() => handleToggleConsumed(item)}
                            className="item-card__consume-btn"
                          >
                            {item.is_consumed ? (
                              <>
                                <RotateCcw className="icon-xs" /> Restore
                              </>
                            ) : (
                              <>
                                <CheckCircle2 className="icon-xs" /> Used
                              </>
                            )}
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingItem(item)}
                            className="icon-btn"
                            title="Edit item"
                          >
                            <Edit2 className="icon-xs" />
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDelete(item.id)}
                            className="icon-btn icon-btn--danger"
                            title="Delete item"
                          >
                            <Trash2 className="icon-xs" />
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </main>

      {/* Add / Scan Modal */}
      {addModalTab && (
        <AddGroceryModal
          initialTab={addModalTab}
          categories={categories}
          onClose={() => setAddModalTab(null)}
          onItemCreated={refreshData}
        />
      )}

      {/* Edit Item Modal */}
      {editingItem && (
        <div className="modal-backdrop">
          <div className="modal-dialog modal-dialog--narrow">
            <div className="modal-header">
              <h2 className="modal-title">Edit Grocery Item</h2>
              <button
                type="button"
                onClick={() => setEditingItem(null)}
                className="icon-btn"
                aria-label="Close edit modal"
              >
                <X className="icon-md" />
              </button>
            </div>
            <div className="modal-body">
              <ItemForm
                initialValues={{
                  barcode: editingItem.barcode,
                  code_type: editingItem.code_type,
                  name:
                    cleanProductName(editingItem.name, editingItem.barcode) ||
                    editingItem.name,
                  brand: editingItem.brand,
                  category: editingItem.category,
                  storage_location: editingItem.storage_location,
                  storage_instructions: editingItem.storage_instructions,
                  quantity: editingItem.quantity,
                  unit: editingItem.unit,
                  does_not_expire: editingItem.does_not_expire,
                  expiry_date: editingItem.expiry_date,
                  expiry_scanned: editingItem.expiry_scanned,
                  image_url: editingItem.image_url,
                  notes: editingItem.notes,
                }}
                categories={categories}
                isBarcodedFlow={Boolean(editingItem.barcode)}
                submitLabel="Update Item"
                onSubmit={handleEditSubmit}
                onCancel={() => setEditingItem(null)}
              />
            </div>
          </div>
        </div>
      )}

      {/* Notification Alert Drawer */}
      {showNotifications && (
        <NotificationDrawer
          notifications={notifications}
          browserPermission={browserPerm}
          onRequestBrowserPermission={requestBrowserPermission}
          onMarkRead={async (id) => {
            await api.markNotificationRead(id);
            await refreshData();
          }}
          onMarkAllRead={async () => {
            await api.markAllNotificationsRead();
            await refreshData();
          }}
          onClose={() => setShowNotifications(false)}
        />
      )}

      {/* Settings Modal */}
      {showSettings && settings && (
        <SettingsModal
          settings={settings}
          browserPermission={browserPerm}
          onRequestBrowserPermission={requestBrowserPermission}
          onSaved={(updated) => {
            setSettings(updated);
            refreshData();
          }}
          onClose={() => setShowSettings(false)}
        />
      )}
    </div>
  );
};
export default App;
