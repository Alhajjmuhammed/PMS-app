'use client';

import { useEffect } from 'react';
import { useParams, useRouter } from 'next/navigation';

/** Where a notification about a request leads: it is opened on the list page. */
export default function MaintenanceDetailPage() {
  const router = useRouter();
  const params = useParams();
  const id = Array.isArray(params?.id) ? params.id[0] : params?.id;
  useEffect(() => {
    router.replace(id ? `/maintenance?view=${encodeURIComponent(String(id))}` : '/maintenance');
  }, [router, id]);
  return null;
}
