import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import './styles.css';

try {
  ReactDOM.createRoot(document.getElementById('root')!).render(
    <React.StrictMode><App /></React.StrictMode>
  );
} catch (error) {
  const report = (window as any).__atlasReportStartup;
  report?.('React mount error: ' + (error instanceof Error ? error.stack || error.message : String(error)));
  throw error;
}
