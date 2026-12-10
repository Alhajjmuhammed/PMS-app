'use client';

import { ReactNode } from 'react';
import { PencilSquareIcon } from '@heroicons/react/24/outline';
import { SlideOver } from './ui';

interface ModalProps {
  isOpen: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  children: ReactNode;
  footer?: ReactNode;
  size?: 'sm' | 'md' | 'lg' | 'xl';
}

/**
 * Kept for existing callers; renders the standard full-height slide-over
 * (the Rooms page design) so forms never overflow the top/bottom of the screen.
 */
export default function Modal({
  isOpen,
  onClose,
  title,
  subtitle,
  children,
  footer,
  size = 'md',
}: ModalProps) {
  return (
    <SlideOver
      open={isOpen}
      onClose={onClose}
      icon={PencilSquareIcon}
      title={title}
      subtitle={subtitle}
      footer={footer}
      wide={size === 'lg' || size === 'xl'}
    >
      {children}
    </SlideOver>
  );
}
