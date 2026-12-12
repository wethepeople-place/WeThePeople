import React, { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  FlatList,
  Pressable,
  RefreshControl,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useFocusEffect } from '@react-navigation/native';

import {
  messagingApi,
  type ConversationSummary,
  type MessageUser,
} from '../api/messages';
import { UI_COLORS } from '../constants/colors';
import { useAuth } from '../contexts/AuthContext';

type Folder = 'inbox' | 'requests';

export default function MessagesScreen({ navigation }: { navigation: any }) {
  const { isAuthenticated, loading: authLoading } = useAuth();
  const [folder, setFolder] = useState<Folder>('inbox');
  const [items, setItems] = useState<ConversationSummary[]>([]);
  const [requestCount, setRequestCount] = useState(0);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<MessageUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async (showSpinner = false) => {
    if (!isAuthenticated) return;
    if (showSpinner) setLoading(true);
    setError('');
    try {
      const [list, summary] = await Promise.all([
        messagingApi.list(folder),
        messagingApi.summary(),
      ]);
      setItems(list.items);
      setRequestCount(summary.request_count);
    } catch (problem: any) {
      setError(problem?.message || 'Messages could not load.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [folder, isAuthenticated]);

  useFocusEffect(useCallback(() => {
    void load(true);
  }, [load]));

  useEffect(() => {
    if (!isAuthenticated || query.trim().length < 2) {
      setResults([]);
      return;
    }
    let active = true;
    const timer = setTimeout(() => {
      messagingApi.searchUsers(query.trim())
        .then((response) => { if (active) setResults(response.items); })
        .catch(() => { if (active) setResults([]); });
    }, 300);
    return () => { active = false; clearTimeout(timer); };
  }, [isAuthenticated, query]);

  if (authLoading) {
    return <View style={styles.center}><ActivityIndicator color={UI_COLORS.ACCENT} /></View>;
  }

  if (!isAuthenticated) {
    return <View style={styles.center}>
      <Ionicons name="mail-outline" size={48} color={UI_COLORS.TEXT_MUTED} />
      <Text style={styles.emptyTitle}>Sign in to use Messages</Text>
      <Text style={styles.emptyBody}>Your existing WeThePeople account is all you need.</Text>
      <Pressable style={styles.primaryButton} onPress={() => navigation.navigate('Login')}>
        <Text style={styles.primaryButtonText}>Sign in</Text>
      </Pressable>
    </View>;
  }

  const openConversation = (item: ConversationSummary) => navigation.navigate('MessageThread', {
    conversationId: item.id,
    title: `@${item.other_user.username}`,
  });

  const startConversation = (member: MessageUser) => {
    setQuery('');
    setResults([]);
    navigation.navigate('MessageThread', {
      recipientId: member.id,
      title: `@${member.username}`,
    });
  };

  return <View style={styles.screen}>
    <View style={styles.searchWrap}>
      <Ionicons name="search" size={18} color={UI_COLORS.TEXT_MUTED} />
      <TextInput
        value={query}
        onChangeText={setQuery}
        placeholder="Search @username"
        placeholderTextColor={UI_COLORS.TEXT_MUTED}
        style={styles.searchInput}
        autoCapitalize="none"
      />
    </View>

    {results.length > 0 && <View style={styles.results}>
      {results.map((member) => <Pressable key={member.id} style={styles.resultRow} onPress={() => startConversation(member)}>
        <View style={styles.avatar}><Text style={styles.avatarText}>{member.username.slice(0, 1).toUpperCase()}</Text></View>
        <View style={styles.rowBody}><Text style={styles.memberName}>@{member.username}</Text><Text style={styles.preview}>{member.display_name}</Text></View>
        <Ionicons name="chevron-forward" size={18} color={UI_COLORS.TEXT_MUTED} />
      </Pressable>)}
    </View>}

    <View style={styles.folders}>
      <Pressable style={[styles.folder, folder === 'inbox' && styles.folderActive]} onPress={() => setFolder('inbox')}>
        <Text style={[styles.folderText, folder === 'inbox' && styles.folderTextActive]}>Inbox</Text>
      </Pressable>
      <Pressable style={[styles.folder, folder === 'requests' && styles.folderActive]} onPress={() => setFolder('requests')}>
        <Text style={[styles.folderText, folder === 'requests' && styles.folderTextActive]}>Requests{requestCount ? ` (${requestCount})` : ''}</Text>
      </Pressable>
    </View>

    {error ? <Text style={styles.error}>{error}</Text> : null}
    {loading ? <View style={styles.center}><ActivityIndicator color={UI_COLORS.ACCENT} /></View> : <FlatList
      data={items}
      keyExtractor={(item) => String(item.id)}
      refreshControl={<RefreshControl refreshing={refreshing} tintColor={UI_COLORS.ACCENT} onRefresh={() => { setRefreshing(true); void load(); }} />}
      contentContainerStyle={items.length ? undefined : styles.emptyList}
      ListEmptyComponent={<View style={styles.center}>
        <Ionicons name="chatbubble-ellipses-outline" size={44} color={UI_COLORS.TEXT_MUTED} />
        <Text style={styles.emptyTitle}>{folder === 'requests' ? 'No message requests' : 'No conversations yet'}</Text>
        <Text style={styles.emptyBody}>Search for a member above to start one.</Text>
      </View>}
      renderItem={({ item }) => <Pressable style={styles.row} onPress={() => openConversation(item)}>
        <View style={styles.avatar}><Text style={styles.avatarText}>{item.other_user.username.slice(0, 1).toUpperCase()}</Text></View>
        <View style={styles.rowBody}>
          <Text style={styles.memberName} numberOfLines={1}>@{item.other_user.username}</Text>
          <Text style={[styles.preview, item.unread_count > 0 && styles.unreadPreview]} numberOfLines={1}>
            {item.last_message?.body || (item.request_direction === 'outgoing' ? 'Message request sent' : 'New message request')}
          </Text>
        </View>
        {item.unread_count > 0 && <View style={styles.badge}><Text style={styles.badgeText}>{item.unread_count}</Text></View>}
        <Ionicons name="chevron-forward" size={18} color={UI_COLORS.TEXT_MUTED} />
      </Pressable>}
    />}
  </View>;
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: UI_COLORS.PRIMARY_BG, padding: 14 },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: 24 },
  searchWrap: { minHeight: 48, flexDirection: 'row', alignItems: 'center', gap: 10, borderRadius: 14, borderWidth: 1, borderColor: UI_COLORS.BORDER, backgroundColor: UI_COLORS.CARD_BG, paddingHorizontal: 14 },
  searchInput: { flex: 1, color: UI_COLORS.TEXT_PRIMARY, fontSize: 16 },
  results: { marginTop: 8, borderRadius: 14, borderWidth: 1, borderColor: UI_COLORS.BORDER, backgroundColor: UI_COLORS.CARD_BG_ELEVATED, overflow: 'hidden' },
  resultRow: { minHeight: 56, flexDirection: 'row', alignItems: 'center', gap: 12, paddingHorizontal: 14, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: UI_COLORS.BORDER },
  folders: { flexDirection: 'row', gap: 8, marginVertical: 14 },
  folder: { flex: 1, minHeight: 42, alignItems: 'center', justifyContent: 'center', borderRadius: 12, backgroundColor: UI_COLORS.CARD_BG },
  folderActive: { backgroundColor: UI_COLORS.ACCENT },
  folderText: { color: UI_COLORS.TEXT_SECONDARY, fontWeight: '700' },
  folderTextActive: { color: UI_COLORS.PRIMARY_BG },
  row: { minHeight: 74, flexDirection: 'row', alignItems: 'center', gap: 12, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: UI_COLORS.BORDER, paddingVertical: 10 },
  avatar: { width: 42, height: 42, borderRadius: 21, alignItems: 'center', justifyContent: 'center', backgroundColor: UI_COLORS.ACCENT_LIGHT },
  avatarText: { color: UI_COLORS.ACCENT, fontWeight: '900' },
  rowBody: { flex: 1, minWidth: 0 },
  memberName: { flex: 1, color: UI_COLORS.TEXT_PRIMARY, fontSize: 16, fontWeight: '800' },
  preview: { marginTop: 4, color: UI_COLORS.TEXT_SECONDARY },
  unreadPreview: { color: UI_COLORS.TEXT_PRIMARY, fontWeight: '700' },
  badge: { minWidth: 22, height: 22, borderRadius: 11, alignItems: 'center', justifyContent: 'center', backgroundColor: UI_COLORS.ACCENT, paddingHorizontal: 6 },
  badgeText: { color: UI_COLORS.PRIMARY_BG, fontSize: 11, fontWeight: '900' },
  emptyList: { flexGrow: 1 },
  emptyTitle: { marginTop: 14, color: UI_COLORS.TEXT_PRIMARY, fontSize: 19, fontWeight: '900', textAlign: 'center' },
  emptyBody: { marginTop: 7, color: UI_COLORS.TEXT_SECONDARY, lineHeight: 21, textAlign: 'center' },
  primaryButton: { marginTop: 20, minHeight: 46, borderRadius: 23, justifyContent: 'center', backgroundColor: UI_COLORS.ACCENT, paddingHorizontal: 24 },
  primaryButtonText: { color: UI_COLORS.PRIMARY_BG, fontWeight: '900' },
  error: { marginBottom: 8, color: UI_COLORS.DANGER, textAlign: 'center' },
});

