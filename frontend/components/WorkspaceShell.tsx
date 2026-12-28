'use client';

import { type ReactNode, useEffect, useState } from 'react';
import Link from 'next/link';
import {
  Activity, Bell, Camera, Download, History, ChartNoAxesCombined, LayoutDashboard, MapPin,
  Shield, ShieldCheck, Upload, Video,
} from 'lucide-react';

const navigation = [
  { label: 'Overall Dashboard', target: '#overview', icon: LayoutDashboard },
  { label: 'Live CCTV Monitoring', target: '/live', icon: Camera },
  { label: 'Video Upload & Analysis', target: '/dashboard', icon: Video },
  { label: 'Crowd Density', target: '#density', icon: Activity },
  { label: 'Zone Monitoring', target: '#zones', icon: MapPin },
  { label: 'Risk Assessment', target: '#risk', icon: Shield },
  { label: 'Alerts & Notifications', target: '#alerts', icon: Bell },
  { label: 'Crowd Analytics', target: '#analytics', icon: ChartNoAxesCombined },
  { label: 'Historical Analytics', target: '#history', icon: History },
  { label: 'Reports', target: '#reports', icon: Download },
];

export function WorkspaceShell({ analysis = false, live = false, hasResults = true, status, children }: {
  analysis?: boolean;
  live?: boolean;
  hasResults?: boolean;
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
            const route = target.startsWith('/');
            const current = analysis ? target === '/dashboard' : live ? target === '/live' : section === target;
            const content = <><Icon size={17} aria-hidden="true" /><span>{label}</span></>;
            if (!hasResults && !route && target !== '#overview' && target !== '#history') {
              return <span key={target} aria-disabled="true" title="Open a completed recording to view this section">{content}</span>;
            }
            return route || analysis || live ? (
              <Link key={target} href={route ? target : `/${target}`} aria-current={current ? 'page' : undefined}>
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
          <span className="breadcrumb">Monitoring <span>/</span> <strong>{analysis ? 'Video Analysis' : live ? 'Live CCTV' : 'Overview'}</strong></span>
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
