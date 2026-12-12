'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';

/** New housekeeping tasks are created in the panel of the housekeeping page. */
export default function CreateTaskPage() {
  const router = useRouter();
  useEffect(() => { router.replace('/housekeeping?new=1'); }, [router]);
  return null;
}
