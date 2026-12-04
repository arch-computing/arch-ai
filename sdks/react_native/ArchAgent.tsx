// sdks/react_native/ArchAgent.tsx
import React, { createContext, useContext, useState, useRef, useEffect } from 'react';
import {
  View,
  Text,
  TextInput,
  TouchableOpacity,
  FlatList,
  Modal,
  StyleSheet,
  SafeAreaView,
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
} from 'react-native';

interface Message {
  id: string;
  sender: 'customer' | 'ai_agent' | 'human_agent';
  content: string;
  toolCall?: { tool: string; result: any };
}

interface ArchAgentContextType {
  isOpen: boolean;
  openChat: () => void;
  closeChat: () => void;
  sendMessage: (msg: string) => Promise<void>;
  messages: Message[];
  isLoading: boolean;
}

const ArchAgentContext = createContext<ArchAgentContextType | null>(null);

export const ArchAgentProvider: React.FC<{
  apiUrl: string;
  agentName?: string;
  children: React.ReactNode;
}> = ({ apiUrl, agentName = 'Archie', children }) => {
  const [isOpen, setIsOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([
    {
      id: 'init',
      sender: 'ai_agent',
      content: `Hello! 👋 I'm ${agentName}, your AI assistant. How can I help you today?`,
    },
  ]);
  const [isLoading, setIsLoading] = useState(false);
  const convIdRef = useRef(`rn-${Date.now()}`);

  const openChat = () => setIsOpen(true);
  const closeChat = () => setIsOpen(false);

  const sendMessage = async (text: string) => {
    if (!text.trim()) return;

    const userMsg: Message = {
      id: Math.random().toString(),
      sender: 'customer',
      content: text,
    };
    setMessages((prev) => [...prev, userMsg]);
    setIsLoading(true);

    try {
      const res = await fetch(`${apiUrl}/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          conversation_id: convIdRef.current,
          message: text,
          customer_info: { channel: 'mobile_react_native' },
        }),
      });

      const data = await res.json();
      setMessages((prev) => [
        ...prev,
        {
          id: Math.random().toString(),
          sender: data.status === 'escalated' ? 'human_agent' : 'ai_agent',
          content: data.reply,
          toolCall: data.tool_called,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: Math.random().toString(),
          sender: 'ai_agent',
          content: 'Unable to reach support service. Please try again.',
        },
      ]);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <ArchAgentContext.Provider
      value={{ isOpen, openChat, closeChat, sendMessage, messages, isLoading }}
    >
      {children}
      <ArchAgentModal agentName={agentName} />
    </ArchAgentContext.Provider>
  );
};

export const useArchAgent = () => {
  const context = useContext(ArchAgentContext);
  if (!context) throw new Error('useArchAgent must be used within ArchAgentProvider');
  return context;
};

export const ArchAgentModal: React.FC<{ agentName: string }> = ({ agentName }) => {
  const { isOpen, closeChat, messages, sendMessage, isLoading } = useArchAgent();
  const [input, setInput] = useState('');
  const flatListRef = useRef<FlatList>(null);

  useEffect(() => {
    flatListRef.current?.scrollToEnd({ animated: true });
  }, [messages]);

  return (
    <Modal visible={isOpen} animationType="slide" onRequestClose={closeChat}>
      <SafeAreaView style={styles.container}>
        <View style={styles.header}>
          <View>
            <Text style={styles.headerTitle}>{agentName}</Text>
            <Text style={styles.headerSub}>Online • Autonomous Support</Text>
          </View>
          <TouchableOpacity onPress={closeChat} style={styles.closeBtn}>
            <Text style={styles.closeBtnText}>✕</Text>
          </TouchableOpacity>
        </View>

        <FlatList
          ref={flatListRef}
          data={messages}
          keyExtractor={(item) => item.id}
          contentContainerStyle={styles.messagesList}
          renderItem={({ item }) => {
            const isUser = item.sender === 'customer';
            return (
              <View
                style={[
                  styles.bubble,
                  isUser ? styles.userBubble : styles.botBubble,
                ]}
              >
                {item.toolCall && (
                  <Text style={styles.toolBadge}>⚡ Tool: {item.toolCall.tool}</Text>
                )}
                <Text style={isUser ? styles.userText : styles.botText}>
                  {item.content}
                </Text>
              </View>
            );
          }}
        />

        {isLoading && (
          <View style={styles.loadingBox}>
            <ActivityIndicator size="small" color="#4F46E5" />
            <Text style={styles.loadingText}>Archie is processing...</Text>
          </View>
        )}

        <KeyboardAvoidingView
          behavior={Platform.OS === 'ios' ? 'padding' : undefined}
        >
          <View style={styles.footer}>
            <TextInput
              style={styles.input}
              placeholder="Ask a question..."
              value={input}
              onChangeText={setInput}
              onSubmitEditing={() => {
                sendMessage(input);
                setInput('');
              }}
            />
            <TouchableOpacity
              style={styles.sendBtn}
              onPress={() => {
                sendMessage(input);
                setInput('');
              }}
            >
              <Text style={styles.sendBtnText}>Send</Text>
            </TouchableOpacity>
          </View>
        </KeyboardAvoidingView>
      </SafeAreaView>
    </Modal>
  );
};

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#FFFFFF' },
  header: {
    padding: 16,
    backgroundColor: '#4F46E5',
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  headerTitle: { color: '#FFF', fontSize: 16, fontWeight: '700' },
  headerSub: { color: '#E0E7FF', fontSize: 11 },
  closeBtn: { padding: 8 },
  closeBtnText: { color: '#FFF', fontSize: 18, fontWeight: '700' },
  messagesList: { padding: 16, gap: 10 },
  bubble: { maxWidth: '80%', padding: 12, borderRadius: 12, marginVertical: 4 },
  userBubble: { alignSelf: 'flex-end', backgroundColor: '#4F46E5' },
  botBubble: { alignSelf: 'flex-start', backgroundColor: '#F1F5F9' },
  userText: { color: '#FFF', fontSize: 14 },
  botText: { color: '#0F172A', fontSize: 14 },
  toolBadge: { fontSize: 10, color: '#2563EB', fontWeight: 'bold', marginBottom: 4 },
  loadingBox: { flexDirection: 'row', padding: 8, gap: 6, alignItems: 'center', marginLeft: 16 },
  loadingText: { fontSize: 12, color: '#64748B' },
  footer: {
    flexDirection: 'row',
    padding: 12,
    borderTopWidth: 1,
    borderColor: '#E2E8F0',
    alignItems: 'center',
  },
  input: {
    flex: 1,
    height: 40,
    borderWidth: 1,
    borderColor: '#CBD5E1',
    borderRadius: 20,
    paddingHorizontal: 14,
    fontSize: 14,
  },
  sendBtn: {
    marginLeft: 8,
    backgroundColor: '#4F46E5',
    paddingHorizontal: 16,
    paddingVertical: 10,
    borderRadius: 20,
  },
  sendBtnText: { color: '#FFF', fontWeight: '600', fontSize: 13 },
});
