import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: {
    default: 'CrowdShield | Crowd Monitoring',
    template: '%s | CrowdShield',
  },
  description: 'CrowdShield helps teams monitor crowd density, occupancy, movement and safety. Predict. Protect. Prevent.',
  openGraph: {
    title: 'CrowdShield',
    description: 'Predict. Protect. Prevent.',
    type: 'website',
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
