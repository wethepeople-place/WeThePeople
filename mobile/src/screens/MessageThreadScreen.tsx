import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { Chat, type IMessage } from '@kesha-antonov/react-native-chat';

import {
  messagingApi,
  newClientMessageId,
  type ConversationDetail,
} from '../api/messages';
import { UI_COLORS } from '../constants/colors';
import { useAuth } from '../contexts/AuthContext';

export default function MessageThreadScreen({ navigation, route }: { navigation: any; route: any }) {
  const { user } = useAuth();
  const [conversationId, setConversationId] = useState<number | undefined>(route.params?.conversationId);
  const recipientId: number | undefined = route.params?.recipientId;
  const title: string = route.params?.title || 'Conversation';
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [loading, setLoading] = useState(Boolean(conversationId));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    if (!conversationId) return;
    try {
      const next = await messagingApi.conversation(conversationId);
      setDetail(next);
      const last = next.messages.at(-1);
      if (last && next.conversation.unread_count > 0) {
        await messagingApi.markRead(conversationId, last.id);
      }
      setError('');
    } catch (problem: any) {
      setError(problem?.message || 'Conversation could not load.');
    } finally {
      setLoading(false);
    }
  }, [conversationId]);

  useEffect(() => {
    void load();
    if (!conversationId) return;
    const timer = setInterval(() => void load(), 20_000);
    return () => clearInterval(timer);
  }, [conversationId, load]);

  const messages = useMemo<IMessage[]>(() => {
    if (!user) return [];
    return (detail?.messages || []).map((message) => ({
      _id: message.id,
      text: message.body,
      createdAt: new Date(message.created_at),
      user: {
        _id: message.sender_id,
        name: message.sender_id === user.id ? (user.display_name || 'You') : title,
      },
    })).sort((left, right) => right.createdAt.getTime() - left.createdAt.getTime());
  }, [detail?.messages, title, user]);

  const conversation = detail?.conversation;
  const canSend = !conversationId || Boolean(conversation?.can_send && !conversation.blocked);

  const send = useCallback(async (outgoing: IMessage[] = []) => {
    const text = outgoing[0]?.text?.trim();
    if (!text || busy) return;
    setBusy(true);
    setError('');
    try {
      if (!conversationId) {
        if (!recipientId) throw new Error('Recipient is missing.');
        const created = await messagingApi.start(recipientId, text, newClientMessageId());
        setConversationId(created.id);
        navigation.setParams({ conversationId: created.id, recipientId: undefined });
      } else {
        await messagingApi.send(conversationId, text, newClientMessageId());
        await load();
      }
    } catch (problem: any) {
      setError(problem?.message || 'Message could not be sent.');
    } finally {
      setBusy(false);
    }
  }, [busy, conversationId, load, navigation, recipientId]);

  const accept = async () => {
    if (!conversationId) return;
    setBusy(true);
    try { await messagingApi.accept(conversationId); await load(); }
    catch (problem: any) { setError(problem?.message || 'Request could not be accepted.'); }
    finally { setBusy(false); }
  };

  const decline = async () => {
    if (!conversationId) return;
    setBusy(true);
    try { await messagingApi.decline(conversationId); navigation.goBack(); }
    catch (problem: any) { setError(problem?.message || 'Request could not be declined.'); setBusy(false); }
  };

  const safetyMenu = () => {
    if (!conversation || !conversationId) return;
    const latestIncoming = [...(detail?.messages || [])].reverse().find((message) => message.sender_id !== user?.id);
    Alert.alert(title, 'Safety options', [
      ...(latestIncoming ? [{ text: 'Report latest message', onPress: () => Alert.alert('Report message', 'Choose a reason', [
        ...['Harassment', 'Spam', 'Threat', 'Privacy', 'Other'].map((reason) => ({
          text: reason,
          onPress: () => messagingApi.report(conversationId, latestIncoming.id, reason.toLowerCase()).then(() => Alert.alert('Report received', 'The report was sent privately to moderators.')).catch((problem: any) => Alert.alert('Could not report', problem?.message || 'Please try again.')),
        })),
        { text: 'Cancel', style: 'cancel' as const },
      ]) }] : []),
      { text: 'Block member', style: 'destructive', onPress: () => messagingApi.block(conversation.other_user.id).then(() => { Alert.alert('Member blocked'); void load(); }).catch((problem: any) => Alert.alert('Could not block', problem?.message || 'Please try again.')) },
      { text: 'Cancel', style: 'cancel' },
    ]);
  };

  useEffect(() => {
    navigation.setOptions({
      title,
      headerRight: conversationId ? () => <Pressable accessibilityRole="button" accessibilityLabel="Conversation safety options" onPress={safetyMenu} style={styles.headerButton}><Text style={styles.headerButtonText}>Safety</Text></Pressable> : undefined,
    });
  }, [conversationId, detail?.messages, navigation, title]);

  if (!user || loading) {
    return <View style={styles.center}><ActivityIndicator color={UI_COLORS.ACCENT} /></View>;
  }

  return <View style={styles.screen}>
    {error ? <Text style={styles.error}>{error}</Text> : null}
    {conversation?.request_direction === 'incoming' && conversation.status === 'pending' && <View style={styles.requestPanel}>
      <Text style={styles.requestText}>Accept this request to reply.</Text>
      <View style={styles.requestActions}>
        <Pressable disabled={busy} style={styles.acceptButton} onPress={() => void accept()}><Text style={styles.acceptText}>Accept</Text></Pressable>
        <Pressable disabled={busy} style={styles.declineButton} onPress={() => void decline()}><Text style={styles.declineText}>Decline</Text></Pressable>
      </View>
    </View>}
    {conversation?.request_direction === 'outgoing' && !conversation.can_send && <Text style={styles.notice}>Request sent. You can continue when {title} accepts.</Text>}
    {conversation?.blocked && <Text style={styles.blocked}>Messaging is unavailable because one of you blocked the other.</Text>}
    <View style={styles.chat}>
      <Chat
        messages={messages}
        onSend={send}
        user={{ _id: user.id, name: user.display_name || 'You' }}
        colorScheme="dark"
        appearance="plain"
        isSendButtonAlwaysVisible
        renderInputToolbar={canSend ? undefined : () => null}
      />
    </View>
  </View>;
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: UI_COLORS.PRIMARY_BG },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: UI_COLORS.PRIMARY_BG },
  chat: { flex: 1 },
  error: { padding: 10, color: '#FFFFFF', backgroundColor: UI_COLORS.DANGER, textAlign: 'center' },
  notice: { padding: 12, color: UI_COLORS.TEXT_SECONDARY, backgroundColor: UI_COLORS.CARD_BG, textAlign: 'center' },
  blocked: { padding: 12, color: '#FECACA', backgroundColor: '#7F1D1D', textAlign: 'center', fontWeight: '700' },
  requestPanel: { padding: 14, borderBottomWidth: 1, borderBottomColor: UI_COLORS.BORDER, backgroundColor: UI_COLORS.CARD_BG },
  requestText: { color: UI_COLORS.TEXT_SECONDARY },
  requestActions: { flexDirection: 'row', gap: 10, marginTop: 10 },
  acceptButton: { minHeight: 42, justifyContent: 'center', borderRadius: 21, backgroundColor: UI_COLORS.ACCENT, paddingHorizontal: 20 },
  acceptText: { color: UI_COLORS.PRIMARY_BG, fontWeight: '900' },
  declineButton: { minHeight: 42, justifyContent: 'center', borderRadius: 21, borderWidth: 1, borderColor: UI_COLORS.BORDER_LIGHT, paddingHorizontal: 20 },
  declineText: { color: UI_COLORS.TEXT_PRIMARY, fontWeight: '800' },
  headerButton: { minHeight: 40, justifyContent: 'center', paddingHorizontal: 8 },
  headerButtonText: { color: UI_COLORS.ACCENT, fontWeight: '800' },
});

