import type { Metadata } from 'next';
import { Inter } from 'next/font/google';
import './globals.css';
import { AuthProvider } from '@/contexts/AuthContext';
import RouteGuard from '@/components/RouteGuard';
import ApiNotices from '@/components/ApiNotices';

const inter = Inter({ subsets: ['latin'] });

export const metadata: Metadata = {
  title: 'EasyFix PMS - Property Management System',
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
        <AuthProvider>
          <RouteGuard>{children}</RouteGuard>
          <ApiNotices />
        </AuthProvider>
      </body>
    </html>
  );
}
