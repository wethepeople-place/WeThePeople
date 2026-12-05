type SearchOpenListener = () => void;

const listeners = new Set<SearchOpenListener>();

export function openGlobalSearch() {
  listeners.forEach((listener) => listener());
}

export function subscribeToSearchOpen(listener: SearchOpenListener) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
