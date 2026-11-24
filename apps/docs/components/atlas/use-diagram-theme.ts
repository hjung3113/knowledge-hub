import { useSyncExternalStore } from 'react';

function subscribe(onChange: () => void) {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, { attributeFilter: ['class'] });
  return () => observer.disconnect();
}

function getTheme() {
  return document.documentElement.classList.contains('dark') ? 'dark' : 'light';
}

export function useDiagramTheme() {
  return useSyncExternalStore(subscribe, getTheme, () => null);
}
