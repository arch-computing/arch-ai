# Arch Agent React Native SDK

Drop-in autonomous support modal and hooks for React Native applications (iOS & Android).

## Installation

```bash
npm install react-native
```

Copy `ArchAgent.tsx` into your components directory.

## Quickstart

```tsx
import React from 'react';
import { View, Button } from 'react-native';
import { ArchAgentProvider, useArchAgent } from './sdks/react_native/ArchAgent';

function MainScreen() {
  const { openChat } = useArchAgent();
  return (
    <View style={{ flex: 1, justifyContent: 'center', alignItems: 'center' }}>
      <Button title="Need Help? Chat with Archie" onPress={openChat} />
    </View>
  );
}

export default function App() {
  return (
    <ArchAgentProvider apiUrl="http://localhost:8000" agentName="Archie">
      <MainScreen />
    </ArchAgentProvider>
  );
}
```
