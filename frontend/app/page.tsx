import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { OperationsOverview } from '@/components/OperationsOverview';

export default function HomePage() {
  const demoClips = ['demo-retail.mp4', 'demo-event.mp4', 'demo-corridor.mp4'].filter(
    filename => existsSync(join(process.cwd(), 'public', filename)),
  );

  return <OperationsOverview demoClips={demoClips} />;
}
