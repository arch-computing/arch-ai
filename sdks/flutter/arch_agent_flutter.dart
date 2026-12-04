// sdks/flutter/arch_agent_flutter.dart
// Arch Agent Flutter Client SDK
// Supports zero-dependency HTTP chat streaming, order tool tracking, and modal UI

import 'dart:async';
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

class ArchAgentConfig {
  final String apiUrl;
  final String agentName;
  final Color primaryColor;
  final String? customerId;
  final String? customerName;
  final String? customerEmail;

  const ArchAgentConfig({
    required this.apiUrl,
    this.agentName = 'Archie',
    this.primaryColor = const Color(0xFF4F46E5),
    this.customerId,
    this.customerName,
    this.customerEmail,
  });
}

class ArchAgentMessage {
  final String sender; // 'customer', 'ai_agent', 'human_agent'
  final String content;
  final Map<String, dynamic>? toolCall;
  final DateTime timestamp;

  ArchAgentMessage({
    required this.sender,
    required this.content,
    this.toolCall,
    DateTime? timestamp,
  }) : timestamp = timestamp ?? DateTime.now();
}

class ArchAgentController extends ChangeNotifier {
  final ArchAgentConfig config;
  late final String conversationId;
  final List<ArchAgentMessage> messages = [];
  bool isLoading = false;

  ArchAgentController(this.config) {
    conversationId = 'flutter-${DateTime.now().millisecondsSinceEpoch}';
    // Add initial greeting
    messages.add(ArchAgentMessage(
      sender: 'ai_agent',
      content: 'Hello! 👋 I am ${config.agentName}, your AI assistant. How can I help you today?',
    ));
  }

  Future<void> sendMessage(String text) async {
    if (text.trim().isEmpty) return;

    messages.add(ArchAgentMessage(sender: 'customer', content: text));
    isLoading = true;
    notifyListeners();

    try {
      final response = await http.post(
        Uri.parse('${config.apiUrl}/api/chat'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'conversation_id': conversationId,
          'message': text,
          'customer_info': {
            'id': config.customerId ?? 'guest',
            'name': config.customerName ?? 'Mobile User',
            'email': config.customerEmail ?? '',
            'channel': 'mobile_flutter',
          }
        }),
      );

      if (response.statusCode == 200) {
        final data = jsonDecode(response.body);
        messages.add(ArchAgentMessage(
          sender: data['status'] == 'escalated' ? 'human_agent' : 'ai_agent',
          content: data['reply'] ?? '',
          toolCall: data['tool_called'],
        ));
      } else {
        messages.add(ArchAgentMessage(
          sender: 'ai_agent',
          content: 'Sorry, I encountered an issue connecting to support.',
        ));
      }
    } catch (e) {
      messages.add(ArchAgentMessage(
        sender: 'ai_agent',
        content: 'Network error. Please verify your connection.',
      ));
    } finally {
      isLoading = false;
      notifyListeners();
    }
  }

  Future<void> submitCSAT(int rating, String feedback) async {
    try {
      await http.post(
        Uri.parse('${config.apiUrl}/api/conversations/$conversationId/csat'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'rating': rating, 'feedback': feedback}),
      );
    } catch (_) {}
  }
}

class ArchAgentChatSheet extends StatefulWidget {
  final ArchAgentController controller;

  const ArchAgentChatSheet({Key? key, required this.controller}) : super(key: key);

  @override
  State<ArchAgentChatSheet> createState() => _ArchAgentChatSheetState();
}

