import '@fontsource-variable/schibsted-grotesk'
import '@fontsource/ibm-plex-sans/latin-400.css'
import '@fontsource/ibm-plex-sans/latin-600.css'
import '@fontsource/ibm-plex-sans-condensed/latin-400.css'
import '@fontsource/ibm-plex-sans-condensed/latin-600.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './tool.css'
import { Tool } from './Tool'

createRoot(document.getElementById('root')!).render(<StrictMode><Tool /></StrictMode>)
