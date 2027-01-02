import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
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
  refreshCreatorVideoUpload,
  submitCreatorVideoUpload,
  uploadVideoWithTus,
  waitForCreatorVideoProcessing,
  type CreatorIssue,
  type CreatorVideoUpload,
} from '../api/creatorVideos';
import { cancelCreatorVideoUpload } from '../api/creatorUploadLifecycle';
import { UI_COLORS } from '../constants/colors';
import { useAuth } from '../contexts/AuthContext';
import {
  clearCreatorUploadDraft,
  deleteCreatorUploadDraftFile,
  loadCreatorUploadDraft,
  persistCreatorUploadDraftFile,
  saveCreatorUploadDraft,
  type CreatorUploadDraft,
} from '../storage/creatorUploadDraft';

const MAX_VIDEO_BYTES = 2_147_483_648;
const NATIVE_UPLOADS_ENABLED = Constants.expoConfig?.extra?.creatorVideoUploadsEnabled === true;

type UploadSession = { id: string; uploadUrl: string; expiresAt: string | null };

type DraftContents = Omit<CreatorUploadDraft, 'schema_version' | 'updated_at'>;
type DraftMetadata = Omit<DraftContents, 'upload_id' | 'upload_url' | 'upload_expires_at' | 'progress' | 'stage'>;

function draftSnapshot(metadata: DraftMetadata, session: UploadSession | null, progress: number, stage: string): DraftContents {
  return {
    ...metadata,
    upload_id: session?.id || null,
    upload_url: session?.uploadUrl || null,
    upload_expires_at: session?.expiresAt || null,
    progress,
    stage,
  };
}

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
  const { isAuthenticated, user } = useAuth();
  const ownerId = isAuthenticated && user ? user.id : null;
  return <CreatorVideoUploadForOwner key={ownerId === null ? 'signed-out' : ownerId} ownerId={ownerId} />;
}

