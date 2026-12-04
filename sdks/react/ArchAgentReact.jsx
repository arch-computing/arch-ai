// sdks/react/ArchAgentReact.jsx
import React, { useState, useEffect } from 'react';

/**
 * React Component for Arch Agent
 * Usage: <ArchAgentWidget apiUrl="http://localhost:8000" />
 */
export function ArchAgentWidget({ apiUrl = 'http://localhost:8000' }) {
  useEffect(() => {
    const existing = document.querySelector('script[src*="widget.js"]');
    if (!existing) {
      const script = document.createElement('script');
      script.src = `${apiUrl}/widget.js`;
      script.setAttribute('data-api-url', apiUrl);
      document.body.appendChild(script);
    }
  }, [apiUrl]);

  return null;
}

