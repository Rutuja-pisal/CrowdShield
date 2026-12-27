'use client';

import { useState } from 'react';
import { Bell, Mail } from 'lucide-react';

export interface AlertConfig {
  email_enabled: boolean;
  email_from: string;
  email_password: string;
  email_to: string;
  sustained_sec: number;
  cooldown_sec: number;
  sound_enabled: boolean;
}

export function AlertSettings({ config, onChange, locked, backendOnline }: {
  config: AlertConfig;
  onChange: (config: AlertConfig) => void;
  locked: boolean;
  backendOnline: boolean;
}) {
  const [status, setStatus] = useState<'idle' | 'testing' | 'sent' | 'failed'>('idle');
  const fieldsDisabled = locked || status === 'testing';

  const update = (field: keyof AlertConfig, value: string | boolean) => {
    setStatus('idle');
    onChange({ ...config, [field]: value });
  };

  async function testEmail(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!backendOnline || fieldsDisabled) return;
    setStatus('testing');
    try {
      const backend = process.env.NEXT_PUBLIC_BACKEND_URL || 'http://localhost:8000';
      const response = await fetch(`${backend}/api/test-email`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          email_from: config.email_from,
          email_password: config.email_password,
          email_to: config.email_to,
        }),
      });
      setStatus(response.ok ? 'sent' : 'failed');
    } catch {
      setStatus('failed');
    }
  }

  return (
    <section className="panel" id="notifications">
      <div className="panel-header">
        <div><h2>Risk notifications</h2><p>Medium risk shows a warning. High risk triggers a critical notification immediately.</p></div>
        <Bell size={18} className="panel-icon" />
      </div>
      <label className="notification-toggle mb-3">
        <input type="checkbox" checked={config.sound_enabled} disabled={fieldsDisabled}
          onChange={event => update('sound_enabled', event.target.checked)} />
        Play sound for high risk
      </label>
      <label className="notification-toggle">
        <input type="checkbox" checked={config.email_enabled} disabled={fieldsDisabled}
          onChange={event => update('email_enabled', event.target.checked)} />
        Email me for high risk
      </label>
      {config.email_enabled && (
        <form className="form-grid mt-4" onSubmit={testEmail}>
          <fieldset className="form-grid" disabled={fieldsDisabled}>
            <label>Sender Gmail address
              <input className="field" type="email" required autoComplete="off" value={config.email_from}
                onChange={event => update('email_from', event.target.value)} />
            </label>
            <label>Gmail app password
              <input className="field" type="password" required autoComplete="off" value={config.email_password}
                onChange={event => update('email_password', event.target.value)} />
            </label>
            <label>Recipient email address
              <input className="field" type="email" required autoComplete="off" value={config.email_to}
                onChange={event => update('email_to', event.target.value)} />
            </label>
          </fieldset>
          <p className="text-xs text-slate-600">Use a Gmail app password.</p>
          <a className="text-link" href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">Manage Gmail app passwords</a>
          <button type="submit" className="button" disabled={!backendOnline || fieldsDisabled}>
            <Mail size={15} /> {status === 'testing' ? 'Sending…' : 'Send test email'}
          </button>
          {status === 'sent' && <p className="notice notice-success" role="status">Test email sent.</p>}
          {status === 'failed' && <p className="notice notice-error" role="alert">Test email failed. Check the Gmail address and app password.</p>}
        </form>
      )}
    </section>
  );
}