function CreatorVideoUploadForOwner({ ownerId }: { ownerId: number | null }) {
  const navigation = useNavigation<any>();
  const lifetime = useRef<AbortController | null>(null);
  const draftTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useLayoutEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    return () => controller.abort();
  }, []);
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
  const [restoringDraft, setRestoringDraft] = useState(true);
  const [draftRestored, setDraftRestored] = useState(false);

  useEffect(() => {
    let active = true;
    fetchCreatorIssues()
      .then((result) => { if (active) setIssues(result); })
      .catch(() => { if (active) setError('Civic topics could not load.'); })
      .finally(() => { if (active) setIssuesLoading(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    if (!ownerId) {
      setRestoringDraft(false);
      return () => { active = false; };
    }
    setRestoringDraft(true);
    loadCreatorUploadDraft(ownerId)
      .then(async (draft) => {
        if (!active || !draft) return;
        const restoredFile = new File(draft.file_uri);
        if (!restoredFile.exists || restoredFile.size !== draft.size_bytes) {
          await deleteCreatorUploadDraftFile(draft.file_uri);
          await clearCreatorUploadDraft(ownerId);
          if (active) setError('The saved local video is no longer available. Choose it again.');
          return;
        }
        setFile(restoredFile);
        setMimeType(draft.mime_type);
        setCaption(draft.caption);
        setIssueSlug(draft.issue_slug);
        setRightsConfirmed(draft.rights_confirmed);
        setClientUploadId(draft.client_upload_id);
        setSession(draft.upload_id ? {
          id: draft.upload_id,
          uploadUrl: draft.upload_url || '',
          expiresAt: draft.upload_expires_at,
        } : null);
        setProgress(draft.progress);
        setStage(draft.stage || 'Saved upload ready to resume');
        setDraftRestored(true);
      })
      .catch(() => {
        if (active) setError('The saved upload could not be restored. Choose the video again.');
      })
      .finally(() => {
        if (active) setRestoringDraft(false);
      });
    return () => { active = false; };
  }, [ownerId]);

  const draftMetadata = useMemo(() => file && mimeType ? {
    client_upload_id: clientUploadId,
    file_uri: file.uri,
    file_name: file.name,
    size_bytes: file.size,
    mime_type: mimeType,
    caption,
    issue_slug: issueSlug,
    rights_confirmed: rightsConfirmed,
  } : null, [caption, clientUploadId, file, issueSlug, mimeType, rightsConfirmed]);

  useEffect(() => {
    if (ownerId === null || restoringDraft || !draftMetadata || complete || submitting) return;
    const timer = setTimeout(() => {
      saveCreatorUploadDraft(ownerId, draftSnapshot(draftMetadata, session, progress, stage))
        .catch(() => setError('This upload could not be saved for retry. Keep PoliticsGram open.'));
    }, 250);
    draftTimer.current = timer;
    return () => {
      clearTimeout(timer);
      if (draftTimer.current === timer) draftTimer.current = null;
    };
  }, [complete, draftMetadata, ownerId, progress, restoringDraft, session, stage, submitting]);

  const stopAutosave = () => {
    if (draftTimer.current !== null) clearTimeout(draftTimer.current);
    draftTimer.current = null;
  };

  const canSubmit = useMemo(
    () => Boolean(file && mimeType && issueSlug && rightsConfirmed && !submitting && !restoringDraft),
    [file, issueSlug, mimeType, restoringDraft, rightsConfirmed, submitting],
  );

  const chooseVideo = async () => {
    const signal = lifetime.current?.signal;
    if (!signal || signal.aborted || file) return;
    setError('');
    try {
      const selected = await File.pickFileAsync(undefined, 'video/*');
      const pickedFile = Array.isArray(selected) ? selected[0] : selected;
      if (!pickedFile || signal.aborted) return;
      // SDK 54's native picker returns the base native file reference. Wrap
      // its URI in the Blob-compatible File class used by expo/fetch/TUS.
      const nextFile = new File(pickedFile.uri);
      const nextMime = mimeTypeFor(nextFile);
      if (!nextMime) throw new Error('Choose an MP4 or MOV video.');
      if (!nextFile.size || nextFile.size > MAX_VIDEO_BYTES) throw new Error('Video must be between 1 byte and 2 GB.');
      const nextClientUploadId = newClientUploadId();
      let durableFile: File;
      try {
        durableFile = await persistCreatorUploadDraftFile(nextFile, nextClientUploadId, nextMime);
      } catch {
        throw new Error('PoliticsGram could not save a retry copy. Free device storage or choose a smaller video.');
      }
      if (signal.aborted) {
        await deleteCreatorUploadDraftFile(durableFile.uri);
        return;
      }
      setFile(durableFile);
      setMimeType(nextMime);
      setRightsConfirmed(false);
      setClientUploadId(nextClientUploadId);
      setSession(null);
      setProgress(0);
      setStage('');
      setComplete(false);
      setDraftRestored(false);
    } catch (pickError: any) {
      if (signal.aborted) return;
      const message = String(pickError?.message || '');
      if (/cancel/i.test(message)) return;
      setError(message || 'The video could not be selected.');
    }
  };

  const upload = async () => {
    const signal = lifetime.current?.signal;
    if (!signal || signal.aborted || ownerId === null || !file || !draftMetadata || !canSubmit) return;
    stopAutosave();
    setSubmitting(true);
    setError('');
    try {
      const preparation = session ? 'Restoring secure upload' : 'Preparing secure upload';
      setStage(preparation);
      const checkpoint = async (upload: UploadSession | null, nextStage: string, nextProgress: number) => {
        try {
          await saveCreatorUploadDraft(ownerId, draftSnapshot(draftMetadata, upload, nextProgress, nextStage));
        } catch {
          throw new Error('PoliticsGram could not save the upload for retry. Free device storage and try again.');
        }
      };
      // Save the opaque request ID and local retry copy before authorization.
      await checkpoint(session, preparation, progress);
      if (signal.aborted) return;

      let currentStatus: CreatorVideoUpload | null = session
        ? await refreshCreatorVideoUpload(session.id, signal)
        : await createCreatorVideoUpload({
          client_upload_id: draftMetadata.client_upload_id,
          size_bytes: draftMetadata.size_bytes,
          mime_type: draftMetadata.mime_type,
          caption: draftMetadata.caption.trim(),
          issue_slug: draftMetadata.issue_slug,
          rights_confirmed: draftMetadata.rights_confirmed,
        }, signal);
      if (signal.aborted) return;
      const activeSession: UploadSession = {
        id: currentStatus.id,
        uploadUrl: currentStatus.upload_url || session?.uploadUrl || '',
        expiresAt: currentStatus.upload_expires_at || session?.expiresAt || null,
      };
      const uploadRequired = !['processing', 'ready'].includes(currentStatus.upload_status);
      const nextStage = uploadRequired ? 'Uploading directly to video delivery' : 'Processing video';

      // Record the session before starting or resuming direct TUS requests.
      setSession(activeSession);
      await checkpoint(activeSession, nextStage, currentStatus.processing_progress);
      if (signal.aborted) return;
      setProgress(currentStatus.processing_progress);
      if (currentStatus.upload_status === 'failed') {
        throw new Error('PoliticsGram could not process this video. Discard it and choose the video again.');
      }
      if (currentStatus.upload_status === 'cancelled' || currentStatus.upload_status === 'deleted') {
        throw new Error('This saved upload was cancelled. Discard it and choose the video again.');
      }

      if (uploadRequired) {
        if (!activeSession.uploadUrl || (activeSession.expiresAt && Date.parse(activeSession.expiresAt) <= Date.now())) {
          throw new Error('The secure upload session expired. Discard it and choose the video again.');
        }
        setStage(nextStage);
        await uploadVideoWithTus(activeSession.uploadUrl, file, setProgress, signal);
        if (signal.aborted) return;
        currentStatus = null;
      }

      if (!currentStatus || currentStatus.upload_status !== 'ready') {
        setStage('Processing video');
        currentStatus = await waitForCreatorVideoProcessing(
          activeSession.id,
          (status) => setProgress(status.processing_progress),
          signal,
        );
        if (signal.aborted) return;
      }

      if (currentStatus.publication_status === 'draft') {
        setStage('Submitting for moderation');
        await submitCreatorVideoUpload(activeSession.id, signal);
        if (signal.aborted) return;
      } else if (
        currentStatus.publication_status === 'cancelled'
        || currentStatus.publication_status === 'rejected'
      ) {
        throw new Error('This video can no longer be submitted. Discard it and choose the video again.');
      }

      setProgress(100);
      setStage('Submitted for review');
      setComplete(true);
      setDraftRestored(false);
      if (ownerId) {
        try {
          await clearCreatorUploadDraft(ownerId);
          await deleteCreatorUploadDraftFile(file.uri);
        } catch (cleanupError) {
          console.warn('[CreatorVideoUpload] local cleanup failed:', cleanupError);
        }
      }
    } catch (uploadError: any) {
      if (!signal.aborted) setError(uploadError?.message || 'The upload could not continue. Tap retry to resume.');
    } finally {
      if (!signal.aborted) setSubmitting(false);
    }
  };

  const discardSavedUpload = async () => {
    const signal = lifetime.current?.signal;
    if (!signal || signal.aborted || !file || ownerId === null || submitting) return;
    stopAutosave();
    setSubmitting(true);
    setError('');
    try {
      if (session?.id) await cancelCreatorVideoUpload(session.id, signal);
      if (signal.aborted) return;
      await clearCreatorUploadDraft(ownerId);
      await deleteCreatorUploadDraftFile(file.uri);
      setFile(null);
      setMimeType(null);
      setCaption('');
      setIssueSlug('');
      setRightsConfirmed(false);
      setClientUploadId(newClientUploadId());
      setSession(null);
      setProgress(0);
      setStage('');
      setComplete(false);
      setDraftRestored(false);
    } catch {
      if (!signal.aborted) setError('PoliticsGram could not cancel the saved upload. Check your connection and try again.');
    } finally {
      if (!signal.aborted) setSubmitting(false);
    }
  };

  if (!NATIVE_UPLOADS_ENABLED) {
    return <View style={styles.center}><Ionicons name="lock-closed-outline" size={32} color={UI_COLORS.ACCENT} /><Text style={styles.title}>Creator uploads are not enabled yet</Text><Text style={styles.muted}>This release keeps native uploads behind the launch safety gate.</Text></View>;
  }

  if (ownerId === null) {
    return <View style={styles.center}><Ionicons name="person-circle-outline" size={40} color={UI_COLORS.ACCENT} /><Text style={styles.title}>Sign in to upload</Text><Text style={styles.muted}>Creator videos are connected to your PoliticsGram account.</Text><Pressable style={styles.primaryButton} onPress={() => navigation.navigate('Login')}><Text style={styles.primaryButtonText}>Sign in</Text></Pressable></View>;
  }

  if (restoringDraft) {
    return <View style={styles.center}><ActivityIndicator color={UI_COLORS.ACCENT} /><Text style={styles.title}>Restoring saved upload</Text><Text style={styles.muted}>PoliticsGram is checking this device for an interrupted draft.</Text></View>;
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
    <Pressable style={styles.fileButton} onPress={chooseVideo} disabled={submitting || Boolean(file)}>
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

    {draftRestored && <Text style={styles.resumeNotice}>Saved upload restored. PoliticsGram will re-check its private status and continue from Cloudflare's confirmed offset.</Text>}
    {(stage || submitting) && <View style={styles.progressCard} accessibilityLiveRegion="polite"><View style={styles.progressCopy}><Text style={styles.stage}>{stage || 'Preparing upload'}</Text><Text style={styles.stage}>{progress}%</Text></View><View style={styles.progressTrack}><View style={[styles.progressFill, { width: `${progress}%` }]} /></View></View>}
    {error ? <Text accessibilityRole="alert" style={styles.error}>{error}</Text> : null}

    <Pressable style={[styles.primaryButton, !canSubmit && styles.buttonDisabled]} onPress={upload} disabled={!canSubmit}>
      {submitting ? <ActivityIndicator color={UI_COLORS.PRIMARY_BG} /> : <Ionicons name={session ? 'refresh' : 'cloud-upload'} size={20} color={UI_COLORS.PRIMARY_BG} />}
      <Text style={styles.primaryButtonText}>{session ? 'Resume upload' : 'Upload and submit'}</Text>
    </Pressable>
    {file && !submitting && <Pressable style={styles.secondaryButton} onPress={discardSavedUpload}><Text style={styles.secondaryButtonText}>Discard saved upload</Text></Pressable>}
    <Text style={styles.safety}>Video bytes go directly to Cloudflare Stream. The local retry copy and draft are removed after submission or discard. Moderation must pass before publication.</Text>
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
  resumeNotice: { color: UI_COLORS.TEXT_SECONDARY, backgroundColor: UI_COLORS.CARD_BG, borderWidth: 1, borderColor: UI_COLORS.BORDER, padding: 12, borderRadius: 10, fontSize: 12, lineHeight: 18 },
  primaryButton: { minHeight: 50, borderRadius: 12, backgroundColor: UI_COLORS.ACCENT, alignItems: 'center', justifyContent: 'center', flexDirection: 'row', gap: 8, paddingHorizontal: 18 },
  primaryButtonText: { color: UI_COLORS.PRIMARY_BG, fontSize: 15, fontWeight: '900' },
  buttonDisabled: { opacity: 0.42 },
  secondaryButton: { minHeight: 46, borderRadius: 12, borderWidth: 1, borderColor: UI_COLORS.BORDER_LIGHT, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 18 },
  secondaryButtonText: { color: UI_COLORS.TEXT_SECONDARY, fontSize: 14, fontWeight: '800' },
  safety: { color: UI_COLORS.TEXT_MUTED, fontSize: 12, lineHeight: 18, textAlign: 'center' },
});

