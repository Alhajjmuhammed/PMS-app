'use client';
import { useEffect } from 'react';
import { useParams, useRouter } from 'next/navigation';
/** The reservation's details (with Edit / Cancel as allowed) are on the list page. */
export default function ReservationDetailPage() {
  const router = useRouter();
  const params = useParams();
  const id = Array.isArray(params?.id) ? params.id[0] : params?.id;
  useEffect(() => {
    router.replace(id ? `/reservations?view=${encodeURIComponent(String(id))}` : '/reservations');
  }, [router, id]);
  return null;
}
