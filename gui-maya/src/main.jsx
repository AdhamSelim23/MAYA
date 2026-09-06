import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App.jsx';
import { ThemeProvider } from './hooks/useTheme.jsx';
import './theme/global.css';
import './theme/pages.css';
import './theme/main-page.css';
import './theme/run-pages.css';
import './theme/transitions.css';
import './theme/tutorial.css';
import './theme/site-gate.css';

document.documentElement.setAttribute(
  'data-theme',
  localStorage.getItem('maya-ui-theme') || 'light'
);

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <ThemeProvider>
      <App />
    </ThemeProvider>
  </React.StrictMode>
);
