import React from 'react';
import {
  AlertTriangle,
  Bell,
  BellRing,
  Check,
  CheckCheck,
  Clock,
  MailCheck,
  X,
} from 'lucide-react';
import type { NotificationItem } from '../types';

interface NotificationDrawerProps {
  notifications: NotificationItem[];
  browserPermission: NotificationPermission | 'unsupported';
  onRequestBrowserPermission: () => void;
  onMarkRead: (id: number) => void;
  onMarkAllRead: () => void;
  onClose: () => void;
}

export const NotificationDrawer: React.FC<NotificationDrawerProps> = ({
  notifications,
  browserPermission,
  onRequestBrowserPermission,
  onMarkRead,
  onMarkAllRead,
  onClose,
}) => {
  const unreadCount = notifications.filter((n) => !n.is_read).length;

  const getAlertVariantClass = (type: NotificationItem['alert_type']) => {
    switch (type) {
      case 'expired':
        return 'notif-card--expired';
      case 'expires_today':
        return 'notif-card--today';
      default:
        return 'notif-card--soon';
    }
  };

  return (
    <div className="drawer-backdrop">
      <div className="drawer-panel">
        <div className="drawer-header">
          <div className="drawer-header__title-group">
            <Bell className="icon-md drawer-header__icon" />
            <h2 className="drawer-header__title">Expiry Reminders</h2>
            {unreadCount > 0 && (
              <span className="badge badge--count">{unreadCount} new</span>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="icon-btn"
            aria-label="Close expiry reminders"
          >
            <X className="icon-md" />
          </button>
        </div>

        {browserPermission === 'default' && (
          <div className="drawer-perm-banner">
            <div className="drawer-perm-banner__text">
              Enable desktop notifications to get alerts even when FreshKeep is
              in the background.
            </div>
            <button
              type="button"
              onClick={onRequestBrowserPermission}
              className="btn btn--primary btn--sm"
            >
              <BellRing className="icon-xs" />
              Enable
            </button>
          </div>
        )}

        {unreadCount > 0 && (
          <div className="drawer-toolbar">
            <button
              type="button"
              onClick={onMarkAllRead}
              className="drawer-mark-all"
            >
              <CheckCheck className="icon-xs" />
              Mark all as read
            </button>
          </div>
        )}

        <div className="drawer-body">
          {notifications.length === 0 ? (
            <div className="drawer-empty">
              <Clock className="drawer-empty__icon" />
              <p className="drawer-empty__title">All caught up!</p>
              <p className="drawer-empty__desc">
                Reminders will appear here automatically whenever an item is
                approaching its expiry date.
              </p>
            </div>
          ) : (
            notifications.map((n) => (
              <div
                key={n.id}
                className={`notif-card ${
                  n.is_read
                    ? 'notif-card--read'
                    : getAlertVariantClass(n.alert_type)
                }`}
              >
                <div className="notif-card__header">
                  <div className="notif-card__title-group">
                    <AlertTriangle className="icon-sm" />
                    <h4 className="notif-card__title">{n.title}</h4>
                  </div>
                  {!n.is_read && (
                    <button
                      type="button"
                      onClick={() => onMarkRead(n.id)}
                      title="Mark read"
                      className="notif-card__read-btn"
                    >
                      <Check className="icon-xs" />
                    </button>
                  )}
                </div>
                <p className="notif-card__message">{n.message}</p>
                <div className="notif-card__footer">
                  <span>{new Date(n.created_at).toLocaleString()}</span>
                  {n.emailed && (
                    <span className="notif-card__emailed">
                      <MailCheck className="icon-2xs" /> Emailed
                    </span>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
