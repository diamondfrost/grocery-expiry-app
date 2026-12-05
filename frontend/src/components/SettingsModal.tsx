import React, { useState } from 'react';
import { Bell, Eye, Mail, Send, Settings, X } from 'lucide-react';
import { api } from '../api';
import type { AppSettings } from '../types';

interface SettingsModalProps {
  settings: AppSettings;
  browserPermission: NotificationPermission | 'unsupported';
  onRequestBrowserPermission: () => void;
  onSaved: (updated: AppSettings) => void;
  onClose: () => void;
}

export const SettingsModal: React.FC<SettingsModalProps> = ({
  settings,
  browserPermission,
  onRequestBrowserPermission,
  onSaved,
  onClose,
}) => {
  const [reminderDays, setReminderDays] = useState(
    String(settings.reminder_days_before)
  );
  const [browserEnabled, setBrowserEnabled] = useState(
    settings.browser_notifications_enabled
  );
  const [emailEnabled, setEmailEnabled] = useState(
    settings.email_notifications_enabled
  );
  const [recipientEmail, setRecipientEmail] = useState(
    settings.recipient_email ?? ''
  );
  const [smtpHost, setSmtpHost] = useState(settings.smtp_host ?? '');
  const [smtpPort, setSmtpPort] = useState(String(settings.smtp_port ?? 587));
  const [smtpUsername, setSmtpUsername] = useState(
    settings.smtp_username ?? ''
  );
  const [smtpPassword, setSmtpPassword] = useState(
    settings.has_smtp_password ? '__KEEP__' : ''
  );
  const [smtpUseTls, setSmtpUseTls] = useState(settings.smtp_use_tls);
  const [geminiApiKey, setGeminiApiKey] = useState(
    settings.has_gemini_api_key && settings.gemini_source === 'settings'
      ? '__KEEP__'
      : ''
  );

  const [saving, setSaving] = useState(false);
  const [testingEmail, setTestingEmail] = useState(false);
  const [feedback, setFeedback] = useState<{
    type: 'success' | 'error';
    text: string;
  } | null>(null);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await api.updateSettings({
        reminder_days_before: Math.max(
          0,
          Math.min(60, Number(reminderDays) || 3)
        ),
        browser_notifications_enabled: browserEnabled,
        email_notifications_enabled: emailEnabled,
        recipient_email: recipientEmail.trim() || null,
        smtp_host: smtpHost.trim() || null,
        smtp_port: Number(smtpPort) || 587,
        smtp_username: smtpUsername.trim() || null,
        smtp_password: smtpPassword,
        smtp_use_tls: smtpUseTls,
        gemini_api_key: geminiApiKey,
      });
      onSaved(updated);
      setFeedback({ type: 'success', text: 'Settings saved!' });
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err instanceof Error ? err.message : 'Failed to save settings.',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleTestEmail = async () => {
    setTestingEmail(true);
    setFeedback(null);
    try {
      // Save current fields first so backend tests latest credentials
      const updated = await api.updateSettings({
        email_notifications_enabled: emailEnabled,
        recipient_email: recipientEmail.trim() || null,
        smtp_host: smtpHost.trim() || null,
        smtp_port: Number(smtpPort) || 587,
        smtp_username: smtpUsername.trim() || null,
        smtp_password: smtpPassword,
        smtp_use_tls: smtpUseTls,
      });
      onSaved(updated);
      const res = await api.sendTestEmail();
      setFeedback({ type: 'success', text: res.message });
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err instanceof Error ? err.message : 'SMTP test failed.',
      });
    } finally {
      setTestingEmail(false);
    }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-dialog modal-dialog--narrow">
        <div className="modal-header">
          <div className="settings-header__title-group">
            <Settings className="icon-md settings-header__icon" />
            <h2 className="modal-title">Reminders & AI Vision Settings</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="icon-btn"
            aria-label="Close settings"
          >
            <X className="icon-md" />
          </button>
        </div>

        <form onSubmit={handleSave} className="settings-form">
          {feedback && (
            <div
              className={`alert-banner ${
                feedback.type === 'success'
                  ? 'alert-banner--success'
                  : 'alert-banner--danger'
              }`}
            >
              {feedback.text}
            </div>
          )}

          {/* Reminder Lead Time & Browser Notifications */}
          <section className="settings-section">
            <h3 className="settings-section__title">
              <Bell className="icon-xs" /> Expiry Alert Preferences
            </h3>

            <div className="settings-row">
              <div>
                <label className="settings-row__label">
                  Remind me before expiry
                </label>
                <span className="settings-row__hint">
                  Number of days before an item expires to trigger an alert
                </span>
              </div>
              <div className="settings-row__control">
                <input
                  type="number"
                  min={0}
                  max={60}
                  value={reminderDays}
                  onChange={(e) => setReminderDays(e.target.value)}
                  className="form-input settings-days-input"
                />
                <span className="settings-days-unit">days</span>
              </div>
            </div>

            <div className="settings-row">
              <div>
                <span className="settings-row__label">
                  Browser Desktop Notifications
                </span>
                <span className="settings-row__hint">
                  Permission status: <strong>{browserPermission}</strong>
                </span>
              </div>
              <div className="settings-row__control">
                {browserPermission === 'default' && (
                  <button
                    type="button"
                    onClick={onRequestBrowserPermission}
                    className="btn btn--primary btn--sm"
                  >
                    Allow
                  </button>
                )}
                <input
                  type="checkbox"
                  checked={browserEnabled}
                  onChange={(e) => setBrowserEnabled(e.target.checked)}
                  className="settings-checkbox"
                />
              </div>
            </div>
          </section>

          {/* Optional Email Notifications (SMTP) */}
          <section className="settings-section settings-section--bordered">
            <div className="settings-section__header">
              <h3 className="settings-section__title">
                <Mail className="icon-xs" /> Optional Email Reminders (SMTP)
              </h3>
              <label className="settings-toggle-label">
                <span>Enable Email</span>
                <input
                  type="checkbox"
                  checked={emailEnabled}
                  onChange={(e) => setEmailEnabled(e.target.checked)}
                  className="settings-checkbox settings-checkbox--sm"
                />
              </label>
            </div>

            {emailEnabled && (
              <div className="settings-smtp-grid">
                <div className="form-field settings-smtp-grid__full">
                  <label className="form-label">Recipient Email</label>
                  <input
                    type="email"
                    value={recipientEmail}
                    onChange={(e) => setRecipientEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="form-input"
                  />
                </div>
                <div className="form-field">
                  <label className="form-label">SMTP Host</label>
                  <input
                    type="text"
                    value={smtpHost}
                    onChange={(e) => setSmtpHost(e.target.value)}
                    placeholder="smtp.gmail.com"
                    className="form-input"
                  />
                </div>
                <div className="form-field">
                  <label className="form-label">SMTP Port</label>
                  <input
                    type="number"
                    value={smtpPort}
                    onChange={(e) => setSmtpPort(e.target.value)}
                    placeholder="587"
                    className="form-input"
                  />
                </div>
                <div className="form-field">
                  <label className="form-label">SMTP Username</label>
                  <input
                    type="text"
                    value={smtpUsername}
                    onChange={(e) => setSmtpUsername(e.target.value)}
                    placeholder="you@gmail.com"
                    className="form-input"
                  />
                </div>
                <div className="form-field">
                  <label className="form-label">
                    SMTP Password / App Password
                  </label>
                  <input
                    type="password"
                    value={smtpPassword}
                    onFocus={() => {
                      if (smtpPassword === '__KEEP__') setSmtpPassword('');
                    }}
                    onChange={(e) => setSmtpPassword(e.target.value)}
                    placeholder="App password"
                    className="form-input"
                  />
                </div>
                <div className="settings-smtp-footer settings-smtp-grid__full">
                  <label className="settings-toggle-label">
                    <input
                      type="checkbox"
                      checked={smtpUseTls}
                      onChange={(e) => setSmtpUseTls(e.target.checked)}
                      className="settings-checkbox settings-checkbox--sm"
                    />
                    Use STARTTLS
                  </label>
                  <button
                    type="button"
                    disabled={testingEmail || !smtpHost || !recipientEmail}
                    onClick={handleTestEmail}
                    className="btn btn--secondary btn--sm"
                  >
                    <Send className="icon-xs" />
                    {testingEmail ? 'Sending...' : 'Send Test Email'}
                  </button>
                </div>
              </div>
            )}
          </section>

          {/* Hybrid AI Vision Key */}
          <section className="settings-section settings-section--bordered">
            <h3 className="settings-section__title">
              <Eye className="icon-xs" /> Unbranded Camera Vision (Hybrid)
            </h3>
            <p className="settings-section__desc">
              Built-in local TensorFlow.js camera detection works offline out of
              the box. Optionally add a <strong>Gemini API Key</strong> for
              higher-accuracy recognition on arbitrary fresh produce, meats, and
              bakery items.
            </p>
            <input
              type="password"
              value={geminiApiKey}
              onFocus={() => {
                if (geminiApiKey === '__KEEP__') setGeminiApiKey('');
              }}
              onChange={(e) => setGeminiApiKey(e.target.value)}
              placeholder={
                settings.gemini_source === 'environment'
                  ? 'Configured via GEMINI_API_KEY environment variable'
                  : 'Optional: AIzaSy...'
              }
              className="form-input"
            />
          </section>

          <div className="settings-footer">
            <button
              type="button"
              onClick={onClose}
              className="btn btn--secondary"
            >
              Close
            </button>
            <button
              type="submit"
              disabled={saving}
              className="btn btn--primary"
            >
              {saving ? 'Saving...' : 'Save Settings'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
