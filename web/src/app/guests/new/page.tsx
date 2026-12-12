'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';

export default function NewGuestPage() {
  const router = useRouter();
  useEffect(() => { router.replace('/guests?new=1'); }, [router]);
  return null;
}
