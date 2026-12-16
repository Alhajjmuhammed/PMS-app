'use client';
import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
/** The form is a panel of the list page. ?group=<id>: rooms for that group. */
export default function NewReservationPage() {
  const router = useRouter();
  useEffect(() => {
    const group = new URLSearchParams(window.location.search).get('group');
    router.replace(`/reservations?new=1${group ? `&group=${encodeURIComponent(group)}` : ''}`);
  }, [router]);
  return null;
}
