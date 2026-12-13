import React, { useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
} from 'react-native';
import { useNavigation } from '@react-navigation/native';
import Constants from 'expo-constants';
import { File } from 'expo-file-system';
import { Ionicons } from '@expo/vector-icons';

import {
  createCreatorVideoUpload,
  fetchCreatorIssues,
  newClientUploadId,
  submitCreatorVideoUpload,
  uploadVideoWithTus,
  waitForCreatorVideoProcessing,
  type CreatorIssue,
} from '../api/creatorVideos';
import { UI_COLORS } from '../constants/colors';
import { useAuth } from '../contexts/AuthContext';

const MAX_VIDEO_BYTES = 2_147_483_648;
const NATIVE_UPLOADS_ENABLED = Constants.expoConfig?.extra?.creatorVideoUploadsEnabled === true;

type UploadSession = { id: string; uploadUrl: string };

function formatBytes(value: number): string {
  if (value >= 1_000_000_000) return `${(value / 1_000_000_000).toFixed(1)} GB`;
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(value / 1_000))} KB`;
}

function mimeTypeFor(file: File): 'video/mp4' | 'video/quicktime' | null {
  const lowerName = file.name.toLowerCase();
  if (file.type === 'video/quicktime' || lowerName.endsWith('.mov')) return 'video/quicktime';
  if (file.type === 'video/mp4' || lowerName.endsWith('.mp4')) return 'video/mp4';
  return null;
}

export default function CreatorVideoUploadScreen() {
  const navigation = useNavigation<any>();
  const { isAuthenticated } = useAuth();
  const [issues, setIssues] = useState<CreatorIssue[]>([]);
  const [issuesLoading, setIssuesLoading] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [mimeType, setMimeType] = useState<'video/mp4' | 'video/quicktime' | null>(null);
  const [caption, setCaption] = useState('');
  const [issueSlug, setIssueSlug] = useState('');
  const [rightsConfirmed, setRightsConfirmed] = useState(false);
  const [clientUploadId, setClientUploadId] = useState(newClientUploadId);
  const [session, setSession] = useState<UploadSession | null>(null);
  const [progress, setProgress] = useState(0);
  const [stage, setStage] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [complete, setComplete] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    fetchCreatorIssues()
      .then((result) => { if (active) setIssues(result); })
      .catch(() => { if (active) setError('Civic topics could not load.'); })
      .finally(() => { if (active) setIssuesLoading(false); });
    return () => { active = false; };
  }, []);

  const canSubmit = useMemo(
    () => Boolean(file && mimeType && issueSlug && rightsConfirmed && !submitting),
    [file, issueSlug, mimeType, rightsConfirmed, submitting],
  );

  const chooseVideo = async () => {
    setError('');
    try {
      const selected = await File.pickFileAsync(undefined, 'video/*');
      const pickedFile = Array.isArray(selected) ? selected[0] : selected;
      if (!pickedFile) return;
      // SDK 54's native picker returns the base native file reference. Wrap
      // its URI in the Blob-compatible File class used by expo/fetch/TUS.
      const nextFile = new File(pickedFile.uri);
      const nextMime = mimeTypeFor(nextFile);
      if (!nextMime) throw new Error('Choose an MP4 or MOV video.');
      if (!nextFile.size || nextFile.size > MAX_VIDEO_BYTES) throw new Error('Video must be between 1 byte and 2 GB.');
      setFile(nextFile);
      setMimeType(nextMime);
      setClientUploadId(newClientUploadId());
      setSession(null);
      setProgress(0);
      setStage('');
      setComplete(false);
    } catch (pickError: any) {
      const message = String(pickError?.message || '');
      if (/cancel/i.test(message)) return;
      setError(message || 'The video could not be selected.');
    }
  };

  const upload = async () => {
    if (!file || !mimeType || !canSubmit) return;
    setSubmitting(true);
    setError('');
    try {
      let activeSession = session;
      if (!activeSession) {
        setStage('Preparing secure upload');
        const authorization = await createCreatorVideoUpload({
          client_upload_id: clientUploadId,
          size_bytes: file.size,
          mime_type: mimeType,
          caption: caption.trim(),
          issue_slug: issueSlug,
          rights_confirmed: rightsConfirmed,
        });
        if (!authorization.upload_url) throw new Error('The upload session expired. Select the video again.');
        activeSession = { id: authorization.id, uploadUrl: authorization.upload_url };
        setSession(activeSession);
      }

      setStage('Uploading directly to video delivery');
      await uploadVideoWithTus(activeSession.uploadUrl, file, setProgress);
      setStage('Processing video');
      await waitForCreatorVideoProcessing(activeSession.id, (status) => setProgress(status.processing_progress));
      setStage('Submitting for moderation');
      await submitCreatorVideoUpload(activeSession.id);
      setProgress(100);
      setStage('Submitted for review');
      setComplete(true);
    } catch (uploadError: any) {
      setError(uploadError?.message || 'The upload could not continue. Tap retry to resume.');
    } finally {
      setSubmitting(false);
    }
  };

  if (!NATIVE_UPLOADS_ENABLED) {
    return <View style={styles.center}><Ionicons name="lock-closed-outline" size={32} color={UI_COLORS.ACCENT} /><Text style={styles.title}>Creator uploads are not enabled yet</Text><Text style={styles.muted}>This release keeps native uploads behind the launch safety gate.</Text></View>;
  }

  if (!isAuthenticated) {
    return <View style={styles.center}><Ionicons name="person-circle-outline" size={40} color={UI_COLORS.ACCENT} /><Text style={styles.title}>Sign in to upload</Text><Text style={styles.muted}>Creator videos are connected to your PoliticsGram account.</Text><Pressable style={styles.primaryButton} onPress={() => navigation.navigate('Login')}><Text style={styles.primaryButtonText}>Sign in</Text></Pressable></View>;
  }

  if (complete) {
    return <View style={styles.center}><Ionicons name="checkmark-circle" size={52} color={UI_COLORS.SUCCESS} /><Text style={styles.title}>Video submitted</Text><Text style={styles.muted}>The upload is waiting for moderation and is not public yet.</Text><Pressable style={styles.primaryButton} onPress={() => navigation.goBack()}><Text style={styles.primaryButtonText}>Done</Text></Pressable></View>;
  }

  return <ScrollView style={styles.screen} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
    <View style={styles.intro}>
      <Ionicons name="cloud-upload-outline" size={28} color={UI_COLORS.ACCENT} />
      <View style={styles.introCopy}><Text style={styles.title}>Upload creator video</Text><Text style={styles.muted}>Resumable, direct-to-edge upload. MP4 or MOV, up to 2 GB and 3 minutes.</Text></View>
    </View>

    <Text style={styles.label}>Video</Text>
    <Pressable style={styles.fileButton} onPress={chooseVideo} disabled={submitting}>
      <Ionicons name="videocam-outline" size={22} color={UI_COLORS.ACCENT} />
      <View style={styles.fileCopy}><Text style={styles.fileTitle}>{file ? file.name : 'Choose MP4 or MOV'}</Text>{file && <Text style={styles.muted}>{formatBytes(file.size)}</Text>}</View>
      <Ionicons name="chevron-forward" size={20} color={UI_COLORS.TEXT_MUTED} />
    </Pressable>

    <Text style={styles.label}>Commentary (optional)</Text>
    <TextInput value={caption} onChangeText={setCaption} editable={!submitting} multiline maxLength={5000} placeholder="Explain what viewers should know." placeholderTextColor={UI_COLORS.TEXT_MUTED} style={[styles.input, styles.caption]} />

    <Text style={styles.label}>Civic issue</Text>
    {issuesLoading ? <ActivityIndicator color={UI_COLORS.ACCENT} /> : <View style={styles.issueGrid}>{issues.map((issue) => <Pressable key={issue.slug} accessibilityRole="radio" accessibilityState={{ selected: issueSlug === issue.slug }} onPress={() => setIssueSlug(issue.slug)} disabled={submitting} style={[styles.issueButton, issueSlug === issue.slug && styles.issueButtonSelected]}><Text style={[styles.issueText, issueSlug === issue.slug && styles.issueTextSelected]}>{issue.title}</Text></Pressable>)}</View>}

    <Pressable style={styles.rightsRow} onPress={() => !submitting && setRightsConfirmed((value) => !value)}>
      <Switch value={rightsConfirmed} onValueChange={setRightsConfirmed} disabled={submitting} trackColor={{ false: UI_COLORS.BORDER_LIGHT, true: UI_COLORS.ACCENT }} thumbColor="#FFFFFF" />
      <Text style={styles.rightsText}>I created this video or have permission to publish it on PoliticsGram.</Text>
    </Pressable>

    {(stage || submitting) && <View style={styles.progressCard} accessibilityLiveRegion="polite"><View style={styles.progressCopy}><Text style={styles.stage}>{stage || 'Preparing upload'}</Text><Text style={styles.stage}>{progress}%</Text></View><View style={styles.progressTrack}><View style={[styles.progressFill, { width: `${progress}%` }]} /></View></View>}
    {error ? <Text accessibilityRole="alert" style={styles.error}>{error}</Text> : null}

    <Pressable style={[styles.primaryButton, !canSubmit && styles.buttonDisabled]} onPress={upload} disabled={!canSubmit}>
      {submitting ? <ActivityIndicator color={UI_COLORS.PRIMARY_BG} /> : <Ionicons name={session ? 'refresh' : 'cloud-upload'} size={20} color={UI_COLORS.PRIMARY_BG} />}
      <Text style={styles.primaryButtonText}>{session ? 'Resume upload' : 'Upload and submit'}</Text>
    </Pressable>
    <Text style={styles.safety}>Video is never published directly from an upload or processing webhook. Moderation must pass first.</Text>
  </ScrollView>;
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: UI_COLORS.PRIMARY_BG },
  content: { padding: 18, paddingBottom: 48, gap: 12 },
  center: { flex: 1, backgroundColor: UI_COLORS.PRIMARY_BG, alignItems: 'center', justifyContent: 'center', gap: 14, padding: 30 },
  intro: { flexDirection: 'row', gap: 12, borderWidth: 1, borderColor: UI_COLORS.BORDER, borderRadius: 16, padding: 16, backgroundColor: UI_COLORS.CARD_BG },
  introCopy: { flex: 1, gap: 5 },
  title: { color: UI_COLORS.TEXT_PRIMARY, fontSize: 20, lineHeight: 26, fontWeight: '800', textAlign: 'center' },
  muted: { color: UI_COLORS.TEXT_SECONDARY, fontSize: 13, lineHeight: 19, textAlign: 'center' },
  label: { color: UI_COLORS.TEXT_PRIMARY, fontSize: 14, fontWeight: '800', marginTop: 8 },
  fileButton: { minHeight: 68, flexDirection: 'row', alignItems: 'center', gap: 12, borderWidth: 1, borderColor: UI_COLORS.BORDER_LIGHT, borderRadius: 14, padding: 14, backgroundColor: UI_COLORS.CARD_BG },
  fileCopy: { flex: 1, gap: 3 },
  fileTitle: { color: UI_COLORS.TEXT_PRIMARY, fontSize: 15, fontWeight: '700' },
  input: { minHeight: 48, borderWidth: 1, borderColor: UI_COLORS.BORDER_LIGHT, borderRadius: 12, backgroundColor: UI_COLORS.CARD_BG, color: UI_COLORS.TEXT_PRIMARY, paddingHorizontal: 14, fontSize: 16 },
  caption: { minHeight: 110, paddingTop: 12, textAlignVertical: 'top' },
  issueGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  issueButton: { borderWidth: 1, borderColor: UI_COLORS.BORDER_LIGHT, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 9, backgroundColor: UI_COLORS.CARD_BG },
  issueButtonSelected: { borderColor: UI_COLORS.ACCENT, backgroundColor: UI_COLORS.ACCENT_LIGHT },
  issueText: { color: UI_COLORS.TEXT_SECONDARY, fontSize: 13, fontWeight: '700' },
  issueTextSelected: { color: UI_COLORS.ACCENT },
  rightsRow: { flexDirection: 'row', alignItems: 'center', gap: 12, borderWidth: 1, borderColor: UI_COLORS.BORDER, borderRadius: 14, padding: 14, backgroundColor: UI_COLORS.CARD_BG },
  rightsText: { flex: 1, color: UI_COLORS.TEXT_PRIMARY, fontSize: 14, lineHeight: 20 },
  progressCard: { borderRadius: 12, backgroundColor: UI_COLORS.CARD_BG_ELEVATED, padding: 14, gap: 9 },
  progressCopy: { flexDirection: 'row', justifyContent: 'space-between', gap: 12 },
  stage: { color: UI_COLORS.TEXT_PRIMARY, fontSize: 12, fontWeight: '800' },
  progressTrack: { height: 8, borderRadius: 4, backgroundColor: UI_COLORS.PRIMARY_BG, overflow: 'hidden' },
  progressFill: { height: 8, borderRadius: 4, backgroundColor: UI_COLORS.ACCENT },
  error: { color: '#FCA5A5', backgroundColor: '#7F1D1D55', borderWidth: 1, borderColor: '#EF444466', padding: 12, borderRadius: 10, fontSize: 13, lineHeight: 19 },
  primaryButton: { minHeight: 50, borderRadius: 12, backgroundColor: UI_COLORS.ACCENT, alignItems: 'center', justifyContent: 'center', flexDirection: 'row', gap: 8, paddingHorizontal: 18 },
  primaryButtonText: { color: UI_COLORS.PRIMARY_BG, fontSize: 15, fontWeight: '900' },
  buttonDisabled: { opacity: 0.42 },
  safety: { color: UI_COLORS.TEXT_MUTED, fontSize: 12, lineHeight: 18, textAlign: 'center' },
});

