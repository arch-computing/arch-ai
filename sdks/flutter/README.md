# Arch Agent Flutter SDK

The official lightweight Flutter SDK for embedding the **Arch Agent** autonomous customer support assistant into iOS & Android mobile apps.

## Installation

Add to your `pubspec.yaml`:

```yaml
dependencies:
  flutter:
    sdk: flutter
  http: ^1.2.0
```

Copy `arch_agent_flutter.dart` into your `lib/` directory or reference as a local package.

## Quickstart

```dart
import 'package:flutter/material.dart';
import 'arch_agent_flutter.dart';

void main() => runApp(const MyApp());

class MyApp extends StatelessWidget {
  const MyApp({super.key});

  @override
  Widget build(BuildContext context) {
    final controller = ArchAgentController(
      const ArchAgentConfig(
        apiUrl: 'http://localhost:8000',
        agentName: 'Archie',
        customerName: 'Sarah Connor',
      ),
    );

    return MaterialApp(
      home: Scaffold(
        appBar: AppBar(title: const Text('Store App')),
        body: const Center(child: Text('Your Mobile App Screen')),
        floatingActionButton: FloatingActionButton(
          onPressed: () {
            showModalBottomSheet(
              context: context,
              isScrollControlled: true,
              backgroundColor: Colors.transparent,
              builder: (ctx) => ArchAgentChatSheet(controller: controller),
            );
          },
          child: const Icon(Icons.chat),
        ),
      ),
    );
  }
}
```
