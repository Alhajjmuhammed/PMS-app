'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';

/** New requests are made in the panel of the maintenance page. */
export default function NewMaintenancePage() {
  const router = useRouter();
  useEffect(() => { router.replace('/maintenance?new=1'); }, [router]);
  return null;
}
