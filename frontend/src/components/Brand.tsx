import '@fontsource-variable/geist';
import './identity.css';

export function Brand({ loading = false }: { loading?: boolean }) {
  return (
    <span className={'clipper-mark' + (loading ? ' mark-loading' : '')}>
      <svg viewBox="0 0 40 40" width="36" height="36" fill="none" aria-hidden>
        <path d="M25 4H10a7 7 0 0 0-7 7v18a7 7 0 0 0 7 7h3L25 4Z" fill="#a68aff" />
        <path d="m26 10 11 8a2.4 2.4 0 0 1 0 4L17 36Z" fill="#65e5fc" />
        <path d="M10 14v12l8-6Z" fill="#0b0912" />
      </svg>
      Clipper
    </span>
  );
}
