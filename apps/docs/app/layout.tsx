import type { Metadata } from 'next';
import type { ReactNode } from 'react';
import { RootProvider } from 'fumadocs-ui/provider/next';
import { DocsSearchDialog } from '@/components/docs-search-dialog';
import './globals.css';

export const metadata: Metadata = {
  title: {
    default: 'Knowledge Hub',
    template: '%s · Knowledge Hub',
  },
  description: 'Reviewed product documentation and design system knowledge.',
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="ko" suppressHydrationWarning>
      <body className="flex min-h-screen flex-col">
        <RootProvider search={{ SearchDialog: DocsSearchDialog }}>{children}</RootProvider>
      </body>
    </html>
  );
}