class _ArchAgentChatSheetState extends State<ArchAgentChatSheet> {
  final TextEditingController _textController = TextEditingController();
  final ScrollController _scrollController = ScrollController();

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scrollController.hasClients) {
        _scrollController.animateTo(
          _scrollController.position.maxScrollExtent,
          duration: const Duration(milliseconds: 250),
          curve: Curves.easeOut,
        );
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final controller = widget.controller;

    return AnimatedBuilder(
      animation: controller,
      builder: (context, _) {
        _scrollToBottom();

        return Container(
          height: MediaQuery.of(context).size.height * 0.85,
          decoration: const BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
          ),
          child: Column(
            children: [
              // Header
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
                decoration: BoxDecoration(
                  color: controller.config.primaryColor,
                  borderRadius: const BorderRadius.vertical(top: Radius.circular(20)),
                ),
                child: Row(
                  children: [
                    const CircleAvatar(
                      backgroundColor: Colors.white24,
                      child: Icon(Icons.support_agent, color: Colors.white),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            controller.config.agentName,
                            style: const TextStyle(color: Colors.white, fontWeight: FontWeight.bold, fontSize: 16),
                          ),
                          const Text(
                            'Online • Instant AI & Human Handoff',
                            style: TextStyle(color: Colors.white70, fontSize: 11),
                          ),
                        ],
                      ),
                    ),
                    IconButton(
                      icon: const Icon(Icons.close, color: Colors.white),
                      onPressed: () => Navigator.of(context).pop(),
                    )
                  ],
                ),
              ),

              // Messages List
              Expanded(
                child: ListView.builder(
                  controller: _scrollController,
                  padding: const EdgeInsets.all(16),
                  itemCount: controller.messages.length,
                  itemBuilder: (context, index) {
                    final msg = controller.messages[index];
                    final isUser = msg.sender == 'customer';

                    return Align(
                      alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
                      child: Container(
                        margin: const EdgeInsets.symmetric(vertical: 4),
                        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                        decoration: BoxDecoration(
                          color: isUser ? controller.config.primaryColor : const Color(0xFFF1F5F9),
                          borderRadius: BorderRadius.circular(14),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            if (msg.toolCall != null)
                              Container(
                                margin: const EdgeInsets.only(bottom: 6),
                                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                                decoration: BoxDecoration(
                                  color: Colors.blue.withOpacity(0.15),
                                  borderRadius: BorderRadius.circular(4),
                                ),
                                child: Text(
                                  '⚡ Tool: ${msg.toolCall!['tool']}',
                                  style: const TextStyle(fontSize: 10, color: Colors.blue, fontWeight: FontWeight.bold),
                                ),
                              ),
                            Text(
                              msg.content,
                              style: TextStyle(
                                color: isUser ? Colors.white : Colors.black87,
                                fontSize: 14,
                              ),
                            ),
                          ],
                        ),
                      ),
                    );
                  },
                ),
              ),

              if (controller.isLoading)
                const Padding(
                  padding: EdgeInsets.symmetric(horizontal: 16, vertical: 6),
                  child: Align(
                    alignment: Alignment.centerLeft,
                    child: Text('Archie is typing...', style: TextStyle(fontSize: 12, color: Colors.grey)),
                  ),
                ),

              // Bottom Input Bar
              Container(
                padding: const EdgeInsets.all(12),
                decoration: const BoxDecoration(
                  border: Border(top: BorderSide(color: Color(0xFFE2E8F0))),
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _textController,
                        decoration: InputDecoration(
                          hintText: 'Type your message...',
                          contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
                          border: OutlineInputBorder(
                            borderRadius: BorderRadius.circular(24),
                            borderSide: const BorderSide(color: Color(0xFFCBD5E1)),
                          ),
                        ),
                        onSubmitted: (text) {
                          controller.sendMessage(text);
                          _textController.clear();
                        },
                      ),
                    ),
                    const SizedBox(width: 8),
                    CircleAvatar(
                      backgroundColor: controller.config.primaryColor,
                      child: IconButton(
                        icon: const Icon(Icons.send, color: Colors.white, size: 18),
                        onPressed: () {
                          controller.sendMessage(_textController.text);
                          _textController.clear();
                        },
                      ),
                    )
                  ],
                ),
              )
            ],
          ),
        );
      },
    );
  }
}
