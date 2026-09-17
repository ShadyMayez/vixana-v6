/// <reference types="vite/client" />
/// <reference types="vitest/globals" />
/// <reference types="@testing-library/jest-dom" />

interface Window {
  vixanaDesktop?: {
    minimize: () => void;
    toggleMaximize: () => void;
    close: () => void;
  };
}
