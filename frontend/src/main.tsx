import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { lazy, Suspense } from 'react';
import { Brand } from './components/Brand';
const View = location.pathname.startsWith('/studio')
  ? lazy(() => import('./App'))
  : lazy(() => import('./showcase/Landing'));
import './index.css';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Suspense fallback={<Brand loading/>}><View /></Suspense>
  </StrictMode>
);
