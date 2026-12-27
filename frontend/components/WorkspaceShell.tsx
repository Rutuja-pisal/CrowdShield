'use client';

import { type ReactNode, useEffect, useState } from 'react';
import Link from 'next/link';
import {
  Activity, Bell, Camera, ChartNoAxesCombined, LayoutDashboard, MapPin,
  Shield, ShieldCheck, Upload, Video,
} from 'lucide-react';

const navigation = [
  { label: 'Overall Dashboard', target: '#overview', icon: LayoutDashboard },
  { label: 'Live CCTV Monitoring', target: '#cameras', icon: Camera },
  { label: 'Video Upload & Analysis', target: '/dashboard', icon: Video },
  { label: 'Crowd Density', target: '#density', icon: Activity },
  { label: 'Zone Monitoring', target: '#zones', icon: MapPin },
  { label: 'Crowd Risk Level', target: '#risk', icon: Shield },
  { label: 'Alerts & Notifications', target: '#alerts', icon: Bell },
  { label: 'Crowd Analytics', target: '#analytics', icon: ChartNoAxesCombined },
];

export function WorkspaceShell({ analysis = false, status, children }: {
  analysis?: boolean;
  status?: ReactNode;
  children: ReactNode;
}) {
  const [section, setSection] = useState('#overview');

  useEffect(() => {
    const updateSection = () => setSection(window.location.hash || '#overview');
    updateSection();
    window.addEventListener('hashchange', updateSection);
    return () => window.removeEventListener('hashchange', updateSection);
  }, []);

  return (
    <div className="workspace">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <aside className="workspace-sidebar">
        <Link className="brand" href="/" aria-label="CrowdShield overview">
          <span className="brand-icon"><ShieldCheck size={23} /></span>
          <span><strong>CrowdShield</strong><small>Predict. Protect. Prevent.</small></span>
        </Link>
        <nav className="workspace-nav" aria-label="Workspace">
          {navigation.map(({ label, target, icon: Icon }) => {
            const upload = target === '/dashboard';
            const current = analysis ? upload : section === target;
            const content = <><Icon size={17} aria-hidden="true" /><span>{label}</span></>;
            return upload || analysis ? (
              <Link key={target} href={upload ? target : `/${target}`} aria-current={current ? 'page' : undefined}>
                {content}
              </Link>
            ) : (
              <a key={target} href={target} aria-current={current ? 'location' : undefined}>{content}</a>
            );
          })}
        </nav>
      </aside>

      <div className="workspace-content">
        <header className="workspace-header">
          <span className="breadcrumb">Monitoring <span>/</span> <strong>{analysis ? 'Video Analysis' : 'Overview'}</strong></span>
          <div className="header-actions">
            {status}
            {!analysis && <Link href="/dashboard" className="button button-primary"><Upload size={16} /> Upload Video</Link>}
          </div>
        </header>
        <main className="workspace-main" id="main-content">{children}</main>
      </div>
    </div>
  );
}
