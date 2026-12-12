'use client';
import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
export default function NewReservationPage() {
  const router = useRouter();
  useEffect(() => { router.replace('/reservations?new=1'); }, [router]);
  return null;
}
