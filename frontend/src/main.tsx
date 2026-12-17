/** index.html's entry: renders the app into the page's root with the one stylesheet. */
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App.tsx'
import './styles/global.css'

const root = document.getElementById('root')
if (root === null) throw new Error('missing #root element')
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
