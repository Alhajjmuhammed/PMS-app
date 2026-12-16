import type { Metadata } from 'next';
import { Inter } from 'next/font/google';
import './globals.css';
import { AuthProvider } from '@/contexts/AuthContext';
import RouteGuard from '@/components/RouteGuard';
import ApiNotices from '@/components/ApiNotices';
import UnsavedGuard from '@/components/UnsavedGuard';
import LanguageBoundary from '@/components/LanguageBoundary';

const inter = Inter({ subsets: ['latin'] });

export const metadata: Metadata = {
  title: 'Easyfix PMS - Property Management System',
  description: 'Complete hotel management solution',
  icons: { icon: '/easyfix-icon.png', apple: '/easyfix-icon.png' },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className={inter.className}>
        <UnsavedGuard />
        <AuthProvider>
          <LanguageBoundary>
            <RouteGuard>{children}</RouteGuard>
            <ApiNotices />
          </LanguageBoundary>
        </AuthProvider>
      </body>
    </html>
  );
}
