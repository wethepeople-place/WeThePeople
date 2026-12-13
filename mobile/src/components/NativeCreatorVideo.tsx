import React, { useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useVideoPlayer, VideoView } from 'expo-video';

import { apiClient } from '../api/client';
import type { DiscussionNativeVideo } from '../api/types';
import { UI_COLORS } from '../constants/colors';

function Player({ uri }: { uri: string }) {
  const player = useVideoPlayer(uri, (instance) => { instance.play(); });
  return <VideoView player={player} style={styles.video} nativeControls contentFit="contain" />;
}

export default function NativeCreatorVideo({ video }: { video: DiscussionNativeVideo }) {
  const [uri, setUri] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const play = async () => {
    setLoading(true);
    setError('');
    try {
      const result = await apiClient.fetchJSON<{ hls_url: string }>(video.playback_api_url);
      if (!result.hls_url.startsWith('https://customer-') || !result.hls_url.includes('.cloudflarestream.com/')) {
        throw new Error('Unsafe playback destination');
      }
      setUri(result.hls_url);
    } catch {
      setError('Video playback is temporarily unavailable.');
    } finally {
      setLoading(false);
    }
  };

  if (uri) return <Player uri={uri} />;
  return <View style={styles.placeholder}>
    <Pressable accessibilityRole="button" accessibilityLabel={error ? 'Retry creator video' : 'Play creator video'} style={styles.play} onPress={play} disabled={loading}>
      {loading ? <ActivityIndicator color={UI_COLORS.PRIMARY_BG} /> : <Ionicons name={error ? 'refresh' : 'play'} size={30} color={UI_COLORS.PRIMARY_BG} />}
    </Pressable>
    <Text style={styles.label}>PoliticsGram creator video{video.duration_seconds ? ` � ${Math.max(1, Math.round(video.duration_seconds))} sec` : ''}</Text>
    {error ? <Text accessibilityRole="alert" style={styles.error}>{error}</Text> : null}
  </View>;
}

const styles = StyleSheet.create({
  video: { width: '100%', aspectRatio: 16 / 9, backgroundColor: '#000000', borderRadius: 12 },
  placeholder: { width: '100%', aspectRatio: 16 / 9, backgroundColor: '#050A13', borderRadius: 12, borderWidth: 1, borderColor: UI_COLORS.BORDER, alignItems: 'center', justifyContent: 'center', gap: 12, overflow: 'hidden' },
  play: { width: 68, height: 68, borderRadius: 34, backgroundColor: UI_COLORS.ACCENT, alignItems: 'center', justifyContent: 'center' },
  label: { color: UI_COLORS.TEXT_SECONDARY, fontSize: 12, fontWeight: '800' },
  error: { color: '#FCA5A5', fontSize: 12, textAlign: 'center', paddingHorizontal: 14 },
});

