'use client';

import { useEffect } from 'react';
import { watchUnsaved } from '@/lib/unsaved';

/** Asks before typed work is lost: see lib/unsaved.ts. */
export default function UnsavedGuard() {
  useEffect(watchUnsaved, []);
  return null;
}
