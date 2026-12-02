'use client';

import { useStaticSearch } from 'fumadocs-core/search/client/orama-static';
import { useRef, useState } from 'react';
import {
  SearchDialog,
  SearchDialogClose,
  SearchDialogContent,
  SearchDialogHeader,
  SearchDialogIcon,
  SearchDialogInput,
  SearchDialogList,
  SearchDialogOverlay,
  type SharedProps,
} from 'fumadocs-ui/components/dialog/search';
import { staticSearchOptions } from '@/lib/static-search';

export function DocsSearchDialog(props: SharedProps) {
  const [retry, setRetry] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const search = useStaticSearch({
    ...staticSearchOptions,
    from: retry ? `${staticSearchOptions.from}?retry=${retry}` : staticSearchOptions.from,
  });
  const error = search.isLoading ? undefined : search.error;

  return (
    <SearchDialog {...props} {...search} error={error}>
      <SearchDialogOverlay />
      <SearchDialogContent>
        <SearchDialogHeader>
          <SearchDialogIcon />
          <SearchDialogInput ref={inputRef} placeholder="문서 검색" />
          <SearchDialogClose />
        </SearchDialogHeader>
        <SearchDialogList />
        {error ? (
          <button
            type="button"
            className="m-3 mt-0 rounded-md border px-3 py-1.5 text-sm hover:bg-fd-accent focus-visible:ring-2"
            onClick={() => {
              inputRef.current?.focus();
              setRetry((attempt) => attempt + 1);
            }}
          >
            다시 시도
          </button>
        ) : null}
      </SearchDialogContent>
    </SearchDialog>
  );
}
